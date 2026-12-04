/* static/js/util.js — utilidades sin estado de página: $, esc, localStorage seguro, fechas, sondeos.
   Salió del <script> de index.html (F-16). */

export const $ = s => document.querySelector(s);
/* Escapa para HTML Y para atributos entrecomillados. Antes usaba el innerHTML de
   un div, que en los navegadores NO escapa las comillas: el texto del .docx y del
   info.json va dentro de data-en/data-ja/title="...", y una comilla recta (hay
   textos vietnamitas reales con "BIỂU TƯỢNG MEGA") cortaba el atributo. El ticket
   de "Copiar para Jira" salía con media frase y un .docx manipulado podía colar un
   onmouseover. Por eso el escape es explícito y cubre las cinco. */
export function esc(s){ return String(s==null?'':s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }

/* HTML con lo variable escapado (F-12): html`<b>${nombre}</b> · ${n}` escapa
   nombre y n (los números del servidor también: llegan del JSON y pueden ser
   cualquier cosa). Lo que ya es html`` entra tal cual; una lista se une. */
export function html(partes, ...vals){
  const uno = v => v && v.esHtml ? v.html : esc(v);
  let s = partes[0];
  vals.forEach((v, i) => { s += (Array.isArray(v) ? v.map(uno).join('') : uno(v)) + partes[i+1]; });
  return {esHtml: true, html: s, toString(){ return s; }};
}

/* Estados de la linea de estado: '' normal, 'ok', 'err' y 'busy' (trabajo en
   curso, con el punto girando). F-10: sin aria-busy aquí: #status es
   role=status y un lector de pantalla retiene los anuncios de una región
   ocupada («Comparando…» no se leía). Lo ocupado es lo que se repinta
   (marcarOcupado). */
export function setStatus(msg, cls){
  const st=$('#status'); st.textContent=msg; st.className='s-status'+(cls?' '+cls:'');
}
export function marcarOcupado(sel, si){
  const e=$(sel); if(e && e.setAttribute) e.setAttribute('aria-busy', si ? 'true' : 'false');
}

/* ------------------------------------------------ foco al repintar (F-08)
   Repintar con innerHTML borra el nodo que tenía el foco y el teclado cae al
   body. conFoco(contenedor, fn) apunta qué control lo tenía (selectorDe: id,
   data-*, name y el value de un radio), repinta y lo devuelve al control
   equivalente nuevo. Pura salvo el DOM: la prueba tests/test_frontend.cjs. */
export function selectorDe(el){
  if(!el || !el.tagName) return '';
  if(el.id) return /^[A-Za-z][\w-]*$/.test(el.id) ? '#'+el.id : '[id="'+String(el.id).replace(/["\\]/g, '\\$&')+'"]';
  const val = v => '"'+String(v).replace(/["\\]/g, '\\$&')+'"';
  let s = '';
  Object.keys(el.dataset || {}).forEach(k => { s += '[data-'+k.replace(/[A-Z]/g, m => '-'+m.toLowerCase())+'='+val(el.dataset[k])+']'; });
  if(el.name) s += '[name='+val(el.name)+']';
  if(el.type==='radio' && el.value) s += '[value='+val(el.value)+']';
  return s ? el.tagName.toLowerCase()+s : '';
}
export function conFoco(c, fn){
  const f = document.activeElement;
  const sel = f && c && c.contains && c.contains(f) ? selectorDe(f) : '';
  fn();
  if(!sel) return;
  const n = c.querySelector(sel);
  if(n && n.focus) n.focus();
}

/* Pestañas con teclado (F-09): flechas en círculo, Inicio y Fin. Devuelve el
   índice nuevo entre n pestañas, o -1 si la tecla no mueve. */
export function pestanaVecina(n, i, tecla){
  if(!n) return -1;
  if(tecla==='ArrowRight') return (i + 1) % n;
  if(tecla==='ArrowLeft') return (i + n - 1) % n;
  if(tecla==='Home') return 0;
  if(tecla==='End') return n - 1;
  return -1;
}

/* Solo https: los enlaces vienen del servidor y van a un href. Un `javascript:`
   que se colara por un nombre de archivo raro no puede llegar al atributo. */
export function hrefSeguro(u){ return /^https:\/\//i.test(u||'') ? u : ''; }

/* Elegir el juego arranca Drive y le busca su zip. Antes había que ir al revés
   —elegir el zip para que autocompletara el juego—, que es el orden en el que uno
   NO piensa: se sabe qué juego se está revisando, no cómo se llama su zip. */
export function nucleo(s){ return (s||'').toLowerCase().replace(/[^a-z0-9]/g,''); }

/* ------------------------------------------------------------- sondeos
   Todo lo que se le pregunta al servidor cada N segundos pasa por
   programar(nombre, fn, ms) (F-04): una sola cadena por nombre (llamarla otra
   vez reemplaza la anterior), fn(vigente) recibe un token de generación para
   descartar la respuesta de una vuelta vieja, y con la pestaña oculta no se
   pide nada: la vuelta queda en espera y sigue al volver. La prueba
   tests/test_frontend.cjs. */
export const SONDEOS = {};                      // nombre -> {gen, timer, espera}
export function pestanaOculta(){ return document.visibilityState === 'hidden'; }
export function programar(nombre, fn, ms){
  const s = SONDEOS[nombre] || (SONDEOS[nombre] = {gen: 0, timer: null, espera: null});
  clearTimeout(s.timer); s.espera = null;
  const gen = ++s.gen;
  const vigente = () => s.gen === gen;
  const correr = () => {
    s.timer = null;
    if(!vigente()) return;
    if(pestanaOculta()){ s.espera = correr; return; }
    fn(vigente);
  };
  s.timer = setTimeout(correr, ms || 0);
  return vigente;
}
export function detenerSondeo(nombre){
  const s = SONDEOS[nombre]; if(!s) return;
  s.gen++; clearTimeout(s.timer); s.timer = null; s.espera = null;
}
export function reanudarSondeos(){
  Object.keys(SONDEOS).forEach(k => {
    const s = SONDEOS[k], f = s.espera;
    if(f){ s.espera = null; s.timer = setTimeout(f, 0); }
  });
}
export function initUtil(){
  if(document.addEventListener)
    document.addEventListener('visibilitychange', () => { if(!pestanaOculta()) reanudarSondeos(); });
}
export function fechaCorta(s){ return String(s||'').replace('T',' ').slice(0,16); }

export function nombreCorto(n){ const i=String(n||'').lastIndexOf('/'); return i>=0 ? String(n).slice(i+1).trim() : String(n||''); }
export function fechaAhora(){
  const d=new Date(); return new Date(d.getTime()-d.getTimezoneOffset()*60000).toISOString().slice(0,16);
}  // '1' cuando ya se ofrecio

/* Un archivo elegido → su contenido en base64, sin la cabecera «data:» (F-14).
   Nunca se cuelga ni lanza: una lectura que falla (archivo movido o borrado tras
   elegirlo, unidad de red caída) no dispara onload, y antes el botón quedaba
   deshabilitado hasta recargar. Resuelve {ok, data} o {ok:false, error}. */
export function leerBase64(file){
  return new Promise(res=>{
    if(typeof FileReader==='undefined') return res({ok:false, error:'el navegador no lee archivos'});
    const r=new FileReader();
    r.onload=()=>res({ok:true, data:String(r.result).split(',')[1] || ''});
    r.onerror=r.onabort=()=>res({ok:false, error:(r.error && r.error.name) || 'lectura cancelada'});
    r.readAsDataURL(file);
  });
}

export function lsGet(k){ try { return localStorage.getItem(k); } catch(e){ return null; } }
export function lsSet(k,v){ try { localStorage.setItem(k,v); } catch(e){} }
