import json
import shutil
import tempfile
import uuid
import zipfile
from pathlib import Path
import os
import geopandas as geo
import dask_geopandas as dgeo

from pyproj import CRS
from werkzeug.utils import secure_filename


SOURCE_FORMATS = {".geojson", ".json", ".gpkg", ".parquet", ".shp"}
SHAPEFILE_COMPONENTS = {".shp", ".shx", ".dbf", ".prj", ".cpg"}
GEOPACKAGE_BATCH_SIZE = 10_000_000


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
            self.dirOut=self.dirOut.rename(f"{str(self.dirOut.parent)}\\{self.dirOut.stem}")
            self.unir_particiones()
            
        except Exception as e:
            print(f"Error al convertir a parquet: {e}")
    def unir_particiones(self):
        import pyarrow.dataset as ds
        import pyarrow.parquet as pq
        folder = self.dirOut
        print(folder)
        dataset = ds.dataset(str(folder),format="parquet",partitioning="hive")
        scanner= dataset.scanner(batch_size=50_000)
        a=str(folder.parent)+"\\"+folder.stem+".parquet"
        with pq.ParquetWriter(a,schema=dataset.schema,compression="zstd",compression_level=3) as writer:
            for batch in scanner.to_batches():
                writer.write_batch(batch)
        for a in folder.iterdir():
            os.remove(a)
        os.rmdir(folder)
        print("LEYENDO DE NUEVO EL PARQUET")
        tmp = geo.read_parquet(a).to_crs("ESPG:6372")
        tmp.to_file(a,index=False,overwrite=True,crs="EPSG:6372")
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







def list_geopackage_layers(source_path: Path) -> list[str]:
    try:
        print(source_path)
        layers = geo.list_layers(source_path)
    except Exception as exc:
        raise ValueError("No se pudieron consultar las capas del GeoPackage.") from exc
    return layers["name"].astype(str).tolist()


def _selected_geopackage_layers(
    source_path: Path, selected_layers: list[str]
) -> list[str]:
    available_layers = list_geopackage_layers(source_path)
    if not available_layers:
        raise ValueError("El GeoPackage no contiene capas.")
    if not selected_layers:
        raise ValueError("Selecciona al menos una capa del GeoPackage.")
    unavailable = [name for name in selected_layers if name not in available_layers]
    if unavailable:
        raise ValueError("Una o más capas seleccionadas no pertenecen al GeoPackage.")
    return list(dict.fromkeys(selected_layers))


def _read_geopackage_batches(source_path: Path, layer_name: str):
    offset = 0
    while True:
        batch = geo.read_file(
            source_path,
            layer=layer_name,
            rows=slice(offset, offset + GEOPACKAGE_BATCH_SIZE),
        )
        if batch.empty:
            return
        yield batch
        offset += len(batch)


def _write_geopackage_layer_to_parquet(
    source_path: Path, layer_name: str, output_path: Path
) -> Path:
    import pyarrow.parquet as parquet

    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_output = output_path.with_name(
        f".{output_path.name}.{uuid.uuid4().hex}.tmp"
    )
    writer = None

    try:
        with tempfile.TemporaryDirectory(dir=output_path.parent) as temporary_dir:
            chunk_path = Path(temporary_dir) / "chunk.parquet"
            for batch in _read_geopackage_batches(source_path, layer_name):
                batch.to_parquet(chunk_path, index=False)
                table = parquet.read_table(chunk_path)
                chunk_path.unlink()

                metadata = dict(table.schema.metadata or {})
                geo_metadata = metadata.get(b"geo")
                if geo_metadata is None:
                    raise ValueError(
                        "No se pudo generar metadatos GeoParquet para la capa."
                    )

                geo_definition = json.loads(geo_metadata)
                for geometry in geo_definition.get("columns", {}).values():
                    geometry.pop("geometry_types", None)
                    geometry.pop("bbox", None)
                metadata[b"geo"] = json.dumps(
                    geo_definition, separators=(",", ":"), sort_keys=True
                ).encode("utf-8")
                table = table.replace_schema_metadata(metadata)

                schema = table.schema
                if writer is None:
                    writer = parquet.ParquetWriter(
                        temporary_output, schema, compression="snappy"
                    )
                else:
                    if not table.schema.equals(schema, check_metadata=False):
                        raise ValueError(
                            "La estructura de atributos cambió entre bloques."
                        )
                    table = table.replace_schema_metadata(schema.metadata)
                writer.write_table(table)

        if writer is None:
            raise ValueError("La capa seleccionada no contiene entidades.")
        writer.close()
        writer = None
        temporary_output.replace(output_path)
        return output_path
    finally:
        if writer is not None:
            writer.close()
        if temporary_output.exists():
            temporary_output.unlink()


def convert_geopackage_layer_to_parquet(
    source_path: Path, layer_name: str, output_path: Path
) -> Path:
    _selected_geopackage_layers(source_path, [layer_name])
    return _write_geopackage_layer_to_parquet(source_path, layer_name, output_path)


def read_layer(source_path: Path, layer_name: str | None = None):
    suffix = source_path.suffix.lower()
    if suffix not in SOURCE_FORMATS:
        raise ValueError(f"Formato no admitido: {suffix or 'desconocido'}.")

    try:
        if suffix == ".parquet":
            return geo.read_parquet(source_path)
        if suffix == ".gpkg":
            layers = list_geopackage_layers(source_path)
            if not layers:
                raise ValueError("El GeoPackage no contiene capas.")
            selected_layer = layer_name or layers[0]
            if selected_layer not in layers:
                raise ValueError("La capa seleccionada no pertenece al GeoPackage.")
            return geo.read_file(source_path, layer=selected_layer)
        return geo.read_file(source_path)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("No se pudo leer la capa. Verifica el archivo y sus componentes.") from exc


