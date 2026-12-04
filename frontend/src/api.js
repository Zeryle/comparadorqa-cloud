/* static/js/api.js — un solo contrato para hablar con el servidor (F-03).

   api(ruta, {cuerpo, signal}) nunca lanza: resuelve siempre a
   {ok, status, datos, error, red, abortado}.
   - Con `cuerpo` es un POST JSON (el servidor exige Content-Type y mismo origen);
     sin él, un GET.
   - ok: respondió 2xx con JSON. datos: ese JSON, también en un 4xx/5xx (un 409
     de /api/compare trae `motivo`); null si no era JSON o no hubo respuesta.
   - error: '' si ok. Si no, el texto para la persona: el `error` del servidor
     (un 500 trae su id: dile ese id a quien mantiene el servidor, la traza
     está en su registro), «HTTP N (respuesta ilegible del servidor)» o «Sin
     respuesta del servidor (…)».
   - red: no hubo respuesta (servidor caído, red, la página recargándose).
     abortado: la cortó `signal` (Cancelar).
   Un 2xx puede traer un `error` que es parte de la respuesta (un trabajo en
   estado «error», /api/drive sin token o con un aviso de Drive): eso se mira
   en `datos`. La prueba tests/test_frontend.cjs. */
export function api(ruta, op){
  op = op || {};
  const init = {};
  if(op.cuerpo !== undefined){
    init.method = 'POST';
    init.headers = {'Content-Type': 'application/json'};
    init.body = JSON.stringify(op.cuerpo);
  }
  if(op.signal) init.signal = op.signal;
  const sinRespuesta = e => {
    const abortado = !!(e && e.name === 'AbortError');
    return {ok: false, status: 0, datos: null, red: true, abortado,
            error: abortado ? 'Cancelada' : 'Sin respuesta del servidor (' + ((e && e.message) || e) + ')'};
  };
  let pedido;
  try { pedido = fetch(ruta, init); } catch(e){ return Promise.resolve(sinRespuesta(e)); }
  return Promise.resolve(pedido).then(r => {
    const status = r.status, bien = status >= 200 && status < 300;
    return Promise.resolve().then(() => r.json()).then(
      datos => ({ok: bien, status, datos, red: false, abortado: false,
                 error: bien ? '' : String((datos && datos.error) || ('HTTP ' + status))}),
      e => (e && e.name === 'AbortError') ? sinRespuesta(e)
        : {ok: false, status, datos: null, red: false, abortado: false,
           error: 'HTTP ' + status + ' (respuesta ilegible del servidor)'});
  }, sinRespuesta);
}
