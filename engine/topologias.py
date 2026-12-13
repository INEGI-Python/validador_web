import pandas as pan
import geopandas as geo
import dask_geopandas as dgeo
from dask.distributed import Client, LocalCluster
import dask.dataframe as  dd
from shapely.geometry import Point
from time import time as t
from pathlib import Path
import sys
import re



RESOURCE_ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
NATIONAL_POLYGON = RESOURCE_ROOT / "engine" / "poligono_nacional_a.parquet"


       

def fecha():
    import datetime as dt   
    mes = ["Ene","Feb","Mar","Abr","May","Jun","Jul","Ago","Sep","Oct","Nov","Dic"]
    t = dt.datetime.today()
    d = str(t)[5:-5]
    return f"|{d[3:5]} de {mes[int(d[0:2])-1] } {d[6:]}|"





class Topo:
    def __init__(self,ruta,capa,reglas,tarea_id=None,campos=None):
        self.ruta = ruta
        self.capa = capa
        self.reglas = reglas
        self.tarea_id = tarea_id
        self.capaVali = None
        self.errores = {}
        self.cargarDatos(campos)

        
    def log(self,txt):
        a = open("depurar.log","a+")
        a.write(f"{fecha()} - {self.tarea_id} - {txt}\n")
        a.close()
    def cargarDatos(self,campos=None):
        self.capaVali = dgeo.read_parquet(f"{self.ruta}{self.capa}.parquet",npartitions=4,columns=campos)
        self.log(f"Se cargo la capa {self.capa}")
    def getCapa(self,spatial=False):
        return self.capaVali.spatial_shuffle(by="hilbert") if spatial else self.capaVali.copy()
        #return capa.spatial_shuffle(by="hilbert",)
    def _iterar_lotes_geoparquet(self, ruta, batch_size=2000):
        import pyarrow.dataset as parquet_dataset

        dataset = parquet_dataset.dataset(ruta, format="parquet")
        offset = 0
        for lote in dataset.to_batches(batch_size=batch_size):
            capa = geo.GeoDataFrame.from_arrow(lote)
            if isinstance(capa.index, pan.RangeIndex):
                capa.index = pan.RangeIndex(offset, offset + len(capa))
            offset += len(capa)
            yield capa

    def noSeparado(self,k):
        self.log(f"Si la capa {self.capa.upper()} se {self.reglas[k].get('funcion').split('(')[0]} con las capas  {self.reglas[k].get('capas',None)}, usando una tolerancia de {self.reglas[k].get('tolerancia')} con las siguientes excepciones {self.reglas[k].get('excepciones')}")
    def fueraDe(self,k):
        ini=t()
        capas = self.reglas[k]['capas']
        array_dentro,capas_faltantes=[],[]
        for  c in capas:
            _capa = Path(self.ruta).joinpath(f"{c}.parquet")
            if c=="poligono_nacional_a" or _capa.is_file():
                ddf = dgeo.read_parquet(NATIONAL_POLYGON if c=="poligono_nacional_a" else f"{self.ruta}{c}.parquet",columns=['geometry']).compute()
                if self.capaVali.crs != ddf.crs: ddf = ddf.to_crs(self.capaVali.crs)
                dentro = dgeo.sjoin(self.capaVali,ddf,  how="inner", predicate="within")
                print(dentro)
                dentro["dentro"]=c
                array_dentro.append(dentro)
            else:
                capas_faltantes.append(_capa)
        dentro = array_dentro[0] if len(array_dentro)==1 else pan.concat(array_dentro,ignore_index=True)
        lista_dentro = list(dentro.index)
        try:
            capaVali = self.capaVali.compute()
            #print(capaVali)
            afuera = capaVali[~capaVali.index.isin(lista_dentro)]
            afuera.to_parquet(f"{self.ruta}TOPOLOGIAS-{self.capa}-{k}.parquet")
            self.errores[k] = dict(cantidad=len(afuera),tiempo=f"{round(t()-ini,2)} segundos",capas_faltantes=capas_faltantes)
            self.log(f"Regla Topologica 'Fuera de' se valido satisfactoriamente")
            del capaVali, ddf, dentro, afuera
        except Exception as e:            
            self.errores[k] = dict(status="error",cantidad=0,descripcion=f"Ocurrió un error al ejecutar esta regla {k} - {e}")
            self.log(e)
            print(e)
        finally:
            print("Finalizo Fuera de")

    def nodos_colgantes(self,k):
        ini=t()
        capaValidar = self.getCapa(True)
        tol = self.reglas.get(k, {}).get('tolerancia', 0.0)
        self.log(f"Obteniendo Dangles de la capa {self.capa.upper()} usando una tolerancia de {tol}")

        # Recorremos cada geometría de la capa y tomamos los extremos de cada tramo
        puntos = []
        for geom in capaValidar.geometry:
            if geom is None or geom.is_empty:
                continue

            if geom.geom_type in ('LineString', 'LinearRing'):
                coords = list(geom.coords)
                puntos.append(Point(coords[0]))
                puntos.append(Point(coords[-1]))

            elif geom.geom_type == 'MultiLineString':
                for parte in geom.geoms:
                    if parte.is_empty:
                        continue
                    coords = list(parte.coords)
                    puntos.append(Point(coords[0]))
                    puntos.append(Point(coords[-1]))

        # Contamos cuántas veces aparece cada extremo. Si un punto aparece solo una vez,
        # es un pseudonodo (extremo libre) dentro de la capa.
        conteo = {}
        for p in puntos:
            key = (round(p.x, 8), round(p.y, 8))
            conteo[key] = conteo.get(key, 0) + 1

        dangles = [Point(x, y) for (x, y), n in conteo.items() if n == 1]
        resultado=geo.GeoDataFrame(geometry=dangles, crs=capaValidar.crs)
        resultado.to_parquet(f"{self.ruta}TOPOLOGIAS-{self.capa}-{k}.parquet")
        #resultado.to_file(f"{self.ruta}INCONSISTENCIAS_TOPOLOGICAS_{self.capa}.gpkg",layer=k,driver="GPKG")
        self.errores[k] = dict(cantidad=len(dangles),tiempo=f"{round(t()-ini,2)} segundos")
        return resultado

    def pseudonodos(self,k):
        ini=t()
        capa = self.getCapa()
        dangles=self.nodos_colgantes("dangles")
        d_dangles = dgeo.from_geopandas(dangles)
        d_dangles_ord = d_dangles.spatial_shuffle(by="hilbert")
        if self.reglas[k].get("tolerancia", 0) > 0:
            buffer = capa.buffer(self.reglas[k].get("tolerancia", 0))
            buffer = geo.GeoDataFrame(geometry=buffer, crs=capa.crs)
        else:
            buffer =  capa  # Si no hay tolerancia, usamos la capa original para la intersección
        sjoin = dgeo.sjoin(d_dangles_ord, buffer, predicate="intersects")
        conteo={}
        for geom in sjoin.geometry:
            key = (round(geom.x, 8), round(geom.y, 8))
            conteo[key] = conteo.get(key, 0) + 1
        pseudo = [Point(x, y) for (x, y), n in conteo.items() if n == 2]
        resultado=geo.GeoDataFrame(geometry=pseudo, crs=self.capaVali.crs)
        resultado.to_parquet(f"{self.ruta}TOPOLOGIAS-{self.capa}-{k}.parquet")
        #resultado.to_file(f"{self.ruta}INCONSISTENCIAS_TOPOLOGICAS_{self.capa}.gpkg",layer=k,driver="GPKG")
        self.errores[k] = dict(cantidad=len(pseudo),tiempo=f"{round(t()-ini,2)} segundos") 
        del capa,d_dangles,d_dangles_ord,buffer,pseudo
        return resultado

    def sobreponerse(self,k):
        self.log(f"Si la capa {self.capa.upper()} tiene uno o mas o mas elementos de la misma capa sobrepuestos entre ellos -  {k} ")
        ini = t()
        datos = self.getCapa()

        def agregar_identificador(particion, partition_info=None):
            particion = particion.copy()
            numero_particion = partition_info["number"]
            particion["_id_sobreponerse"] = [
                f"{numero_particion}:{indice}" for indice in range(len(particion))
            ]
            return particion

        meta = datos._meta.copy()
        meta.attrs = {}
        meta["_id_sobreponerse"] = pan.Series(dtype="object")
        datos = datos.map_partitions(
            agregar_identificador, meta=meta, partition_info=True
        )
        izquierda = datos[["geometry", "_id_sobreponerse"]].rename(
            columns={"_id_sobreponerse": "_id_izq"}
        )
        derecha = datos[["geometry", "_id_sobreponerse"]].rename(
            columns={"_id_sobreponerse": "_id_der"}
        )
        pares = dgeo.sjoin(
            izquierda, derecha, how="inner", predicate="overlaps"
        )
        pares = pares[pares["_id_izq"] < pares["_id_der"]]
        pares_ids = pares[["_id_izq", "_id_der"]].compute()
        identificadores = (
            set(pares_ids["_id_izq"]) | set(pares_ids["_id_der"])
        )
        resultado = (
            datos[datos["_id_sobreponerse"].isin(identificadores)]
            .drop(columns="_id_sobreponerse")
            .compute()
        )

        cantidad = len(resultado.index)
        if cantidad > 0:
            resultado.to_parquet(f"{self.ruta}TOPOLOGIAS-{self.capa}-{k}.parquet")
            #resultado.to_file(f"{self.ruta}INCONSISTENCIAS_TOPOLOGICAS_{self.capa}.gpkg", layer=k, driver="GPKG")
        self.log(f"Se encontraron {cantidad} geometrías de {self.capa.upper()} sobrepuestas entre sí.")
        self.errores[k] = dict(cantidad=cantidad, tiempo=f"{round(t()-ini,2)} segundos")
        
    def sobreponerse_mismo(self,k):
        try:
            ini = t()
            ruta_capa = Path(self.ruta) / f"{self.capa}.parquet"
            resultados = []
            for capa in self._iterar_lotes_geoparquet(ruta_capa):
                posiciones = [
                    i for i, geom in enumerate(capa.geometry)
                    if geom is not None and not geom.is_empty and
                    ((geom.geom_type in ('LineString', 'LinearRing', 'MultiLineString') and not geom.is_simple)
                    or (geom.geom_type in ('Polygon', 'MultiPolygon') and not geom.is_valid))
                ]
                if posiciones:
                    resultados.append(capa.iloc[posiciones])

            if resultados:
                resultado = pan.concat(resultados)
                resultado.to_parquet(f"{self.ruta}TOPOLOGIAS-{self.capa}-{k}.parquet")
                cantidad = len(resultado)
            else:
                cantidad = 0
            print(f" {cantidad} elementos autointersecados.")
            self.errores[k] = dict(cantidad=cantidad, tiempo=f"{round(t()-ini,2)} segundos")
            self.log(f"Regla Topologica {k} se valido satisfactoriamente")
        except Exception as e:
            self.errores[k] = dict(status="error",cantidad=0,descripcion=f"Ocurrió un error al ejecutar esta regla {k} - {e}")
            self.log(e)
            print(e)
        
    def intersecar_mismo(self,k):
        try:
            ini = t()
            ruta_capa = Path(self.ruta) / f"{self.capa}.parquet"
            resultados = []
            for capa in self._iterar_lotes_geoparquet(ruta_capa):
                posiciones = [
                    i for i, geom in enumerate(capa.geometry)
                    if geom is not None and not geom.is_empty
                    and geom.geom_type in ('LineString', 'LinearRing', 'MultiLineString')
                    and not geom.is_simple
                ]
                if posiciones:
                    resultados.append(capa.iloc[posiciones])

            if resultados:
                resultado = pan.concat(resultados)
                resultado.to_parquet(f"{self.ruta}TOPOLOGIAS-{self.capa}-{k}.parquet")
                cantidad = len(resultado)
            else:
                cantidad = 0
            self.errores[k] = dict(cantidad=cantidad, tiempo=f"{round(t()-ini,2)} segundos")
            self.log(f"Regla Topologica {k} se valido satisfactoriamente")
        except Exception as e:
            self.errores[k] = dict(status="error",cantidad=0,descripcion=f"Ocurrió un error al ejecutar esta regla {k} - {e}")
            self.log(e)
            print(e)

    def intersecar_con(self,k):
        try:
            ini = t()
            capas = self.reglas[k].get("capas", [])
            print(f"Si la capa {self.capa.upper()} interseca con alguna de las capas {capas}")

            ruta_capa_validar = Path(self.ruta) / f"{self.capa}.parquet"
            array_interseca = []
            for c in capas:
                ruta_capa_comparar = Path(self.ruta) / f"{c}.parquet"
                df = geo.read_parquet(ruta_capa_comparar, columns=["geometry"])
                if self.capaVali.crs != df.crs:
                    df = df.to_crs(self.capaVali.crs)

                for capa_validar in self._iterar_lotes_geoparquet(
                    ruta_capa_validar
                ):
                    interseca = geo.sjoin(
                        capa_validar,
                        df,
                        how="inner",
                        predicate="intersects"
                    )
                    if not interseca.empty:
                        interseca["interseca"] = c
                        array_interseca.append(interseca)

            if array_interseca:
                resultado = (
                    pan.concat(array_interseca, ignore_index=True)
                    if len(array_interseca) > 1
                    else array_interseca[0]
                )
                resultado.to_parquet(f"{self.ruta}TOPOLOGIAS-{self.capa}-{k}.parquet")
                cantidad = len(resultado)
            else:
                cantidad = 0
            self.errores[k] = dict(cantidad=cantidad, tiempo=f"{round(t()-ini,2)} segundos")
            self.log(f"Regla Topologica {k} se valido satisfactoriamente")
        except Exception as e:
            self.errores[k] = dict(status="error", cantidad=0, descripcion=f"Ocurrió un error al ejecutar esta regla {k} - {e}")
            self.log(e)
            print(e)

    def multiparte(self,k):
        try:
            ini=t()
            from shapely import MultiLineString
            multiparte = [v[0] for v in self.capaVali.iterrows() if isinstance(v[1].geometry,MultiLineString)]
            resultado = self.capaVali.compute().loc[multiparte]
            if not resultado.empty:
                resultado.to_parquet(f"{self.ruta}TOPOLOGIAS-{self.capa}-{k}.parquet")
            self.log(f"Si la capa {self.capa.upper()} tiene algun elemento que sea {k}. Se encontraron {len(multiparte)} geometrías multiparte.")
            self.errores[k] = dict(cantidad=len(multiparte), tiempo=f"{round(t()-ini,2)} segundos")
            del multiparte,resultado
        except Exception as e:
            self.errores[k] = dict(status="error",cantidad=0,descripcion=f"Ocurrió un error al ejecutar esta regla {k} - {e}")
            self.log(e)
            print(e)
        
    def sobreponerse_con(self,k):
        try:
            import gc

            ini=t()
            capas = self.reglas[k].get('capas', [])
            print(f"Si la capa {self.capa.upper()} se sobrepone con alguna de las capas {capas}")
            ruta_capa_validar = Path(self.ruta) / f"{self.capa}.parquet"
            array_sobre = []
            for c in capas:
                ruta_capa_comparar = Path(self.ruta) / f"{c}.parquet"
                for capa_validar in self._iterar_lotes_geoparquet(
                    ruta_capa_validar, batch_size=25000
                ):
                    resultados_lote = []
                    for df in self._iterar_lotes_geoparquet(
                        ruta_capa_comparar, batch_size=10000
                    ):
                        if capa_validar.crs != df.crs:
                            df = df.to_crs(capa_validar.crs)
                        sobrepone = geo.sjoin(
                            capa_validar, df, how="inner", predicate="overlaps"
                        )
                        if not sobrepone.empty:
                            sobrepone["sobrepone"] = c
                            resultados_lote.append(sobrepone)
                        del df, sobrepone
                        gc.collect()
                    if resultados_lote:
                        array_sobre.append(pan.concat(resultados_lote))

            if array_sobre:
                total_sobrepone = (
                    pan.concat(array_sobre, ignore_index=True)
                    if len(array_sobre) > 1
                    else array_sobre[0]
                )
                total_sobrepone.to_parquet(
                    f"{self.ruta}TOPOLOGIAS-{self.capa}-{k}.parquet"
                )
                cantidad = len(total_sobrepone)
            else:
                cantidad = 0
            self.errores[k] = dict(cantidad=cantidad, tiempo=f"{round(t()-ini,2)} segundos")
            self.log(f"Regla Topologica {k} se valido satisfactoriamente")
        except Exception as e:
            self.errores[k] = dict(status="error",cantidad=0,descripcion=f"Ocurrió un error al ejecutar esta regla {k} - {e}")
            self.log(e)
            print(e)
 
    def extremos_no_conectan(self,k):
        print(f"Si la capa {self.capa.upper()} en alguno de sus extremos no interseca con algun elemento de las capas {self.reglas[k].get('capas')}")
        ini = t()
        capas = self.reglas[k].get('capas', [])
        tolerancia = self.reglas[k].get('tolerancia', 0.0)

        # Crear un punto por cada extremo de cada geometría lineal.
        extremos = []
        for idx, geom in self.capaVali.geometry.items():
            if geom is None or geom.is_empty:
                continue
            partes = [geom] if geom.geom_type in ('LineString', 'LinearRing') else (
                list(geom.geoms) if geom.geom_type == 'MultiLineString' else [])
            for parte in partes:
                if parte.is_empty:
                    continue
                coords = list(parte.coords)
                for coord in (coords[0], coords[-1]):
                    extremos.append({'origen': idx, 'geometry': Point(coord)})

        puntos = geo.GeoDataFrame(extremos, geometry='geometry', crs=self.capaVali.crs)
        if tolerancia > 0 and not puntos.empty:
            puntos['geometry'] = puntos.geometry.buffer(tolerancia)

        conectados = set()
        if not puntos.empty:
            puntos['extremo_id'] = range(len(puntos))
            for nombre_capa in capas:
                comparacion = dgeo.read_parquet(
                    f"{self.ruta}{nombre_capa}.parquet", columns=['geometry']
                ).to_crs(self.capaVali.crs)
                unidos = dgeo.sjoin(
                    dgeo.from_geopandas(puntos), comparacion,
                    how='inner', predicate='intersects'
                ).compute()
                conectados.update(unidos['extremo_id'].tolist())

        errores = puntos.loc[~puntos['extremo_id'].isin(conectados)].copy() if not puntos.empty else puntos
        if not errores.empty:
            errores.to_file(f"{self.ruta}INCONSISTENCIAS_TOPOLOGICAS_{self.capa}.gpkg", layer=k, driver="GPKG")
        self.errores[k] = dict(cantidad=len(errores), tiempo=f"{round(t()-ini,2)} segundos")
        return errores

    def menor_tolerancia_cluster(self,k):
        ini=t()
        self.log(f"Si la capa {self.capa.upper()} tiene algun elemento que sea menor a la tolerancia {self.reglas[k].get('tolerancia')}")
        _capa=self.getCapa()
        _capa["largo"]=_capa.geometry.length
        resultado =_capa[_capa["largo"] < self.reglas[k].get('tolerancia', 0.0)]
        if len(resultado.index)>0:
            resultado.to_parquet(f"{self.ruta}TOPOLOGIAS-{self.capa}-{k}.parquet")
            self.errores[k] = dict(cantidad=len(resultado), tiempo=f"{round(t()-ini,2)} segundos",status="errores")
        else:
            self.errores[k] = dict(cantidad=0, tiempo=f"{round(t()-ini,2)} segundos",status="Correcto")
        print(f"Se encontraron {len(resultado.index)} geometrías de {self.capa.upper()} con longitud menor a la tolerancia.")



    
    

