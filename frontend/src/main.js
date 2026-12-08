/* src/main.js: arranque de la página: catálogo, documentos, comparativa e
   historial. En el original esto lo repartían main.js, fuentes.js, lote.js y
   pestanas.js; aquí no hay Drive, verificación con IA ni entregables, así que
   queda en un solo sitio. La comparativa y el informe están en comparativa.js. */
import './app.css';
import './cloud.css';
import { $, esc, fechaCorta, pestanaVecina, setStatus } from './util.js';
import { api } from './api.js';
import { ORIGEN, initFuentes } from './fuentes.js';
import { initDocs } from './docs.js';
import { STATUS, alTerminar, initComparativa, pintarCmp, render } from './comparativa.js';

/* --------------------------------------------------------------- cabecera -- */
/* «Ayudas»: muestra u oculta las (i) y el bloque de ayuda, como el original
   (body[data-ayudas] está en app.css). */
function initAyudas() {
  const b = $('#ayudasTog');
  document.body.dataset.ayudas = 'on';
  b.addEventListener('click', () => {
    const apagadas = document.body.dataset.ayudas === 'off';
    document.body.dataset.ayudas = apagadas ? 'on' : 'off';
    b.setAttribute('aria-pressed', apagadas ? 'true' : 'false');
  });
}

/* ---------------------------------------------------------------- pestañas -- */
/* 1 · Comparativa y 2 · Historial, con el teclado del original (flechas, Inicio,
   Fin) y una sola parada de tabulador. */
const PESTANAS = [['tabCmp', 'panCmp'], ['tabHis', 'panHis']];

function abrirPestana(i, foco) {
  PESTANAS.forEach(([idT, idP], j) => {
    const t = $('#' + idT), p = $('#' + idP);
    t.setAttribute('aria-selected', j === i ? 'true' : 'false');
    t.tabIndex = j === i ? 0 : -1;
    p.hidden = j !== i;
    if (j === i && foco) t.focus();
  });
  if (PESTANAS[i][0] === 'tabHis') cargarHistorial();
}

function initPestanas() {
  PESTANAS.forEach(([idT], i) => $('#' + idT).addEventListener('click', () => abrirPestana(i)));
  $('.w-tabs').addEventListener('keydown', e => {
    const i = PESTANAS.findIndex(([idT]) => $('#' + idT).getAttribute('aria-selected') === 'true');
    const j = pestanaVecina(PESTANAS.length, i, e.key);
    if (j < 0) return;
    e.preventDefault();
    abrirPestana(j, true);
  });
}

/* --------------------------------------------------------------- historial -- */
/* Cada comparación se guardó en PostgreSQL (tablas comparaciones y filas). El
   resumen trae los conteos; el detalle, las filas. Se vuelven a la forma que
   devuelve /api/compare para pintarlas con el mismo render() del informe. */
const ORDEN = ['MATCH', 'TYPO', 'DIFF', 'NOT_FOUND', 'GAME_JA_MISSING', 'GAME_ONLY'];

function conteosTexto(c) {
  return ORDEN.filter(k => c && c[k]).map(k => (STATUS[k] ? STATUS[k].label : k) + ' ' + c[k]).join(' · ');
}

function comoResultado(c) {
  const d = {
    counts: c.conteos || {},
    results: (c.filas || []).map(f => ({
      section: f.seccion, en: f.en, doc_ja: f.doc_texto, game_ja: f.juego_texto,
      status: f.estado, game_key: f.clave,
    })),
    meta: { game: c.juego, name: c.nombre, lang: c.lang, mode: 'historial',
            pairs: c.pares, enlaces: {} },
    avisos: [],
  };
  if (c.sin_revisar) {
    d.sin_revisar = { que_es: 'Se guardó sin revisar: el documento tiene menos pares que el mínimo',
                      detalle: c.pares + ' pares' };
  }
  return d;
}

