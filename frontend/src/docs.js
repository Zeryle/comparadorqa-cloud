/* src/docs.js — «Idiomas a revisar»: los .docx que elige o arrastra el usuario, uno
   por idioma (en el original eran los documentos del juego en Drive, lote.js). El
   idioma de cada uno sale del NOMBRE del archivo con las palabras clave de
   /api/langmap (langDeNombre). Marcados por defecto; pulsar un chip lo quita. */
import { $, conFoco, esc } from './util.js';
import { langDeNombre } from './fuentes.js';
import { pintarCmp } from './comparativa.js';

export let DOCS = [];            // {id, name, lang, idioma, file} o {…, drive_id, origen:'drive'}
export const SEL = new Set();    // ids marcados
let SIG = 0;

export function nombreIdioma(code){
  const sel = $('#lang'), o = [...((sel && sel.options) || [])].find(x => x.value === code);
  return o ? String(o.textContent).replace(/\s*\(.*\)$/, '') : (code || 'Idioma sin deducir');
}

/* Pura salvo nombreIdioma: la lista de chips (.v-multi) con «Todos». */
export function listaDocsHTML(docs, sel){
  if (!docs.length) return '<p class="s-hint">Todavía no elegiste documentos.</p>';
  const n = docs.filter(d => sel.has(d.id)).length;
  return '<label class="v-todas" title="Pulsa para marcar o quitar todos los idiomas a la vez">' +
      '<input type="checkbox" data-todos="1"' + (n === docs.length ? ' checked' : '') +
      (n && n < docs.length ? ' data-mixto="1"' : '') + '> Todos (' + n + ' de ' + docs.length + ')</label>' +
    docs.map(d => {
      const tip = d.name + ' — pulsa para ' + (sel.has(d.id) ? 'quitarlo de' : 'incluirlo en') + ' la revisión';
      return '<label title="' + esc(tip) + '"><input type="checkbox" data-doc="' + esc(d.id) + '"' +
        (sel.has(d.id) ? ' checked' : '') + '> ' + esc(d.idioma) + '</label>';
    }).join('');
}

export function pintarDocs(){
  const c = $('#docsSel'); if (!c) return;
  conFoco(c, () => { c.innerHTML = listaDocsHTML(DOCS, SEL); });
  const t = c.querySelector('[data-todos]'); if (t) t.indeterminate = !!t.dataset.mixto;
  const info = $('#docsInfo');
  if (info) info.textContent = DOCS.length ? DOCS.length + ' documento(s): ' + DOCS.map(d => d.name).join(' · ') : '';
  pintarCmp();
}

/* Archivos nuevos: un .docx por idioma. El mismo idioma otra vez reemplaza al anterior. */
export function agregarArchivos(files){
  const malos = [];
  [...files].forEach(f => {
    if (!/\.docx$/i.test(f.name)) { malos.push(f.name); return; }
    const lang = langDeNombre(f.name);
    const previo = lang ? DOCS.find(d => d.lang === lang) : DOCS.find(d => d.name === f.name);
    const d = {id: 'd' + (++SIG), name: f.name, lang, idioma: lang ? nombreIdioma(lang) : 'Idioma sin deducir', file: f};
    if (previo) { DOCS = DOCS.map(x => x === previo ? d : x); SEL.delete(previo.id); } else DOCS.push(d);
    SEL.add(d.id);
  });
  pintarDocs();
  return malos;
}

/* Los documentos de Drive del juego elegido sustituyen a los de Drive del juego
   anterior; los .docx subidos a mano se quedan (son la alternativa). Llegan con
   su idioma deducido del nombre y marcados para comparar. */
export function ponerDocsDrive(items){
  const viejos = DOCS.filter(d => d.origen === 'drive');
  const iguales = viejos.length === (items || []).length &&
    viejos.every((d, i) => d.drive_id === items[i].drive_id && d.name === items[i].name);
  if (iguales) return;              // la misma lista: no se repintan los chips
  viejos.forEach(d => SEL.delete(d.id));
  const nuevos = (items || []).map(x => {
    const archivo = String(x.name || '').slice(x.name.lastIndexOf('/') + 1).trim();
    const lang = langDeNombre(archivo);
    return {id: 'v' + (++SIG), name: x.name, lang, drive_id: x.drive_id, origen: 'drive',
            idioma: lang ? nombreIdioma(lang) : 'Idioma sin deducir'};
  });
  DOCS = DOCS.filter(d => d.origen !== 'drive').concat(nuevos);
  nuevos.forEach(d => SEL.add(d.id));
  pintarDocs();
}
/* Llegó la lista de idiomas: los nombres «Idioma sin deducir» se vuelven a deducir. */
export function renombrarDocs(){
  const fileDe = n => { const i = String(n || '').lastIndexOf('/'); return i >= 0 ? n.slice(i + 1) : n; };
  DOCS.forEach(d => { d.lang = d.lang || langDeNombre(fileDe(d.name)); d.idioma = d.lang ? nombreIdioma(d.lang) : 'Idioma sin deducir'; });
  pintarDocs();
}
/* Elegir un idioma a mano deja marcado solo ese (lo llama el manejador de #lang). */
export function marcarSoloIdioma(lang){
  if (lang === 'auto') return;
  const m = DOCS.filter(d => d.lang === lang);
  if (!m.length) return;
  SEL.clear(); m.forEach(d => SEL.add(d.id));
  pintarDocs();
}
export function docsElegidos(){ return DOCS.filter(d => SEL.has(d.id)); }

export function initDocs(){
  const c = $('#docsSel');
  c.addEventListener('change', ev => {
    const t = ev.target; if (!t || !t.dataset) return;
    if (t.dataset.todos) DOCS.forEach(d => { if (t.checked) SEL.add(d.id); else SEL.delete(d.id); });
    else if (t.dataset.doc) { if (t.checked) SEL.add(t.dataset.doc); else SEL.delete(t.dataset.doc); }
    pintarDocs();
  });
  const input = $('#docx'), zona = $('#docsDrop');
  const avisar = malos => { if (malos.length) $('#status').textContent = 'Solo se aceptan .docx: ' + malos.join(', '); };
  input.addEventListener('change', () => { avisar(agregarArchivos(input.files)); input.value = ''; });
  ['dragenter', 'dragover'].forEach(e => zona.addEventListener(e, ev => { ev.preventDefault(); zona.classList.add('sobre'); }));
  ['dragleave', 'drop'].forEach(e => zona.addEventListener(e, () => zona.classList.remove('sobre')));
  zona.addEventListener('drop', ev => { ev.preventDefault(); avisar(agregarArchivos(ev.dataTransfer.files)); });
  $('#docsVaciar').addEventListener('click', () => { DOCS = []; SEL.clear(); pintarDocs(); });
  pintarDocs();
}
