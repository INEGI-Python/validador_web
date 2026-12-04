import shutil
import uuid
from pathlib import Path
from flask import current_app
from werkzeug.utils import secure_filename

from engine.adapter import discover_parquet_layers, validate_layer
import app.routes.api


def prepare_and_validate(files,reglas,job):
    job_id = job.get("id", str(uuid.uuid4()))

    workdir = Path(Path(files[0]).as_posix().replace(Path(files[0]).name,""))
    results = []
    for file in reglas.keys():
        #nom = Path(file).name
        #nom_rule = Path(file).stem
        app.routes.api.actualizar_tarea(job_id, f"Validando capa: {file}", "validando")
        results.append(validate_layer(workdir,file,reglas.get(file,[]),tarea_id=job_id))
        results[-1]["job_id"] = job_id
    return  results
