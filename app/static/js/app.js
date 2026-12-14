const input=document.querySelector('#fileInput')
const folderInput=document.querySelector('#folderInput')
const selectFilesButton=document.querySelector('#selectFilesButton')
const zone = document.querySelector('#dropzone');
let $list = $('#fileList');
const btn = document.querySelector('#validateBtn');
const form = document.querySelector('#uploadForm');
const statusBox = document.querySelector('#status');
const results = document.querySelector('#results');
let reglasTopo = null


$(document).ready(function() {
    $.get("/api/client-user", function(data) {
    $("#userBadge").text(`INEGI · ${data.username || 'Usuario'}`);
    });
    // Check if the browser supports drag and drop
    if (!('draggable' in document.createElement('span'))) {
        zone.classList.add('hidden');
        input.classList.remove('hidden');
    }
  document.querySelectorAll('.side-menu a').forEach(function(link){
        
    link.addEventListener('click',function(){
      document.querySelectorAll('#validador, #convertir-a-geoparquet, #reproyectar-capa, #configurar-reglas').forEach(function(section){
        section.hidden = section.id !== link.hash.slice(1);
      });

      document.querySelectorAll('.side-menu a').forEach(function(item){item.removeAttribute('aria-current')});
      link.setAttribute('aria-current','page');
    });
  });
   $.get("/api/rules").done(res=>{ 
        reglasTopo = res.layers
        loadRuleConfiguration(res);
    })
});


document.querySelectorAll('#toParquet, #reprojectLayerForm').forEach((fileInput) => {
    const dropzone = fileInput.closest('.file-dropzone');
    let $selection = $(".file-selection");
    const form = fileInput.closest('form');
    const secundario = form.querySelector(".secondary");
    const status = form.querySelector('.tool-status');
    const picker = form.querySelector('.gpkg-layer-picker');
    const options = picker.querySelector('.gpkg-layer-options');
    const primario = form.querySelector(".primary");   
    let layerRequest = 0;
    let dragDepth = 0;
    

    async function updateGpkgLayerOptions(res) {
        const requestId = ++layerRequest;
        
        options.replaceChildren();
        picker.hidden = !res.ok;
        if (!res.ok) {
            console.log(res.ok)
            primario.disabled=true
            status.textContent = '';
            status.classList.remove('error');
            return;
        }
        
        $selection.html(res.ruta);
        primario.disabled=false
        status.classList.remove('error');
        status.textContent = 'Consultando las capas del GeoPackage…';

        try {
            await fetch("/api/gpkg_layers", 
                {
                 method: 'POST', 
                 body: JSON.stringify({ filepath: res.ruta }), 
                headers: { 'Content-Type': 'application/json' } 
                }).then(response =>{ return response.json()}).then(payload=>{
                    console.log(payload)
                    if (!payload.ok) {
                        throw new Error(payload.message || 'No se pudieron consultar las capas.');
                    }
                    if (requestId !== layerRequest) return;
                    picker.hidden=false
                    payload.layers.forEach((layerName) => {
                        const label = document.createElement('label');
                        label.className = 'gpkg-layer-option';
                        const checkbox = document.createElement('input');
                        checkbox.type = 'checkbox';
                        checkbox.name = 'selectedLayers';
                        checkbox.value = layerName;
                        const name = document.createElement('span');
                        name.textContent = layerName;
                        label.append(checkbox, name);
                        options.append(label);
                    });
                    status.textContent = payload.layers.length
                        ? 'Marca las capas que deseas procesar.'
                        : 'El GeoPackage no contiene capas.';


        });
        } catch (error) {
            if (requestId !== layerRequest) return;
            status.classList.add('error');
            status.textContent = error.message || 'No se pudieron consultar las capas.';
            picker.hidden = true;
        } finally {
            if (requestId === layerRequest) primario.disabled=false;
        }
    }

    secundario.addEventListener('click',() =>{
        $.get("api/seleccionar_archivo/0").done(res=>{
            updateGpkgLayerOptions(res)
        })
    })

});