def convert_to_geoparquet(source_path: Path, output_path: str, layer_name: str | None = None)-> str:
    if source_path.suffix.lower() == ".parquet":
        return "La capa ya está en formato GeoParquet."
    print(source_path,layer_name)
    layer = read_layer(source_path, layer_name)
    try:
        layer.to_parquet(output_path, index=False)
    except Exception as exc:
        return f"No se pudo convertir la capa a GeoParquet. Error: {exc}"
    return output_path


def convert_geopackage_layers(source_path, selected_layers, output_dir):
    layers = _selected_geopackage_layers(source_path, selected_layers)
    print(layers)
    if len(layers) == 1:
        output_path = f"{output_dir}/{source_path.stem}.parquet"
        return convert_to_geoparquet(Path(source_path), output_path, layers[0])

    outputs = []
    for index, layer_name in enumerate(layers, start=1):
        safe_name = secure_filename(layer_name) or "capa"
        output_path = f"{output_dir}/{safe_name}.parquet"
        print(output_path)
        outputs.append(convert_to_geoparquet(Path(source_path), output_path, layer_name))
    print(outputs)
    outzip_path = f"{output_dir}/{source_path.stem}_capas.zip"
    with zipfile.ZipFile(Path(outzip_path), "w", zipfile.ZIP_DEFLATED) as archive:
        for layer_path in outputs:
            archive.write(layer_path, layer_path)
    return outzip_path


def reproject_layer(
    source_path: Path,
    target_crs: str,
    output_dir: Path,
    layer_name: str | None = None,
):
    if source_path.suffix.lower() == ".gpkg":
        selected_layers = (
            [layer_name]
            if layer_name
            else list_geopackage_layers(source_path)[:1]
        )
        available_layers = _selected_geopackage_layers(
            source_path, selected_layers
        )
        return reproject_geopackage_layers(
            source_path, target_crs, available_layers, output_dir
        )

    layer = read_layer(source_path, layer_name)
    if layer.crs is None:
        raise ValueError("La capa de origen no declara un CRS y no se puede reproyectar.")

    epsg = target_crs.strip().upper().removeprefix("EPSG:").strip()
    if not epsg.isdecimal():
        raise ValueError("Especifica un código EPSG válido, por ejemplo EPSG:4326.")
    try:
        destination_crs = CRS.from_epsg(int(epsg))
        projected = layer.to_crs(destination_crs)
    except Exception as exc:
        raise ValueError("No se pudo reproyectar la capa al EPSG indicado.") from exc

    suffix = source_path.suffix.lower()
    output_stem = source_path.stem
    if suffix == ".parquet":
        output_path = output_dir / f"{output_stem}.parquet"
        projected.to_parquet(output_path, index=False)
    elif suffix in {".geojson", ".json"}:
        output_path = output_dir / f"{output_stem}.geojson"
        projected.to_file(output_path, driver="GeoJSON")
    else:
        shapefile_dir = output_dir / output_stem
        shapefile_dir.mkdir()
        shapefile_path = shapefile_dir / f"{output_stem}.shp"
        projected.to_file(shapefile_path, driver="ESRI Shapefile")
        output_path = output_dir / f"{output_stem}.zip"
        
        with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as archive:
            for component in shapefile_dir.iterdir():
                archive.write(component, component.name)
        shutil.rmtree(shapefile_dir)

    nom = str(output_path).split("\\")
    return f"{nom[-2]}/{nom[-1]}"


def reproject_geopackage_layers(
    source_path: Path,
    target_crs: str,
    selected_layers: list[str],
    output_dir: Path,
):
    layers = _selected_geopackage_layers(source_path, selected_layers)
    epsg = target_crs.strip().upper().removeprefix("EPSG:").strip()
    if not epsg.isdecimal():
        raise ValueError("Especifica un código EPSG válido, por ejemplo EPSG:4326.")
    try:
        destination_crs = CRS.from_epsg(int(epsg))
    except Exception as exc:
        raise ValueError("No se pudo reproyectar la capa al EPSG indicado.") from exc

    output_path = output_dir / f"{source_path.stem}_reproyectado.gpkg"
    temporary_output = output_dir / (
        f".{output_path.stem}.{uuid.uuid4().hex}.tmp.gpkg"
    )

    try:
        for layer_name in layers:
            wrote_layer = False
            mode = "a" if temporary_output.exists() else "w"
            for batch in _read_geopackage_batches(source_path, layer_name):
                if batch.crs is None:
                    raise ValueError(
                        "La capa de origen no declara un CRS y no se puede reproyectar."
                    )
                projected = batch.to_crs(destination_crs)
                projected.to_file(
                    temporary_output,
                    layer=layer_name,
                    driver="GPKG",
                    mode=mode,
                )
                mode = "a"
                wrote_layer = True
            if not wrote_layer:
                raise ValueError("La capa seleccionada no contiene entidades.")

        temporary_output.replace(output_path)
    finally:
        if temporary_output.exists():
            temporary_output.unlink()

    return f"{output_path.parent.name}/{output_path.name}"
