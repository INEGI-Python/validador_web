import pandas as pan
import geopandas as geo
import dask_geopandas as dgeo
from dask.distributed import Client, LocalCluster
import dask.dataframe as  dd
from shapely.geometry import Point
from time import time as t
from pathlib import Path
import sys,os
import psutil
import datetime as dt   
from dotenv import load_dotenv
load_dotenv()
from subprocess import run as cmd






RESOURCE_ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
NATIONAL_POLYGON = RESOURCE_ROOT / "engine" / "poligono_nacional_a.parquet"

def fecha(t = dt.datetime.today()):
    mes = ["Ene","Feb","Mar","Abr","May","Jun","Jul","Ago","Sep","Oct","Nov","Dic"]
    d = str(t)[5:-5]
    return f"| {d[3:5]} de {mes[int(d[0:2])-1] } {d[6:]} |"


def log(txt,tipo=0):
    a = open("depurar.log","a+")
    if tipo == 1:
        cmd(["color","4"],shell=True)
    msg = f"{fecha()} | {os.environ.get("tarea_id")} - {txt}\n"
    a.write(msg)
    a.close()
    cmd(["color","0"],shell=True)



class Topo:
    def __init__(self,ruta,capa,reglas,tarea_id=None,campos=["geometry"]):
        self.ruta = ruta
        self.capa = capa
        self.reglas = reglas
        self.campos = campos
        self.tarea_id = tarea_id
        self.errores = {}
        self.cpuServer = self.checaCPU()
        self.particiones = self._particiones_por_tamano()
        self.__capa = self.capaVali()
        print(self.__capa)

    def checaCPU(self):
        ram_gb = psutil.virtual_memory().total / (1024**3)
        ram_disp_gb = psutil.virtual_memory().available / (1024**3)
        cpu_cores = os.cpu_count()
        cpu=dict(ram_gb=ram_gb,ram_disp_gb=ram_disp_gb,cpu_cores=cpu_cores)
        print(cpu)
        return cpu
    
    def tamCapa(self, capa=None):
        """Devuelve el tamaño en bytes del geoparquet sin cargar sus datos."""
        archivo = Path(self.ruta) / f"{capa or self.capa}.parquet"
        if archivo.is_file():
            return archivo.stat().st_size
        return sum(p.stat().st_size for p in archivo.rglob("*") if p.is_file()) if archivo.is_dir() else 0

    def _particiones_por_tamano(self, capa=None):
        # Apunta a particiones de hasta 128 MiB y evita exceder dos por núcleo.
        tamano = self.tamCapa(capa)/1024/1024
        particiones = int(tamano/128)
        tam_part = tamano/particiones
        particion=dict(_particiones=particiones,tamParticion=tam_part,tamanoFile=tamano)
        print(particion)
        return particion
        

    def capaVali(self):
        print(self.particiones)
        _capa=dgeo.read_parquet(f"{self.ruta}{self.capa}.parquet",gather_spatial_partitions=False,columns=self.campos).repartition(npartitions=self.particiones.get("_particiones",8))
        log(f"Se cargo la capa {self.capa}")
        return _capa
    def getCapaAux(self,_aux,campos=["geometry"]):
        _capaAux=dgeo.read_parquet(_aux,gather_spatial_partitions=False,columns=campos).repartition(npartitions=self.particiones.get("_particiones",8))
        return _capaAux.spatial_shuffle(by="hilbert")
    def get_capa(self,spatial=False):
        return self.__capa.spatial_shuffle(by="hilbert",npartitions=self.particiones) if spatial else self.__capa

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

    def no_separado(self,k):
        log(f" | {self.capa.upper()} | Si dos o mas elementos de esta capa esta juntos")
        capaVali = self.get_capa()
        buffer = capaVali.buffer(1)
        buffer = geo.GeoDataFrame(geometry=buffer, crs= capaVali.crs)
        d_buff = dgeo.from_geopandas(buffer,npartitions=self.particiones.get("_particiones",8)).spatial_shuffle(by="hilbert")
        juntos = dgeo.sjoin(capaVali,d_buff,how="inner",predicate="")



    def fuera_de(self,k):
        log(f"| {k} | Inicia reglas. Creando indie espacial...")
        capaVali = self.get_capa(True)
        log(f"| {k} | FIN de Spatial shuffle")
        ini=t()
        capas = self.reglas[k]['capas']
        array_dentro,capas_faltantes=[],[]
        for  c in capas:
            _capa = Path(self.ruta).joinpath(f"{c}.parquet")
            _aux = NATIONAL_POLYGON if c=="poligono_nacional_a" else _capa
            if _aux.exists():
                ddf = self.getCapaAux(_aux,['geoid','geometry'])
                if capaVali.crs != ddf.crs: ddf = ddf.to_crs(capaVali.crs)
                dentro = dgeo.sjoin(capaVali,ddf, how="inner", predicate="within")
                print(dentro)
                array_dentro.append(dentro)
            else:
                capas_faltantes.append(_capa)
        dentro = array_dentro[0] if len(array_dentro)==1 else pan.concat(array_dentro,ignore_index=True)
        lista_dentro = list(dentro.index)
        try:
            afuera = capaVali[~capaVali.index.isin(lista_dentro)]
            afuera.to_parquet(f"{self.ruta}TOPOLOGIAS-{self.capa}-{k}.parquet")
            self.errores[k] = dict(cantidad=len(afuera),tiempo=f"{round(t()-ini,2)} segundos",capas_faltantes=capas_faltantes)
            log(f"Regla Topologica 'Fuera de' se valido satisfactoriamente")
            del capaVali, dentro, afuera,capas, array_dentro
        except Exception as e:            
            self.errores[k] = dict(status="error",cantidad=0,descripcion=f"Ocurrió un error al ejecutar esta regla {k} - {e}")
            log(e)
            print(e)
        finally:
            log("Finalizo Fuera de")

    def nodos_colgantes(self,k):
        ini=t()
        capaVali = self.get_capa()
        tol = self.reglas.get(k, {}).get('tolerancia', 0.0)
        log(f"Obteniendo Dangles de la capa {self.capa.upper()} usando una tolerancia de {tol}")

        # Recorremos cada geometría de la capa y tomamos los extremos de cada tramo
        puntos = []
        for geom in capaVali.geometry:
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
        resultado=geo.GeoDataFrame(geometry=dangles, crs=capaVali.crs)
        resultado.to_parquet(f"{self.ruta}TOPOLOGIAS-{self.capa}-{k}.parquet")
        #resultado.to_file(f"{self.ruta}INCONSISTENCIAS_TOPOLOGICAS_{self.capa}.gpkg",layer=k,driver="GPKG")
        self.errores[k] = dict(cantidad=len(dangles),tiempo=f"{round(t()-ini,2)} segundos")
        return resultado

    def pseudonodos(self,k):
        ini=t()
        capa = self.get_capa()
        dangles=self.nodos_colgantes("dangles")
        d_dangles = dgeo.from_geopandas(dangles).repartition(npartitions=self.particiones)
        d_dangles_ord = d_dangles.spatial_shuffle(by="hilbert",npartitions=self.particiones)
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
        log(f"Si la capa {self.capa.upper()} tiene uno o mas o mas elementos de la misma capa sobrepuestos entre ellos -  {k} ")
        ini = t()
        datos = self.get_capa()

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
        izquierda = izquierda.repartition(npartitions=self.particiones)
        derecha = derecha.repartition(npartitions=self.particiones)

        izquierda.calculate_spatial_partitions()
        derecha.calculate_spatial_partitions()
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
        log(f"Se encontraron {cantidad} geometrías de {self.capa.upper()} sobrepuestas entre sí.")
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
            log(f"Regla Topologica {k} se valido satisfactoriamente")
        except Exception as e:
            self.errores[k] = dict(status="error",cantidad=0,descripcion=f"Ocurrió un error al ejecutar esta regla {k} - {e}")
            log(e)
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
            log(f"Regla Topologica {k} se valido satisfactoriamente")
        except Exception as e:
            self.errores[k] = dict(status="error",cantidad=0,descripcion=f"Ocurrió un error al ejecutar esta regla {k} - {e}")
            log(e)
            print(e)

    def intersecar_con(self,k):
        try:
            capaVali=self.get_capa()
            ini = t()
            capas = self.reglas[k].get("capas", [])
            print(f"Si la capa {self.capa.upper()} interseca con alguna de las capas {capas}")

            ruta_capa_validar = Path(self.ruta) / f"{self.capa}.parquet"
            array_interseca = []
            for c in capas:
                ruta_capa_comparar = Path(self.ruta) / f"{c}.parquet"
                df = self.getCapaAux(ruta_capa_comparar)
                if capaVali.crs != df.crs:
                    df = df.to_crs(capaVali.crs)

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
            log(f"Regla Topologica {k} se valido satisfactoriamente")
        except Exception as e:
            self.errores[k] = dict(status="error", cantidad=0, descripcion=f"Ocurrió un error al ejecutar esta regla {k} - {e}")
            log(e)
            print(e)

    def multiparte(self,k):
        try:
            capaVali=self.get_capa()
            ini=t()
            from shapely import MultiLineString
            multiparte = [v[0] for v in capaVali.iterrows() if isinstance(v[1].geometry,MultiLineString)]
            resultado = capaVali.loc[multiparte]
            if not resultado.empty:
                resultado.to_parquet(f"{self.ruta}TOPOLOGIAS-{self.capa}-{k}.parquet")
            log(f"Si la capa {self.capa.upper()} tiene algun elemento que sea {k}. Se encontraron {len(multiparte)} geometrías multiparte.")
            self.errores[k] = dict(cantidad=len(multiparte), tiempo=f"{round(t()-ini,2)} segundos")
            del multiparte,resultado
        except Exception as e:
            self.errores[k] = dict(status="error",cantidad=0,descripcion=f"Ocurrió un error al ejecutar esta regla {k} - {e}")
            log(e)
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
            log(f"Regla Topologica {k} se valido satisfactoriamente")
        except Exception as e:
            self.errores[k] = dict(status="error",cantidad=0,descripcion=f"Ocurrió un error al ejecutar esta regla {k} - {e}")
            log(e)
            print(e)
 
    def extremos_no_conectan(self,k):
        print(f"Si la capa {self.capa.upper()} en alguno de sus extremos no interseca con algun elemento de las capas {self.reglas[k].get('capas')}")
        ini = t()
        capas = self.reglas[k].get('capas', [])
        tolerancia = self.reglas[k].get('tolerancia', 0.0)
        capaVali=self.get_capa()
        # Crear un punto por cada extremo de cada geometría lineal.
        extremos = []
        for idx, geom in capaVali.geometry.items():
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

        puntos = geo.GeoDataFrame(extremos, geometry='geometry', crs=capaVali.crs)
        if tolerancia > 0 and not puntos.empty:
            puntos['geometry'] = puntos.geometry.buffer(tolerancia)

        conectados = set()
        if not puntos.empty:
            puntos['extremo_id'] = range(len(puntos))
            for nombre_capa in capas:
                comparacion = dgeo.read_parquet(
                    f"{self.ruta}{nombre_capa}.parquet", columns=['geometry']
                ).to_crs(capaVali.crs)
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
        log(f"Si la capa {self.capa.upper()} tiene algun elemento que sea menor a la tolerancia {self.reglas[k].get('tolerancia')}")
        _capa=self.get_capa()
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
        self.source = Path(datos.get("source",""))
        self.layer = datos.get("layer","")
        self.crs = datos.get("crs","EPSG:6372")
        self.metodo = datos.get("metodo","")
        self.dirOut = Path(datos.get("dirOut",""))
        getattr(self,self.metodo)()
   
    def convertir2parquet(self):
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
        folder = self.dirOut
        dataset = ds.dataset(str(folder),format="parquet",partitioning="hive")
        scanner= dataset.scanner(batch_size=50_000)
        with pq.ParquetWriter(str(folder.parent)+"\\"+folder.stem+".parquet",schema=dataset.schema,compression="zstd",compression_level=3) as writer:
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
