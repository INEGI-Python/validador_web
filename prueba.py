import geopandas as geo
import dask_geopandas as dgeo
import matplotlib.pyplot as plt
from pathlib import Path
from time import time as t

def awebo():
    ini = t()
    ruta = Path("D:/DESARROLLO/Python/datos/rio_l.parquet")
    poly=Path("D:/DESARROLLO/Python/validador_web/engine/poligono_nacional_a.parquet")
    tam = ruta.stat().st_size/1024/1024
    parti = int(tam/125)
    print(f"TAMAÑO: {tam}    --->>>   PARTICIONES: {parti}")
    capa = dgeo.read_parquet(ruta,gather_spatial_partitions=False,columns=["id","condicion","nom_geo","geometry"]).repartition(npartitions=parti).to_crs(crs="EPSG:6372")
    tam = poly.stat().st_size/1024/1024
    print(tam)
    pol_nal = dgeo.read_parquet(poly,gather_spatial_partitions=False, columns=["geoid", "geometry"]).repartition(npartitions=1 if tam<128 else int(tam/128)).to_crs(crs="EPSG:6372")
   
    dentro = dgeo.sjoin(capa, pol_nal, how="inner", predicate="within")
    print(dentro)
    idx = dentro.index
    print(idx)
    #fuera_for=[i for i in capa.index if i not in list(idx)]
    #print(fuera_for)
    capa=capa.compute()
    fuera = capa[~capa.index.isin(idx)]
    print(f"TIEMPO: {t()-ini}")
    return fuera


    capa = capa.compute()
    fuera=[i for i in list(capa.index) if i not in list(idx)]
    print(fuera)
    capa.loc[fuera].to_file("calis.parquet")
    print(dgeo.read_parquet("calis.parquet"))
    indice = capa[~capa.index.isin(idx)]
    print(indice)
    indice.to_parquet("calis.parquet")

res = awebo()
res.plot()
plt.show()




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

    reglas=load_rules()["rio_l"]
    topo = t("D:/DESARROLLO/Python/datos/","rio_l",reglas,"xxxxxx",["id","geometry"])
    topo.fuera_de("Fuera_De")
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
