# Validador Topologico Flask

Interfaz web inicial para el motor de validacion topologica basado en GeoPandas y Dask-GeoPandas.


## Contrato actual

La web acepta uno o varios `.parquet`. El nombre base del fichero se usa como nombre de capa, por ejemplo `acueducto_l.parquet` -> `acueducto_l`. Se cargan todas las capas juntas para que las reglas que dependen de otras capas puedan encontrarlas en el mismo directorio temporal.

## Conversión y reproyección

- **Convertir a GeoParquet** acepta `.geojson`, `.json`, `.gpkg` y Shapefile. Conserva el CRS y las coordenadas de origen. Si el GeoPackage contiene varias capas, se usa la primera; para Shapefile se deben cargar juntos `.shp`, `.shx` y `.dbf` (los archivos `.prj` y `.cpg` son opcionales).
- **Reproyectar capa** acepta GeoParquet, GeoJSON, GeoPackage y Shapefile. Requiere que la capa declare un CRS de origen y recibe el código EPSG de destino. El resultado conserva el formato de origen; las reproyecciones de Shapefile se descargan como ZIP.
- La conversión y reproyección de GeoPackages procesan bloques de 1.000 entidades y las tareas se ejecutan en serie para reducir el consumo de memoria.
- Ambas operaciones se envían mediante `POST` a `/api/convert` y `/api/reproject`. El resultado se descarga al terminar y los archivos temporales se eliminan al cerrar la respuesta.

## Configuración de reglas

La sección **Configurar Reglas** muestra las reglas de cada capa en paneles desplegables y permite activar o desactivar reglas individuales, así como todas las reglas de una capa. La adición de nuevas capas ya no está disponible en la interfaz; los nombres de capa deben coincidir con el nombre del archivo GeoParquet sin extensión y los cambios se guardan en `instance/reglasTopologicas.json` y se aplican en las siguientes validaciones.

## Ejecución del motor

El adaptador web ejecuta las reglas base existentes de forma compatible y las nuevas reglas mediante el campo `metodo`, restringido a los métodos disponibles del motor. El flujo de escritorio en `engine/topologias.py` conserva su ejecución independiente.

## Uso local en otro equipo

El programa está diseñado para ejecutarse localmente en Windows. No se requieren conexiones de red ni cargas de archivos desde un navegador.

- El servidor Flask escucha únicamente en `127.0.0.1`.
- Los archivos se seleccionan con los cuadros nativos de Windows.
- Las reglas y resultados se almacenan junto al ejecutable, dentro de `instance/`.
- El ejecutable incluye Python y las dependencias; los equipos de destino no necesitan instalar Python.

### Crear el ejecutable

La compilación debe hacerse en Windows, en el mismo tipo de arquitectura que tendrán los equipos de destino. Desde una consola en la carpeta del proyecto:

1. Instala Python de 64 bits.
2. Crea y activa un entorno virtual, e instala las dependencias:

   ```powershell
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   python -m pip install --upgrade pip
   python -m pip install -r requirements.txt
   ```

3. Genera el ejecutable:

   ```powershell
   .\build_exe.bat
   ```

   También se puede ejecutar directamente `python -m PyInstaller --noconfirm --clean ValidadorTopologico.spec`.

El archivo resultante es `dist\ValidadorTopologico.exe`. Es un ejecutable de un solo archivo que incluye las plantillas, archivos estáticos, configuración inicial de reglas, datos geográficos y dependencias nativas. La primera apertura puede tardar un poco mientras se extraen los componentes incluidos.

### Usar y distribuir

1. Copia `dist\ValidadorTopologico.exe` a una carpeta local con permisos de escritura en cada equipo. No lo ejecutes desde una carpeta protegida como `C:\Program Files`.
2. Haz doble clic en `ValidadorTopologico.exe`. Se abrirá la aplicación en el navegador disponible.
3. La primera ejecución crea `instance\` junto al `.exe`; ahí se guardan las reglas modificadas, cargas y resultados. Conserva esta carpeta al actualizar el ejecutable si quieres mantener esos datos.

El ejecutable debe generarse para Windows; PyInstaller no compila de forma cruzada entre sistemas operativos. La aplicación no requiere Internet para funcionar.