from pathlib import Path
class operacionesGeometricas:
    def __init__(self,**datos):
        self.source = Path(datos["source"])
        self.layer = datos.get("layer","")
        self.crs = datos.get("crs","EPSG:6372")
        self.metodo = datos["metodo"]
        self.dirOut = Path(datos.get("dirOut","C:/"))
        getattr(self,self.metodo)()
   
    def convertir2parquet(self):
        import duckdb
        try:
            ddf = dgeo.read_file(self.source,layer=self.layer,npartitions=32).to_crs(crs=self.crs) if self.source.suffix==".gpkg" else dgeo.read_file(self.source,npartitions=32).to_crs(crs=self.crs)
            #ddf6372 = ddf.to_crs(crs="EPSG:6372") if ddf.crs.to_string()!="EPSG:6372" else ddf
            print(ddf)
            self.dirOut = self.source.parent.joinpath(self.layer+".parquet")
            print(ddf.crs)
            import shutil
            if self.dirOut.is_dir():
                shutil.rmtree(self.dirOut)
            elif self.dirOut.exists():
                self.dirOut.unlink()
            ddf.to_parquet(self.dirOut,compression="snappy")
            self.dirOut.rename(f"{str(self.dirOut.parent)}\\{self.dirOut.stem}")
            self.unir_particiones()
            
        except Exception as e:
            print(f"Error al convertir a parquet: {e}")
    def unir_particiones(self):
        import pyarrow.dataset as ds
        import pyarrow.parquet as pq
        print(self.dirOut)
        dataset = ds.dataset(str(self.dirOut),format="parquet",partitioning="hive")
        scanner= dataset.scanner(batch_size=50_000)
        with pq.ParquetWriter(str(self.dirOut.parent)+"\\"+self.dirOut.stem+".parquet",schema=dataset.schema,compression="zstd",compression_level=3) as writer:
            for batch in scanner.to_batches():
                writer.write_batch(batch)
        print("Unión completada con exito")
        
    def reproyectar(self):
        tmp = geo.read_file(self.source,layer=self.layer,rows=1) if self.source.suffix==".gpkg" else geo.read_file(self.source,rows=1)
        if tmp.crs.to_string()==self.crs:
            print(tmp.crs.to_string())
            self.dirOut = f"La capa {self.layer} ya se tienen una sistema de coordenadas {self.crs}"
        else:
            ddf = geo.read_file(self.source,layer=self.layer).to_crs(crs=self.crs) if self.source.suffix == ".gpkg" else geo.read_file(self.source).to_crs(crs=self.crs)
            try:
                if self.source.suffix ==".gpkg":
                    self.dirOut = f"{self.source}  capa: {self.layer}_{self.crs.split(":")[1]}"  
                    ddf.to_file(self.source,layer=f"{self.layer}_{self.crs.split(":")[1]}",driver="GPKG",overwrite=True)
                else:
                    self.dirOut = self.source.parent.joinpath(f"{self.layer}_{self.crs.split(":")[1]}{self.source.suffix}")
                    ddf.to_file(self.dirOut,driver="ESRI Shapefile")
            except Exception as e:
                print(f"Error al reproyectar: {e}")


#  Geografia.5487