async function cargarHistorial() {
  const cuerpo = $('#hisFilas'), est = $('#hisEstado');
  est.className = 's-informe';
  est.textContent = 'Leyendo el historial…';
  cargarResumen();
  const r = await api('/api/comparaciones?limite=50');
  if (!r.ok) {
    cuerpo.innerHTML = '';
    est.className = 's-informe err';
    est.textContent = 'No pude leer el historial: ' + r.error;
    $('#tabHisN').textContent = '';
    return;
  }
  const lista = r.datos || [];
  $('#tabHisN').textContent = lista.length ? String(lista.length) : '';
  est.className = 's-informe';
  est.textContent = lista.length
    ? lista.length + (lista.length === 1 ? ' comparación guardada.' : ' comparaciones guardadas.')
    : '';
  cuerpo.innerHTML = lista.length ? lista.map(c => `
    <tr>
      <td class="his-n">${c.id}</td>
      <td class="his-f">${esc(fechaCorta(c.creada))}</td>
      <td>${esc(c.juego)}</td>
      <td>${esc(c.lang)}</td>
      <td class="his-doc" title="${esc(c.documento)}">${esc(c.documento)}</td>
      <td class="his-n">${c.pares}</td>
      <td class="his-res">${esc(conteosTexto(c.conteos))}</td>
      <td><button type="button" class="btn" data-abrir="${c.id}"
        title="Ver el informe completo de esta comparación">Abrir</button></td>
    </tr>`).join('')
    : '<tr><td colspan="8">Todavía no hay comparaciones guardadas.</td></tr>';
}

