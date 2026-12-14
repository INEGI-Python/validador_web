# import geopandas as geo
# import dask_geopandas as dgeo

# pol_nal = dgeo.read_parquet(
# 	"engine/poligono_nacional_a.parquet", columns=["geoid", "geometry"]
# ).compute()
# capa = dgeo.read_parquet(
# 	"../continuo2025_capas/acueducto_l.parquet",npartitions=4
# ).to_crs(crs="EPSG:6372")



# dentro = dgeo.sjoin(capa, pol_nal, how="inner", predicate="within")
# print(dentro)
# idx = dentro.index
# capa = capa.compute()
# #fuera=[i for i in list(capa.index) if i not in list(idx)]
# #print(fuera)
# #capa.loc[fuera].to_file("calis.parquet")
# #print(dgeo.read_parquet("calis.parquet"))
# indice = capa[~capa.index.isin(idx)]
# print(indice)
# indice.to_parquet("calis.parquet")


def comparaciones():
    from engine.topologias  import Topo as t
    from app.services.rules_service import (
        RULE_METHODS,
        add_layer_rules,
        load_rules,
        set_layer_enabled,
        set_rule_enabled,
    )
    print(RULE_METHODS)

    reglas=load_rules()["camino_l"]
    topo = t("E:/Documents/CODIGO_FUENTE/INEGI/Topografica2026/DATOS/CNIT/","camino_l",reglas,"xxxxxx",["id","geometry"])
    topo.menor_tolerancia_cluster("Menor_Tolerancia_Cluster")
    print(topo.errores)


def validarCLABE(CLABE):
    """Valida una CLABE de 18 dígitos mediante su dígito de control."""
    if CLABE is None:
        return False

    clabe = str(CLABE).strip()
    if len(clabe) != 18 or not clabe.isdigit():
        return False

    pesos = (3, 7, 1)
    suma = sum(int(digito) * pesos[indice % 3]
               for indice, digito in enumerate(clabe[:17]))
    digito_calculado = (10 - (suma % 10)) % 10

    return digito_calculado == int(clabe[-1])


def grupos():
	import pyarrow.parquet as pq
	pf = pq.ParquetFile("E:/Documents/CODIGO_FUENTE/INEGI/Topografica2026/DATOS/CNIT/camino_l.parquet")
	print("Row groups:", pf.metadata.num_row_groups)
	print("Filas:", pf.metadata.num_rows)


def checaCPU():
	import os
	import psutil

	ram_gb = psutil.virtual_memory().total / (1024**3)
	ram_disp_gb = psutil.virtual_memory().available / (1024**3)
	cpu_cores = os.cpu_count()

	print(f"RAM total: {ram_gb:.1f} GB | RAM disponible: {ram_disp_gb:.1f} GB")
	print(f"Núcleos CPU: {cpu_cores}")
