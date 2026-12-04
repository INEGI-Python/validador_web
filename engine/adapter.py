from pathlib import Path
import ast
from app.services.rules_service import RULE_METHODS, load_rules
import app.routes.api
try:
    from .topologias import Topo
except ImportError as exc:
    Topo = None
    IMPORT_ERROR = exc
else:
    IMPORT_ERROR = None

def discover_parquet_layers(folder: Path):
    return sorted(p.stem for p in folder.glob("*.parquet"))

def _run_rule(topo, rule_name, rule):
    method_name = rule.get("metodo")
    if method_name:
        if method_name not in RULE_METHODS:
            print(f"Método topológico no permitido: {method_name}")
            return 
        getattr(topo, method_name)(rule_name)
        return
    
    expression = ast.parse(rule["funcion"], mode="eval").body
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
        print(f"La definición de la regla {rule_name} no es válida.")
        return 
    getattr(topo, expression.func.attr)(expression.args[0].value)


def validate_layer(folder: Path, layer_name: str, layer_rules:dict, tarea_id=None):
    if IMPORT_ERROR:
        raise RuntimeError(
            "Falta integrar engine/topologias.py. "
            f"Detalle: {IMPORT_ERROR}"
        )
    print(list(layer_rules.keys()))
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
        if name != "_enabled" and rule.get("enabled", True) is not False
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
    topo = Topo(route, layer_name, rules, tarea_id=tarea_id)
    execution_errors = []
    for rule_name, rule in topo.reglas.items():
        try:
            app.routes.api.actualizar_tarea(tarea_id, f"{layer_name} - Validando regla: {rule_name}", "validando")
            _run_rule(topo, rule_name, rule)
        except Exception as exc:
            execution_errors.append({"rule": rule_name, "message": str(exc)})
    app.routes.api.actualizar_tarea(tarea_id, f"{layer_name} - Validación completada", "completada")
    rule_results = []
    total = 0
    for name in topo.reglas.keys():
        detail = topo.errores.get(name, {})
        count = int(detail.get("cantidad", -1) or 0)
        total += count
        rule_results.append({
            "name": name,
            "count": name if count ==-1 else count,
            "time": detail.get("tiempo", f"Método topológico no permitido"),
            "status": "error" if count==-1 else "ok",
        })

    return {
        "job_id": getattr(topo, "job_id", None),
        "layer": layer_name,
        "status": "Completado" if not execution_errors else "Completados con errores",
        "rule_count": len(topo.reglas),
        "error_count": total,
        "rules": rule_results,
        "execution_errors": execution_errors,
    }



####   $.post[e=Top0]