async function abrirDelHistorial(id) {
  const r = await api('/api/comparaciones/' + encodeURIComponent(id));
  if (!r.ok) {
    setStatus('No pude abrir la comparación ' + id + ': ' + r.error, 'err');
    return;
  }
  const c = r.datos;
  const mr = $('#multiRes'); if (mr) mr.hidden = true;
  abrirPestana(0);
  render(comoResultado(c), false);
  setStatus('Comparación #' + c.id + ' del ' + fechaCorta(c.creada) + ' (' + c.juego + ' · ' +
            c.lang + '), guardada en PostgreSQL.', 'ok');
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

function initHistorial() {
  $('#hisActualizar').addEventListener('click', cargarHistorial);
  $('#hisFilas').addEventListener('click', e => {
    const b = e.target.closest('[data-abrir]');
    if (b) abrirDelHistorial(b.dataset.abrir);
  });
  $('#hisJuegos').addEventListener('click', e => {
    const b = e.target.closest('[data-abrir]');
    if (b) abrirDelHistorial(b.dataset.abrir);
  });
}

/* -------------------------------------------------- historial: el resumen -- */
/* Arriba del Historial: cuántos documentos, juegos e idiomas hay procesados, los
   totales por estado (de la última comparación de cada documento) y el último
   resultado de cada juego → idioma. Los datos son los de PostgreSQL; la página
   solo los pinta. */
function datosResumen(res) {
  const r = res.resumen || {};
  const ORD = ['MATCH', 'TYPO', 'DIFF', 'NOT_FOUND', 'GAME_JA_MISSING', 'GAME_ONLY'];
  const e = r.estados || {};
  const estados = ORD.filter(k => e[k]).map(k => (STATUS[k] ? STATUS[k].label : k) + ' ' + e[k]).join(' · ');
  return '<span class="his-dato"><b>' + (r.documentos || 0) + '</b> documentos</span>' +
    '<span class="his-dato"><b>' + (r.juegos || 0) + '</b> juegos</span>' +
    '<span class="his-dato"><b>' + (r.idiomas || 0) + '</b> idiomas</span>' +
    (estados ? '<span class="his-dato">' + esc(estados) + '</span>' : '') +
    (r.ultima ? '<span class="his-dato">última pasada: ' + esc(fechaCorta(r.ultima)) + '</span>' : '');
}

async function cargarResumen() {
  const caja = $('#hisResumen'), tabla = $('#hisJuegos');
  if (!caja || !tabla) return;
  const r = await api('/api/historial/resumen');
  if (!r.ok) { caja.hidden = true; tabla.innerHTML = ''; return; }
  const juegos = r.datos.juegos || [];
  caja.innerHTML = datosResumen(r.datos);
  caja.hidden = false;
  tabla.innerHTML = juegos.length ? juegos.map(c => `
    <tr>
      <td title="${esc(c.nombre)}">${esc(c.juego)}</td>
      <td>${esc(c.lang)}</td>
      <td class="his-doc" title="${esc(c.documento)}">${esc(c.documento)}</td>
      <td class="his-n">${c.pares}</td>
      <td class="his-res">${esc(conteosTexto(c.conteos))}</td>
      <td class="his-f">${esc(fechaCorta(c.creada))}</td>
      <td><button type="button" class="btn" data-abrir="${c.id}"
        title="Ver el informe completo de este resultado">Abrir</button></td>
    </tr>`).join('')
    : '<tr><td colspan="7">Todavía no hay comparaciones guardadas.</td></tr>';
}

/* ------------------------------------------------------- pasada completa -- */
/* Un trabajo en el servidor: compara los documentos de Drive de los juegos
   pedidos (vacío = todos) y deja cada resultado en el historial. La página mira
   el progreso cada 1,5 s y ofrece Cancelar. */
let LOTE_ID = '', LOTE_TIMER = null;

function pintarLote(t) {
  const p = $('#loteProgreso'), b = $('#loteBtn'), c = $('#loteCancelar');
  if (!p || !b || !c) return;
  if (!t) { p.textContent = ''; b.disabled = false; c.hidden = true; return; }
  const enCurso = t.estado === 'preparando' || t.estado === 'en_curso';
  b.disabled = enCurso; c.hidden = !enCurso; c.disabled = !enCurso;
  const r = t.resumen || {};
  const cabeza = { preparando: 'Preparando: recorriendo la lista de Drive…',
                   en_curso: 'En curso', terminado: 'Terminada', cancelado: 'Cancelada',
                   error: 'Se cortó' }[t.estado] || t.estado;
  p.className = 's-hint' + (t.estado === 'error' ? ' err' : '');
  p.textContent = cabeza + ': ' + t.hechos + ' de ' + t.total + ' documentos · ' +
    (r.documentos || 0) + ' comparados, ' + (r.reutilizadas || 0) + ' reutilizados, ' +
    (r.sin_revisar || 0) + ' sin revisar, ' + (r.errores || 0) + ' con error, ' +
    (r.omitidos || 0) + ' omitidos · ' +
    (r.juegos || 0) + ' juego(s), ' + (r.idiomas || 0) + ' idioma(s)' +
    (t.actual ? ' · ahora: ' + t.actual : '') + (t.error ? ' · ' + t.error : '');
}

function seguirLote(id) {
  LOTE_ID = id;
  if (LOTE_TIMER) clearTimeout(LOTE_TIMER);
  const paso = async () => {
    const r = await api('/api/lote/' + encodeURIComponent(id));
    if (!r.ok) {
      pintarLote(null);
      $('#loteProgreso').textContent = 'No pude seguir la pasada: ' + r.error;
      return;
    }
    pintarLote(r.datos);
    if (r.datos.estado === 'preparando' || r.datos.estado === 'en_curso') {
      LOTE_TIMER = setTimeout(paso, 1500);
    } else {
      LOTE_TIMER = null;
      cargarHistorial();
    }
  };
  paso();
}

async function iniciarLote() {
  const juegos = ($('#loteJuegos').value || '').split(',').map(s => s.trim()).filter(Boolean);
  const p = $('#loteProgreso');
  p.className = 's-hint';
  p.textContent = 'Arrancando la pasada…';
  const r = await api('/api/lote', { cuerpo: { juegos, forzar: $('#loteForzar').checked } });
  if (!r.ok) { p.className = 's-hint err'; p.textContent = 'No pude arrancar la pasada: ' + r.error; return; }
  pintarLote(r.datos);
  seguirLote(r.datos.id);
}

async function cancelarLote() {
  if (!LOTE_ID) return;
  $('#loteCancelar').disabled = true;
  const r = await api('/api/lote/' + encodeURIComponent(LOTE_ID) + '/cancelar', { cuerpo: {} });
  if (!r.ok) { $('#loteProgreso').textContent = 'No pude cancelar: ' + r.error; return; }
  $('#loteProgreso').textContent = 'Cancelando: el documento en curso termina y no empieza otro…';
}

async function initLote() {
  const b = $('#loteBtn'), c = $('#loteCancelar');
  if (!b || !c) return;
  b.addEventListener('click', iniciarLote);
  c.addEventListener('click', cancelarLote);
  // Si ya hay una pasada de esta ejecución, se retoma al abrir la página.
  const r = await api('/api/lote');
  const t = r.ok && r.datos.trabajos && r.datos.trabajos[r.datos.trabajos.length - 1];
  if (t) { pintarLote(t); if (t.estado === 'preparando' || t.estado === 'en_curso') seguirLote(t.id); }
}

/* ------------------------------------------------------------------ estado -- */
async function comprobarApi() {
  const r = await api('/api/health');
  if (!r.ok) {
    setStatus('La API no está lista: ' + r.error, 'err');
    return false;
  }
  if (r.datos.db !== 'ok') {
    setStatus('La API responde, pero PostgreSQL no: el catálogo y el historial no van a funcionar.', 'err');
    return false;
  }
  return true;
}

/* ----------------------------------------------------------------- arranque */
initAyudas();
initPestanas();
initHistorial();
initLote();
initDocs();
initComparativa();
alTerminar(cargarHistorial);        // cada corrida deja sus filas en el Historial

comprobarApi().then(ok => {
  if (ok) initFuentes();
  else setStatus('La API no está lista: revisa el contenedor api.', 'err');
  pintarCmp();
  cargarHistorial();
});
