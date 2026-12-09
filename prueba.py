import geopandas as geo
import dask_geopandas as dgeo

pol_nal = dgeo.read_parquet(
	"engine/poligono_nacional_a.parquet", columns=["geoid", "geometry"]
).compute()
capa = dgeo.read_parquet(
	"../continuo2025_capas/acueducto_l.parquet",npartitions=4
).to_crs(crs="EPSG:6372")



dentro = dgeo.sjoin(capa, pol_nal, how="inner", predicate="within")
print(dentro)
idx = dentro.index
capa = capa.compute()
#fuera=[i for i in list(capa.index) if i not in list(idx)]
#print(fuera)
#capa.loc[fuera].to_file("calis.parquet")
#print(dgeo.read_parquet("calis.parquet"))
indice = capa[~capa.index.isin(idx)]
print(indice)
indice.to_parquet("calis.parquet")

