from pathlib import Path
import ast
from app.services.rules_service import RULE_METHODS, load_rules
import app.routes.api
import engine.topologias as top
#from multiprocessing import Pool,cpu_count

def discover_parquet_layers(folder: Path):
    return sorted(p.stem for p in folder.glob("*.parquet"))

def _run_rule(**args):
    
    topo =args.get("topo",{})
    _capa = topo.capa
    _rule_name = args.get("_regla_name","")
    _reglas = args.get("_reglas",{})
    app.routes.api.actualizar_tarea(topo.tarea_id, f"{_capa} - Validando regla: {_rule_name}", "validando",_rule_name,_rule_name)
    try:
        method_name = _reglas.get("metodo")
        if method_name:
            if method_name not in RULE_METHODS:
                print(f"Método topológico no permitido: {method_name}")
                return dict(rule=_rule_name,message=f"Metodo Topologico no permitido {method_name}")

            print(f" INICIA REGLA {_rule_name} de la CAPA {_capa} USANDO EL METODO {method_name}")
            getattr(topo, method_name)(_rule_name)
            app.routes.api.actualizar_tarea(topo.tarea_id, f"{_capa} - Validando regla: {_rule_name}", "validando",_rule_name,_rule_name)
            return None if len(topo.errores.get("capas_faltantes",[]))==0 else {"rule":_rule_name,"message":topo.errores.get("capas_faltantes")}
        
        expression = ast.parse(_reglas["funcion"], mode="eval").body
        if (
            not isinstance(expression, ast.Call)
            or not isinstance(expression.func, ast.Attribute)
            or not isinstance(expression.func.value, ast.Name)
            or expression.func.value.id != "topo"
            or expression.func.attr not in RULE_METHODS
            or expression.keywords
            or len(expression.args) != 1
            or not isinstance(expression.args[0], ast.Constant)
            or not isinstance(expression.args[0].value, str)
        ):
            print(f"La definición de la regla {_rule_name} no es válida.")
            return dict(rule=_rule_name,message=f"La definición de la regla {_rule_name} no es válida.")
        getattr(topo, expression.func.attr)(expression.args[0].value)
        return None
    except Exception as e:
        app.routes.api.errorExcept(e)
        return {"rule":_rule_name, "message": str(e)}




def validate_layer(folder: Path, layer_name: str, layer_rules:dict, tarea_id=None):
    reglas=list(layer_rules.keys())
    if not layer_rules:
        return {
            "layer": layer_name,
            "status": "sin_reglas",
            "rule_count": 0,
            "error_count": 0,
            "rules": []
        }

    if layer_rules.get("enabled", True) is False:
        return {
            "layer": layer_name,
            "status": "deshabilitada",
            "rule_count": 0,
            "error_count": 0,
            "rules": [],
        }

    rules = {
        name: {key: value for key, value in rule.items() if key != "enabled"}
        for name, rule in layer_rules.items()
        if name != "enabled" and rule.get("enabled", True) is not False
    }
    if not rules:
        return {
            "layer": layer_name,
            "status": "sin_reglas_activas",
            "rule_count": 0,
            "error_count": 0,
            "rules": [],
        }

    # Tu motor concatena ruta + capa + '.parquet', por eso conservamos '/' final.
    route = str(folder.resolve()) + "/"
    topo = top.Topo(route, layer_name, rules, tarea_id=tarea_id,campos=None)
    execution_errors = []
    execution_errors =[e for e in [_run_rule(topo=topo,_regla_name=r,_reglas=v) for r,v in  topo.reglas.items()] if e is not None]
    print(execution_errors)
    app.routes.api.actualizar_tarea(tarea_id, f"{layer_name} - Validación completada", "completada")
    
    
    
    rule_results = []
    total = 0
    for name in topo.reglas.keys():
        detail = topo.errores.get(name, {})
         
        count = int(detail.get("cantidad", 0) or 0)
        total += count
        status = detail.get("status","ok")
        faltan = detail.get("capas_faltantes",[])
        rule_results.append({ 
            "name": name,
            "count": count if status=="ok" else detail.get("descripcion","Método topológico no permitido"),
            "time": detail.get("tiempo",""),
            "status": detail.get("status","")
        })

    return {
        "job_id": getattr(topo, "job_id", None),
        "layer": layer_name,
        "status": "Completado" if total==0 else "Completados con errores",
        "rule_count": len(topo.reglas),
        "error_count": total,
        "rules": rule_results,
        "execution_errors": execution_errors,
    }



#  $.post[e=Top0]