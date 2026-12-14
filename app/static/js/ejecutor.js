// Ejecuta tareas pesadas en el servidor y consulta su estado periódicamente.

(function (global) {
    "use strict";

    class EjecutorTareas {
        constructor(opciones = {}) {
            this.iniciarUrl = opciones.iniciarUrl || "/api/comenzar_tarea";
            this.estadoUrl = opciones.estadoUrl || "/api/estado_trabajos/{id}";
            this.intervalo = opciones.intervalo || 5000;
            this.timeout = opciones.timeout || 0;
            this.timers = new Map();
        }

        async iniciar(datos = {}) {
            const respuesta = await fetch(this.iniciarUrl, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(datos)
            });

            if (!respuesta.ok) {
                throw new Error(await this._mensajeError(respuesta, "No se pudo iniciar la tarea"));
            }

            const tarea = await respuesta.json();
            const id = tarea.task_id || tarea.id;
            if (!id) {
                throw new Error("El servidor no devolvió el identificador de la tarea");
            }

            this._emit("iniciada", { id, tarea });
            return id;
        }

        async iniciarYEsperar(datos = {}, opciones = {}) {
            const id = await this.iniciar(datos);
            return this.esperar(id, opciones);
        }

        esperar(id, opciones = {}) {
            const intervalo = opciones.intervalo || this.intervalo;
            const $stat = opciones.$stat || null;
            const $but = opciones.$but || null;

            return new Promise((resolve, reject) => {
                let temporizador = null;
                let timeout = null;
                let detenido = false;

                const limpiar = () => {
                    if (temporizador) clearInterval(temporizador);
                    if (timeout) clearTimeout(timeout);
                    this.timers.delete(id);
                };

                const finalizar = (error, resultado=0) => {
                    if (detenido) return;
                    detenido = true;
                    limpiar();
                    if (error) {reject(error);
                    $but.html("ERROR MORTAL")}
                    else resolve(resultado);
                };

                const consultar = async () => {
                    try {
                        const url = this.estadoUrl.replace("{id}", encodeURIComponent(id));
                        const respuesta = await fetch(url, { headers: { "Accept": "application/json" } });

                        if (!respuesta.ok) {
                            throw new Error(await this._mensajeError(respuesta, "No se pudo consultar la tarea"));
                        }

                        const tarea = await respuesta.json();

                        const estado = tarea.estado.toLowerCase();
                        const mensaje = tarea.mensaje || tarea.message || "";
                        $stat.html(`${mensaje}...`);
                        let $progreso = $("<div>").attr("id","contenedorReglas")
                        console.log(tarea.reglas)
                        tarea.reglas.forEach(e => {
                            let $_rule = $("<div>").html(e).addClass("listaReglas")
                            if (tarea.reglas_ejecutadas.includes(e))
                                $_rule.removeClass("regla_activa").addClass("regla_ejec")
                            if (tarea.regla_activa==e)
                                $_rule.addClass("regla_activa")
                            $progreso.append($_rule)
                        });
                        $stat.html($progreso)
                            
                    
                        this._emit("estado", { id, tarea });

                        if (estado === "completada" || estado === "completado" || estado === "completed" || estado === "success") {
                            finalizar(null, tarea.resultado !== undefined ? tarea.resultado : tarea);
                        } else if (estado === "fallida" || estado === "fallido" || estado === "failed" || estado === "error") {


                         finalizar(tarea.error, tarea.resultado !== undefined ? tarea.resultado : tarea);

                        }
                    } catch (error) {
                        if (opciones.reintentarErrores === true) {
                            this._emit("error", { id, error });
                        } else {
                            finalizar(error);
                        }
                    }
                };

                this.timers.set(id, () => finalizar(new Error("Consulta cancelada")));
                consultar();
                temporizador = setInterval(consultar, intervalo);

                const limite = opciones.timeout !== undefined ? opciones.timeout : this.timeout;
                if (limite > 0) {
                    timeout = setTimeout(() => finalizar(new Error("Tiempo de espera agotado para la tarea")), limite);
                }
            });
        }

        cancelar(id) {
            const cancelar = this.timers.get(id);
            if (cancelar) cancelar();
        }

        async _mensajeError(respuesta, predeterminado) {
            try {
                const cuerpo = await respuesta.json();
                return cuerpo.error || cuerpo.mensaje || predeterminado;
            } catch (_error) {
                return predeterminado;
            }
        }

        _emit(nombre, detalle) {
            if (typeof global.CustomEvent === "function") {
                global.dispatchEvent(new global.CustomEvent(`ejecutor:${nombre}`, { detail: detalle }));
            }
        }
    }

    global.EjecutorTareas = EjecutorTareas;

    if (typeof module !== "undefined" && module.exports) {
        module.exports = EjecutorTareas;
    }
})(typeof window !== "undefined" ? window : globalThis);
