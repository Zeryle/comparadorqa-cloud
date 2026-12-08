/* src/fuentes.js — catálogo de juegos e idiomas (de static/js/fuentes.js del original).
   El catálogo es el del demo cuando la API tiene QA_DEMO_URL y QA_CDN_URL; si no,
   los juegos guardados en PostgreSQL. Los textos del juego salen siempre del
   info.json publicado (CDN) o de su copia en PostgreSQL. Sin Drive: los documentos
   los elige el usuario (docs.js). */
import { $, html, marcarOcupado, setStatus } from './util.js';
import { api } from './api.js';
import { marcarSoloIdioma, ponerDocsDrive, renombrarDocs } from './docs.js';
import { store } from './store.js';

export let GAMES = [];          // [{game_id, game_name, game_tech, catalog_version}]
export let ORIGEN = '';         // 'cdn' | 'postgres'
export let LANGMAP = null;      // palabras clave nombre -> idioma, servidas por el backend
export let DRIVE = null;        // {authed, docx, error, ts} de /api/drive
let pedidoDrive = null;         // recarga en vuelo (un doble clic no pide dos veces)

/* « (lista de hace 3 min)»: la lista de Drive viene de la caché del servidor. */
export function hace(ts){
  if(!ts) return '';
  const min = Math.floor((Date.now()/1000 - ts)/60);
  if(min < 1) return ' (lista de hace menos de 1 min)';
  if(min < 60) return ` (lista de hace ${min} min)`;
  return ` (lista de hace ${Math.floor(min/60)} h)`;
}

/* ---------------------------------------------------------------- catálogo */
export function initFuentes(){
  api('/api/games').then(r => {
    if (!r.ok) { setStatus(r.red ? 'No pude cargar el catálogo: ' + r.error : r.error, 'err'); return; }
    const d = r.datos, dl = $('#games'); dl.innerHTML = '';
    GAMES = d.games; ORIGEN = d.origen;
    d.games.forEach(g => {
      const o = document.createElement('option');
      o.value = g.game_name; o.dataset.id = g.game_id;
      o.label = `${g.game_name} (${g.game_id})`;
      dl.appendChild(o);
    });
    if (d.aviso) setStatus(d.aviso, 'err');
    else setStatus(d.origen === 'cdn' ? `${d.total} juegos disponibles en el demo.`
                                      : `${d.total} juegos guardados en PostgreSQL (CDN sin configurar).`, 'ok');
    $('#src').options[0].textContent = d.origen === 'cdn'
      ? 'Catálogo CDN (info.json) + PostgreSQL de caché' : 'Juegos importados en PostgreSQL';
    pintarJuego();
    loadDrive();                     // los documentos del juego, cuando lleguen
  });
  $('#setupToggle').addEventListener('click', () => setSetup($('#setupBody').hidden));
  cargarIdiomas();
  // Un solo manejador de #lang (F-14).
  $('#lang').addEventListener('change', () => {
    // Elegir el idioma a mano manda: deja marcado solo ese.
    store.set('idiomaManual', $('#lang').value === 'auto' ? '' : $('#lang').value);
    marcarSoloIdioma($('#lang').value);
  });
  $('#game').addEventListener('input', pintarJuego);
  const rb = $('#driveRefresh');
  if (rb) rb.addEventListener('click', () => loadDrive(true));
}


/* El juego elegido: qué versión y de dónde salen sus textos. */
export function juegoElegido(){
  const q = ($('#game').value || '').trim().toLowerCase();
  if (!q) return null;
  return GAMES.find(g => g.game_id.toLowerCase() === q) || GAMES.find(g => g.game_name.toLowerCase() === q)
      || GAMES.find(g => g.game_name.toLowerCase().indexOf(q) >= 0) || null;
}
export function pintarJuego(){
  const g = juegoElegido(), h = $('#srchint');
  if (!g) { h.textContent = ORIGEN === 'cdn'
    ? 'Escribe el juego: se toma el info.json de su versión publicada en el CDN y se guarda en PostgreSQL.'
    : 'Escribe el juego: se compara con los textos importados en PostgreSQL.'; pintarDrive(); return; }
  const ruta = ORIGEN === 'cdn' ? ' · ruta del CDN: ' + ((g.game_tech || '').toLowerCase() === 'pixi' ? 'assets/' : 'res/') : '';
  h.textContent = `${g.game_name} (${g.game_id})` + (g.catalog_version ? ` · versión ${g.catalog_version}` : '') + ruta +
    (g.idiomas && g.idiomas.length ? ' · idiomas guardados: ' + g.idiomas.join(', ') : '');
  pintarDrive();
}

/* ---------------------------------------------------------------- Drive -- */
/* Los documentos del juego elegido, como en el original: salen de la lista de
   Drive (ya cacheada por el servidor) y se vuelven chips con su idioma marcado.
   Sin Drive configurado no se llama: la subida manual sigue como alternativa. */