let $vali = $("#validateBtn")
let $status = $("#status")
let $resultado = $("#results")
let selected=[];
function setFiles(res) {
    $resultado.attr("hidden")
    res = Object(res)
    //$list.html("")
    res.ruta.forEach((file,i,a) => {
        rutas = file.split("/")
        let $item = $('<div>').addClass('file').attr("id",i.toString());
        let $name =  $("<div>").html($('<strong>').html(rutas[rutas.length-1])).addClass("nom parquet");
        let $eliminar = $("<div>").html($("<i>").addClass("fa-solid fa-trash fa-float")).addClass("del parquet")
        $item.append($name).append($eliminar.on("click",e=>{console.log(e); $(e.currentTarget.parentNode).remove();}))
        $list.append($item);
    });
    $vali.removeAttr("disabled")
    $vali.on('click',async e=>{ 
        $vali.html('<i class="fa-solid fa-spinner fa-spin-pulse fa-3x"></i>')
        $vali.attr("disabled","true")
        $status.removeClass("hidden")
        $status.html('<strong>Validando…</strong><p>El motor está cargando las capas y ejecutando sus reglas topológicas.</p>')
        
        let rules = {}
        res.ruta.forEach(r=>{tmp=r.split("/");console.log(tmp);nom=tmp[tmp.length-1].split(".")[0]; console.log(nom);   rules[nom]=reglasTopo[nom];  console.log(rules); })
    
            let ejecutor=new EjecutorTareas({iniciarUrl:"/api/comenzar_tarea",estadoUrl:"/api/estado_trabajos/{id}",intervalo:3000,timeout:0})
            let payload = await ejecutor.iniciarYEsperar({layers:res.ruta,reglas:rules,accion:"validate"},{$stat:$status,$but:$vali})    
            
            $vali.removeAttr("disabled")
            $vali.html("Comenzar Validaciones Topológicas") 
            payload.map(render)
            
        })
}


let $selParquet = $("#selectFilesButton")
$selParquet.on("click",e=>{ $.get("api/seleccionar_archivo/1").done(setFiles) })




function connectToolForm(formId, statusId, endpoint, progressMessage, accion) {
    const toolForm = document.querySelector(`#${formId}`);
    const toolStatus = document.querySelector(`#${statusId}`);
    const toolButton = toolForm.querySelector('.primary')
    const fileSelect = toolForm.querySelector('.file-selection')
    const layerPicker = toolForm.querySelector('.gpkg-layer-picker');
    

    
/************************************************************************/

    let pollIntervalId = null;
    let isChecking = false;

    function stopPolling() {
        if (pollIntervalId !== null) {
            clearInterval(pollIntervalId);
            pollIntervalId = null;
        }
        toolButton.disabled = false;
    }

    async function checkStatus(jobId) {
    // Evita solapar peticiones si el servidor tarda más que el intervalo
        if (isChecking) return;
        isChecking = true;

        try {
            const res = await fetch(`/api/estado_trabajos/${encodeURIComponent(jobId)}`);
            const data = await res.json();
            toolStatus.innerHTML = data.mensaje+" .";

            if (data.estado === "Completado") {
                stopPolling();
                let salida = ""
                data.resultado.forEach(d=>salida+= d+"<br>")
                toolButton.innerHTML="Convertir a GeoParquet"
                toolStatus.innerHTML = data.mensaje + "<br>"+ salida

            } else if (data.estado === "Fallido") {
                stopPolling();
                toolButton.innerHTML="Convertir a GeoParquet"
                toolStatus.style.display = "block";
                toolStatus.innerHTML = `Error: ${data.error || data.mensaje}`;
            }
        } catch (err) {
            console.error("Error consultando estado:", err);
        } finally {
            isChecking = false;
        }
    }

/*******************************************************************/



    toolButton.addEventListener('click', async (event) => {
        let $este = $(event.currentTarget)
        const seleccionados = [ ...layerPicker.querySelectorAll('input:checked') ];
        
        if (!seleccionados.length) {
            toolStatus.classList.add('error');
            const options = layerPicker.querySelector('.gpkg-layer-options');
            if (!options.childElementCount) {
                toolStatus.textContent = 'Selecciona al menos una capa del GeoPackage.';
            } else if (!toolStatus.textContent) {
                toolStatus.textContent = 'No se pudieron cargar las capas del GeoPackage. Selecciona de nuevo el archivo.';
            }
            return;
        }
        if (!toolForm.reportValidity()) return;
        
        
        
        let $capas = []
        for (const checkbox of seleccionados) {
            $capas.push(checkbox.value)
        }
        
        toolButton.disabled=true
        toolStatus.classList.remove('error');
        toolStatus.textContent = progressMessage;
        var datos = {gpkg:fileSelect.textContent, layers: $capas, accion:accion }
        if ($este.attr("id")=="btnReproject"){
            try{
                const epsg = toolForm.querySelector('#targetCrs')
                datos["epsg"] = epsg.value 
            }catch(error){
                toolStatus.classList.add('error');
                toolStatus.textContent = "Debe escribir un EPSG y este debe ser correcto"
                return 
                
            }
        }
        try {
            toolButton.innerHTML='<i class="fa-solid fa-spinner fa-spin-pulse fa-3x"></i>'
            await fetch(endpoint, {
                method: 'POST',
                body: JSON.stringify(datos),
                headers: {
                    'Content-Type': 'application/json'
                }
            }).then((response) => response.json()).then((data) => {
                toolStatus.innerHTML = data.estado
                pollIntervalId =setInterval(()=>checkStatus(data.id),3000);

               
            });
        } catch (error) {
            toolStatus.classList.add('error');
            toolStatus.textContent = error.message || 'No se pudo procesar la capa.';
        } finally {
            toolButton.disabled = false;
        }
    });
}

