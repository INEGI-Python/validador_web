import pandas as pan
import geopandas as geo
import dask_geopandas as dgeo
from dask.distributed import Client, LocalCluster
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
    def __init__(self,ruta,capa,reglas,tarea_id=None):
        self.ruta = ruta
        self.capa = capa
        self.reglas = reglas
        self.tarea_id = tarea_id
        self.capaVali = None
        self.errores = {}
        self.cargarDatos()

        
    def log(self,txt):
        a = open("depurar.log","a+")
        a.write(f"{fecha()} - {self.tarea_id} - {txt}\n")
        a.close()
    def cargarDatos(self):
        self.capaVali = dgeo.read_parquet(f"{self.ruta}{self.capa}.parquet",npartitions=4)
        self.log(f"Se cargo la capa {self.capa}")
    def getCapa(self,compute=False):
        return self.capaVali.compute() if compute else self.capaVali.copy()
        #return capa.spatial_shuffle(by="hilbert",)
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
        if datos.empty:
            resultado = datos.copy()
        else:
            # Use a positional identifier so this also works when the source
            # index is duplicated or has a non-integer type.
            izquierda = datos[['geometry']].copy()
            derecha = datos[['geometry']].copy()
            izquierda['_id_izq'] = range(len(izquierda))
            derecha['_id_der'] = range(len(derecha))
            pares = geo.sjoin(
                izquierda, derecha, how='inner', predicate='overlaps',
                lsuffix='izq', rsuffix='der'
            )
            pares = pares[pares['_id_izq'] < pares['_id_der']]
            posiciones = set(pares['_id_izq'].tolist()) | set(pares['_id_der'].tolist())
            resultado = datos.iloc[sorted(posiciones)].copy() if posiciones else datos.iloc[0:0].copy()

        if not resultado.empty:
            resultado.to_parquet(f"{self.ruta}TOPOLOGIAS-{self.capa}-{k}.parquet")
            #resultado.to_file(f"{self.ruta}INCONSISTENCIAS_TOPOLOGICAS_{self.capa}.gpkg", layer=k, driver="GPKG")
        cantidad = len(resultado)
        self.log(f"Se encontraron {cantidad} geometrías de {self.capa.upper()} sobrepuestas entre sí.")
        self.errores[k] = dict(cantidad=cantidad, tiempo=f"{round(t()-ini,2)} segundos")
        
    def sobreponerse_mismo(self,k):
        try:
            ini = t()
            resultado = self.capaVali.loc[
                [i for i, geom in enumerate(self.capaVali.geometry)
                if geom is not None and not geom.is_empty and
                ((geom.geom_type in ('LineString', 'LinearRing', 'MultiLineString') and not geom.is_simple)
                or (geom.geom_type in ('Polygon', 'MultiPolygon') and not geom.is_valid))]
            ].copy()
            if not resultado.empty:
                resultado.to_parquet(f"{self.ruta}TOPOLOGIAS-{self.capa}-{k}.parquet")

                #resultado.to_file(f"{self.ruta}INCONSISTENCIAS_TOPOLOGICAS_{self.capa}.gpkg", layer=k, driver="GPKG")
            cantidad = len(resultado)
            print(f" {cantidad} elementos autointersecados.")
            self.errores[k] = dict(cantidad=cantidad, tiempo=f"{round(t()-ini,2)} segundos")
            del resultado
        except Exception as e:
            self.errores[k] = dict(status="error",cantidad=0,descripcion=f"Ocurrió un error al ejecutar esta regla {k} - {e}")
            self.log(e)
            print(e)
        
    def intersecar_mismo(self,k):
        try:
            ini = t()
            posiciones = [
                i for i, geom in enumerate(self.capaVali.geometry)
                if geom is not None and not geom.is_empty
                and geom.geom_type in ('LineString', 'LinearRing', 'MultiLineString')
                and not geom.is_simple
            ]
            resultado = self.capaVali.loc[posiciones]
            if not resultado.empty:
                resultado.compute().to_parquet(f"{self.ruta}TOPOLOGIAS-{self.capa}-{k}.parquet")
                self.errores[k] = dict(cantidad=len(resultado),tiempo=f"{round(t()-ini,2)} segundos")
                self.log(f"Regla Topologica {k} se valido satisfactoriamente")
                del posiciones,resultado
        except Exception as e:
            self.errores[k] = dict(status="error",cantidad=0,descripcion=f"Ocurrió un error al ejecutar esta regla {k} - {e}")
            self.log(e)
            print(e)


    def intersecar_con(self,k):
        ini=t()
        try:
            interseca = None
            capas = self.reglas[k].get("capas")
            capaVali = self.capaVali.spatial_shuffle(by="hilbert")
            array_inter,capas_faltante=[],[]
            for c in capas:
                _capa = Path(self.ruta).joinpath(f"{c}.parquet")
                if _capa.is_file():
                    df = dgeo.read_parquet(f"{self.ruta}{c}.parquet",npartitions=4).spatial_shuffle(by="hilbert")
                    if self.capaVali.crs != df.crs: df = df.to_crs(self.capaVali.crs)
                    interseca = dgeo.sjoin(capaVali,df)
                    interseca["interseca"]=c
                    array_inter.append(interseca)
                else:
                    capas_faltante.append(_capa)
            total_intersecan = pan.concat(array_inter,ignore_index=True) if len(array_inter)>1 else array_inter[0] 
            total_intersecan.compute().to_parquet(f"{self.ruta}TOPOLOGIAS-{self.capa}-{k}.parquet")
            self.errores[k] = dict(cantidad=len(total_intersecan),tiempo=f"{round(t()-ini,2)} segundos", capas_faltantes=capas_faltante)
            self.log(f"Regla Topologica {k} se valido satisfactoriamente")
            del capas,array_inter,interseca,total_intersecan
        except Exception as e:
            self.errores[k] = dict(status="error",cantidad=0,descripcion=f"Ocurrió un error al ejecutar esta regla {k} - {e}")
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
            ini=t()
            capas = self.reglas[k].get('capas', [])
            print(f"Si la capa {self.capa.upper()} se sobrepone con alguna de las capas {capas}")
            array_sobre,sobrepone=[],None
            for c in capas:
                df = dgeo.read_parquet(f"{self.ruta}{c}.parquet",npartitions=4)
                if self.capaVali.crs != df.crs: df = df.to_crs(self.capaVali.crs)
                sobrepone = dgeo.sjoin(self.capaVali,df,how="inner",predicate="overlap")
                sobrepone["sobrepone"]=c
                array_sobre.append(sobrepone)
            total_sobrepone = pan.concat(array_sobre,ignore_index=True) if len(array_sobre)>1 else array_sobre[0]
            total_sobrepone.compute().to_parquet(f"{self.ruta}TOPOLOGIAS-{self.capa}-{k}.parquet")
            self.errores[k] = dict(cantidad=len(total_sobrepone),tiempo=f"{round(t()-ini,2)} segundos")
            self.log(f"Regla Topologica {k} se valido satisfactoriamente")
            del capas,array_sobre,sobrepone,total_sobrepone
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
        print(f"Si la capa {self.capa.upper()} tiene algun elemento que sea menor a la tolerancia {self.reglas[k].get('tolerancia')}")
        ini=t()
        resultado = self.capaVali[self.capaVali.geometry.length < self.reglas[k].get('tolerancia', 0.0)].copy()
        if not resultado.empty:
            resultado.to_parquet(f"{self.ruta}TOPOLOGIAS-{self.capa}-{k}.parquet")
        print(f"Se encontraron {len(resultado)} geometrías de {self.capa.upper()} con longitud menor a la tolerancia.")
        self.errores[k] = dict(cantidad=len(resultado), tiempo=f"{round(t()-ini,2)} segundos")



    
    

from pathlib import Path
class operacionesGeometricas:
    def __init__(self,**datos):
        self.source = Path(datos["source"])
        self.layer = datos.get("layer","")
        self.crs = datos.get("crs","EPSG:6372")
        self.metodo = datos["metodo"]
        getattr(self,self.metodo)()
   
    def convertir2parquet(self):
        try:
            ddf = dgeo.read_file(self.source,layer=self.layer,npartitions=8).to_crs(crs=self.crs) if self.source.suffix==".gpkg" else dgeo.read_file(self.source,npartitions=8).to_crs(crs=self.crs)
            #ddf6372 = ddf.to_crs(crs="EPSG:6372") if ddf.crs.to_string()!="EPSG:6372" else ddf
            self.dirOut = self.source.parent.joinpath(self.layer+".parquet")
            print(ddf.crs)
            import shutil
            if self.dirOut.is_dir():
                shutil.rmtree(self.dirOut)
            elif self.dirOut.exists():
                self.dirOut.unlink()
            ddf.compute().set_crs(self.crs).to_parquet(self.dirOut, index=False)
            
        except Exception as e:
            print(f"Error al convertir a parquet: {e}")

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