export function nucleo(t){
  return String(t || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-z0-9]+/g, ' ').trim();
}
/* Documentos de Drive que son de un juego, comparando por NÚCLEO del segmento
   anterior a la última «/»: los nombres reales traen mayúsculas y espacios dobles
   («Lion Big 5 Fireballs /  GREEK.docx») y el prefijo exacto no los tolera. */
export function docxDelJuego(items, gameName){
  const n = nucleo(gameName);
  if (!n) return [];
  return (items || []).filter(x => {
    const i = (x.name || '').lastIndexOf('/');
    return i > 0 && nucleo(x.name.slice(0, i)) === n;
  });
}
export function langDeDocumento(name){
  const i = String(name || '').lastIndexOf('/');
  return langDeNombre(i >= 0 ? name.slice(i + 1) : name);
}
export function loadDrive(force){
  if (force && pedidoDrive) return pedidoDrive;
  const rb = $('#driveRefresh');
  if (rb && force) rb.disabled = true;
  const pedido = api('/api/drive' + (force ? '?refresh=1' : ''))
    .then(r => (DRIVE = r.ok ? r.datos : {authed: false, error: r.error}))
    .then(d => { pintarDrive(); return d; })
    .finally(() => { pedidoDrive = null; if (rb) rb.disabled = false; });
  if (force) pedidoDrive = pedido;
  return pedido;
}
export function pintarDrive(){
  const info = $('#driveInfo'), rb = $('#driveRefresh');
  const d = DRIVE, g = juegoElegido();
  if (rb) rb.hidden = !(d && d.authed);
  if (!d || !d.authed) { ponerDocsDrive([]); if (info) info.textContent = ''; return; }
  if (!g) { ponerDocsDrive([]); if (info) info.textContent = 'Drive: ' + (d.docx || []).length + ' documentos cargados' + hace(d.ts) + '.'; return; }
  const mios = docxDelJuego(d.docx || [], g.game_name);
  ponerDocsDrive(mios.map(x => ({drive_id: x.id, name: x.name})));
  if (!info) return;
  info.textContent = d.error
    ? '⚠ Drive no respondió (' + d.error + '): se muestran los ' + (d.docx || []).length + ' documentos de la última lista que sí cargó' + hace(d.ts) + '.'
    : mios.length
      ? `${g.game_name}: ${mios.length} documento(s) en Drive` + hace(d.ts) + '. Elige los que quieras comparar; los .docx subidos a mano siguen valiendo.'
      : `${g.game_name}: no hay documentos de este juego en Drive. Sube los .docx a mano.`;
}

/* El formulario se pliega cuando ya hizo su trabajo. */
export function collapseSetup(m){
  const sum = $('#setupSum'), tog = $('#setupToggle');
  sum.textContent = `${m.name || m.game || '—'} · ${m.lang || ''} · ${$('#src').selectedOptions[0].textContent.split(' (')[0]}`;
  sum.hidden = false; tog.hidden = false;
  setSetup(false);
}
export function setSetup(open){
  $('#setupBody').hidden = !open;
  $('#setupToggle').setAttribute('aria-expanded', open ? 'true' : 'false');
  $('#setupToggle').textContent = open ? 'Ocultar' : 'Cambiar';
}

/* Los idiomas (nombres y palabras clave) viven en el registro de
   `motor/idiomas.py` y se piden al servidor (F-17). Mientras llegan, #lang
   solo ofrece «Auto». */
export function opcionesIdioma(idiomas){
  return (idiomas || []).filter(p => p[0] !== 'eng')        // el inglés es el original
    .slice().sort((a, b) => String(a[1]).localeCompare(String(b[1]), 'es'))
    .map(p => html`<option value="${p[0]}">${p[1]} (${p[0]})</option>`);
}
export function cargarIdiomas(){
  marcarOcupado('#lang', true);
  return api('/api/langmap').then(r => {
    marcarOcupado('#lang', false);
    if (!r.ok) {
      setStatus('No pude cargar la lista de idiomas (' + r.error + '): queda «Auto (detectar)». Recarga la página para elegirlo a mano.', 'err');
      return false;
    }
    LANGMAP = r.datos;
    $('#lang').insertAdjacentHTML('beforeend', String(html`${opcionesIdioma(r.datos.idiomas)}`));
    renombrarDocs();               // los documentos elegidos antes de que llegara la lista
    return true;
  });
}

export function langDeNombre(nombre){
  if (!LANGMAP || !nombre) return '';
  const limpio = nombre.toUpperCase().replace(/[^A-ZÁÉÍÓÚÑÜ]+/g, ' ').trim();
  if (!limpio) return '';
  for (const par of LANGMAP.keywords) {
    // Palabra completa, no substring: "TRADITIONAL" contiene "ITA", así que un
    // documento de chino tradicional se marcaría como italiano.
    if ((' ' + limpio + ' ').indexOf(' ' + par[0] + ' ') >= 0) return par[1];
  }
  const tokens = new Set(limpio.split(/\s+/));
  for (const code of LANGMAP.langs) if (tokens.has(code.toUpperCase())) return code;
  return '';
}