connectToolForm(
    'toParquet',
    'convertStatus',
    '/api/comenzar_tarea',
    'Convirtiendo capa...',
    'convert',
);
connectToolForm(
    'reprojectLayerForm',
    'reprojectStatus',
    '/api/comenzar_tarea',
    'Reproyectando capa...',
    'reproject',
);



/*  ****************************  REGAS    ****************************************/


const addLayerRulesForm = document.querySelector('#addLayerRulesForm');
if (addLayerRulesForm) {
    addLayerRulesForm.addEventListener('submit', async (event) => {
        event.preventDefault();
        if (!addLayerRulesForm.reportValidity()) return;

        const selectedRules = [...document.querySelectorAll('.rule-option:checked')];
        if (!selectedRules.length) {
            setRulesStatus('Selecciona al menos una regla.', true);
            return;
        }

        const rules = selectedRules.map((checkbox) => {
            const option = checkbox.closest('.available-rule');
            return {
                method: checkbox.value,
                name: option.querySelector('[data-rule-name]').value.trim(),
                layers: option.querySelector('[data-rule-layers]').value
                    .split(',')
                    .map((layer) => layer.trim())
                    .filter(Boolean),
                tolerance: option.querySelector('[data-rule-tolerance]').value,
                exceptions: option.querySelector('[data-rule-exceptions]').value.trim(),
            };
        });

        const button = document.querySelector('#saveLayerRules');
        button.disabled = true;
        setRulesStatus('Guardando configuración…');
        try {
            const response = await fetch('/api/rules', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({
                    layer: document.querySelector('#ruleLayerName').value.trim(),
                    rules,
                }),
            });
            const payload = await response.json();
            if (!response.ok || !payload.ok) {
                throw new Error(payload.message || 'No se pudo guardar la configuración.');
            }

            addLayerRulesForm.reset();
            await loadRuleConfiguration();
            setRulesStatus(`Se guardaron las reglas de ${payload.layer}.`);
        } catch (error) {
            setRulesStatus(error.message || 'No se pudo guardar la configuración.', true);
        } finally {
            button.disabled = false;
        }
    });
}

async function loadRuleConfiguration(payload) {
    const configuredRules = document.querySelector('#configuredRules');
    const availableRules = document.querySelector('#availableRules');
    configuredRules.textContent = 'Cargando reglas…';
    if (availableRules) {
        availableRules.replaceChildren();
    }

    try {
        if (!payload.ok) {
            throw new Error(payload.message || 'No se pudieron cargar las reglas.');
        }

        renderConfiguredRules(payload.layers);
        if (availableRules) {
            renderAvailableRules(payload.methods);
        }
    } catch (error) {
        configuredRules.textContent = error.message || 'No se pudieron cargar las reglas.';
    }
}

function renderConfiguredRules(layers) {
    const container = document.querySelector('#configuredRules');
    container.replaceChildren();
    const layerNames = Object.keys(layers).sort();
    if (!layerNames.length) {
        container.textContent = 'No hay capas con reglas configuradas.';
        return;
    }

    layerNames.forEach((layerName) => {
        const card = document.createElement('details');
        card.className = 'configured-layer';
        const summary = document.createElement('summary');
        const layerIsEnabled = layers[layerName].enabled !== false;
        const entries = Object.entries(layers[layerName] || {})
            .filter(([name]) => name !== '_enabled');
        const layerToggleLabel = document.createElement('label');
        layerToggleLabel.className = 'layer-name-toggle';
        const layerToggle = document.createElement('input');
        layerToggle.type = 'checkbox';
        layerToggle.role = 'switch';
        layerToggle.checked = entries.length > 0
            && layerIsEnabled
            && entries.every(([, rule]) => rule.enabled !== false);
        layerToggle.setAttribute('aria-label', `Activar todas las reglas de la capa ${layerName}`);
        layerToggle.addEventListener('click', (event) => {
            console.log(event.currentTarget); 
            console.log(this);
            event.stopPropagation();
        });
        layerToggle.addEventListener('change', () => {
            updateLayerEnabled(layerName, layerToggle.checked);
        });
        let $flecha = $("<i>").attr({"aria-hidden":"true"})
        $flecha.addClass("fa fa-caret-down")
        const title = document.createElement('strong');
        title.textContent = layerName;
        layerToggleLabel.append(layerToggle, title);
        const count = document.createElement('span');
        count.className = 'rule-count';
        count.innerHTML = `${entries.length} regla${entries.length === 1 ? '' : 's'} ${$flecha[0].outerHTML}`;
        summary.append(layerToggleLabel, count);
        card.append(summary);
        card.addEventListener('click', (event) => {
            let $fle = $(event.currentTarget)[0].children[0].children[1].children[0]
            if ($fle.classList[1]=="fa-caret-down"){
                count.innerHTML = `${entries.length} regla${entries.length === 1 ? '' : 's'} ${$flecha.removeClass("fa-caret-down").addClass("fa-caret-up")[0].outerHTML}`;
            }else{
                count.innerHTML = `${entries.length} regla${entries.length === 1 ? '' : 's'} ${$flecha.removeClass("fa-caret-up").addClass("fa-caret-down")[0].outerHTML}`;
            }
    
        });
    

        const list = document.createElement('ul');
        entries.forEach(([name, rule]) => {
            const item = document.createElement('li');
            const method = rule.metodo || (rule.funcion || '').replace(/^topo\./, '').split('(')[0];
            const details = [];
            if (rule.capas && rule.capas.length) details.push(`capas: ${rule.capas.join(', ')}`);
            if (rule.tolerancia !== undefined) details.push(`tolerancia: ${rule.tolerancia}`);
            if (rule.excepciones || rule.excepcion) details.push(`excepciones: ${rule.excepciones || rule.excepcion}`);
            const label = document.createElement('label');
            label.className = 'rule-toggle';
            const toggle = document.createElement('input');
            toggle.type = 'checkbox';
            toggle.role = 'switch';
            toggle.checked = layerIsEnabled && rule.enabled !== false;
            toggle.setAttribute('aria-label', `Activar regla ${name} de ${layerName}`);
            toggle.addEventListener('change', () => {
                updateRuleEnabled(layerName, name, toggle.checked);
            });
            const description = document.createElement('span');
            description.className = 'configured-rule-description';
            description.textContent = `${name} — ${method}${details.length ? ` (${details.join('; ')})` : ''}`;
            label.append(toggle, description);
            item.append(label);
            list.append(item);
        });
        card.append(list);
        container.append(card);
    });
}

async function updateRuleEnabled(layerName, ruleName, enabled) {
    await updateRuleConfiguration(
        `/api/rules/${encodeURIComponent(layerName)}/${encodeURIComponent(ruleName)}`,
        {enabled},
        enabled ? `Se activó la regla ${ruleName}.` : `Se desactivó la regla ${ruleName}.`,
    );
}

async function updateLayerEnabled(layerName, enabled) {
    await updateRuleConfiguration(
        `/api/rules/${encodeURIComponent(layerName)}`,
        {enabled},
        enabled
            ? `Se activaron las reglas de ${layerName}.`
            : `Se desactivaron las reglas de ${layerName}.`,
    );
}

async function updateRuleConfiguration(url, body, successMessage) {
    setRulesStatus('Guardando configuración…');
    try {
        const response = await fetch(url, {
            method: 'PATCH',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(body),
        });
        const payload = await response.json();
        if (!response.ok || !payload.ok) {
            throw new Error(payload.message || 'No se pudo actualizar la configuración.');
        }

        renderConfiguredRules(payload.layers);
        setRulesStatus(successMessage);
    } catch (error) {
        setRulesStatus(error.message || 'No se pudo actualizar la configuración.', true);
        await loadRuleConfiguration();
    }
}

function renderAvailableRules(methods) {
    const container = document.querySelector('#availableRules');
    if (!container) return;
    container.replaceChildren();
    methods.forEach(({method, name}) => {
        const card = document.createElement('div');
        card.className = 'available-rule';
        const heading = document.createElement('label');
        heading.className = 'rule-choice';
        const checkbox = document.createElement('input');
        checkbox.className = 'rule-option';
        checkbox.type = 'checkbox';
        checkbox.value = method;
        const title = document.createElement('strong');
        title.textContent = name;
        const methodName = document.createElement('span');
        methodName.textContent = method;
        heading.append(checkbox, title, methodName);

        const details = document.createElement('div');
        details.className = 'rule-details hidden';
        details.append(
            createRuleField('Nombre de regla', 'rule-name', name),
            createRuleField('Capas relacionadas (separadas por coma)', 'rule-layers', ''),
            createRuleField('Tolerancia', 'rule-tolerance', '', 'number'),
            createRuleField('Excepciones', 'rule-exceptions', ''),
        );
        card.append(heading, details);
        checkbox.addEventListener('change', () => {
            details.classList.toggle('hidden', !checkbox.checked);
            details.querySelector('[data-rule-name]').required = checkbox.checked;
        });
        container.append(card);
    });
}

function createRuleField(labelText, fieldName, value, type = 'text') {
    const label = document.createElement('label');
    label.className = 'tool-field';
    label.append(document.createTextNode(labelText));
    const input = document.createElement('input');
    input.type = type;
    input.setAttribute(`data-${fieldName}`, '');
    input.value = value;
    if (type === 'number') {
        input.min = '0';
        input.step = 'any';
    }
    label.append(input);
    return label;
}

function setRulesStatus(message, isError = false) {
    const status = document.querySelector('#rulesStatus');
    status.textContent = message;
    status.classList.toggle('error', isError);
}

function render(payload) {
    console.log(payload)
    let $resultados = $("<div>").html("Validación Terminada").addClass("resultados");
    let $totales = $("<div>").html(`Trabajo ${payload.job_id.slice(0, 8)}  ♥  ${payload.layer}  ♣  ${payload.rule_count} Reglas Topológicas`).addClass("totales");
    let gpkg = `INCONSISTENCIAS_TOPOLOGICAS_${payload.layer}.gpkg`
    let $descargar = $("<div>").html( `Las Inconsistencias encontradas se ubican en el siguiente geopackage <br> ${gpkg}`).addClass("descargar");
    $status.html($resultados).append($totales).append($descargar);
    $status.addClass("ok")
    const totalRules = payload.rule_count
    const totalErrors = payload.error_count
    
    $resumen = $("<div>").addClass("summary");
    $resumen.append($("<div>").addClass("metric").html(`<span>Capa </span><strong>${payload.layer}</strong>`));
    $resumen.append($("<div>").addClass("metric").html(`<span>Reglas ejecutadas</span><strong>${totalRules}</strong>`));
    $resumen.append($("<div>").addClass("metric").html(`<span>Errores detectados</span><strong class="${totalErrors ? 'bad' : 'ok'}">${totalErrors}</strong>`));
    $results = $("<div>").addClass("results").append($resumen);
    let pos=1
    let idInterval 
    idInterval = setInterval(moverse,3)
    function moverse(){
         window.scrollTo({
        top: pos,
        behavior: 'smooth'
      })
      pos += 1;
      if(pos==800){ clearInterval(idInterval)
        if (payload.status  == "Completados con errores"){
            //alert(`Validación Terminada Satisfactoriamente. \n Inconsistencias encontradas: ${payload.error_count} \n Se generó el archivo ${gpkg}`)
            var alerta = alertify.success('Validacion Terminada Satisfactoriamente',10,()=>{ alertify.warning(`Se encontraron ${payload.error_count} incopnsitencias`,10)})
            console.log(alerta)
            
        }
      }
    }
    layer= payload
    $layerHeader = $("<h2>").text(layer.layer);
    const layerStatus = layer.status === 'deshabilitada' ? 'Capa deshabilitada': layer.status === 'sin_reglas_activas'  ? 'Sin reglas activas': `${layer.rule_count} reglas · ${layer.error_count} errores`;
        $layerInfo = $("<p>").text(layerStatus);
        $layerRules = $("<div>");
        layer.rules.forEach((rule) => {
            $ruleDiv = $("<div>").addClass("rule");
            $ruleDiv.append($("<strong>").text(rule.name));
            $ruleDiv.append($("<span>").text(rule.time || '—'));
            $ruleDiv.append($("<span>").addClass(rule.count ? 'bad' : 'ok').text(`${rule.count} error(es)`));
            $layerRules.append($ruleDiv);
        });
        (layer.execution_errors || []).forEach((error) => {
            $errorDiv = $("<div>").addClass("rule bad");
            $errorDiv.append($("<strong>").text(error.rule));
            $errorDiv.append($("<span>").text(error.message));
            $layerRules.append($errorDiv);
        });
        $results.append($layerHeader, $layerInfo, $layerRules);

    $("#results").html($results).removeClass("hidden");
}       

