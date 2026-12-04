/* static/js/comparativa.js — resultado de comparar: pestañas, filas, zona, filtros; comparar varios.
   Salió del <script> de index.html (F-16). */
import { $, esc, fechaAhora, fechaCorta, hrefSeguro, marcarOcupado, nombreCorto, pestanaVecina, setStatus } from './util.js';
import { IDB, store } from './store.js';
import { charNote, diffGrupos, diffSpan, unLado } from './diff.js';
import { collapseSetup } from './fuentes.js';
import { SIS, sisAbrir, sisFalta } from './sistema.js';
import { VS, docsElegidos, verifDeDoc, vidAprobado } from './lote.js';
import { VERIFICADOS } from './verificacion.js';
import { entCargar } from './entregables.js';
import { notificar } from './notifs.js';
import { abrirPestana, modoVerificado } from './pestanas.js';
import { api } from './api.js';

/* -------------------------------------------------------------- semántica --
   Solo dos estados llevan color saturado: los que obligan a actuar. TIPOGRAFÍA
   queda en grafito a propósito — aparece en 6 de 12 idiomas por el guion de la
   autocorrección de Word, y pintarlo de rojo sería gritar (ADR 0004).          */
export const STATUS = {
  MATCH:            { label:'Coincide',           tone:'quiet' },
  DIFF:             { label:'Diferencia',         tone:'flag'  },
  NOT_FOUND:        { label:'No está en el juego',tone:'flag'  },
  GAME_JA_MISSING:  { label:'Falta traducción',   tone:'flag'  },
  TYPO:             { label:'Tipografía',         tone:'quiet' },
  GAME_ONLY:        { label:'Sin cobertura',      tone:'info'  }
};
export const ROW_TONE = { flag:'is-flag', info:'is-info', quiet:'is-quiet' };

/* El NOT_FOUND del nombre del juego es estructural: el nombre no vive en el paquete
   de idiomas (ADR 0005), así que sale en los 12 idiomas, siempre. Contarlo
   como hallazgo enseña a ignorar el encabezado, que es la peor falla posible en un
   instrumento de QA. Se muestra, se explica, y no cuenta. */
export function esperado(r){ return r.status==='NOT_FOUND' && r.section==='NOMBRE_DEL_JUEGO'; }
export function toneOf(r){
  if(esperado(r)) return 'info';
  const st=STATUS[r.status];
  return st ? st.tone : 'quiet';
}
export function pideRevision(r){ return toneOf(r)==='flag'; }

/* ------------------------------------------------------------------ render */
export let activeTab = 0;
export let LAST = null;

/* Sección con que se abre un resultado: la guardada si sigue existiendo (la
   comparación recuperada al recargar, F-06); si no, la primera que tenga algo
   que revisar: aterrizar siempre en la primera pestaña dejaba a la vista la
   sección menos útil del informe. Pura: la prueba tests/test_frontend.cjs. */
export function seccionInicial(order, groups, guardada){
  const g = guardada ? order.indexOf(guardada) : -1;
  if(g>=0) return g;
  const p = order.findIndex(s => groups[s].some(pideRevision));
  return p>=0 ? p : 0;
}

/* restaurar: la comparación recuperada al recargar vuelve con la sección, el
   filtro y la búsqueda que tenía (F-06); un resultado nuevo empieza limpio. La
   vista (por lados o entrelazadas) se elige una vez y queda. */
export function render(data, restaurar){
  LAST = data;
  ZONA_FILAS = [];
  const sec = $('#results'); sec.innerHTML='';
  const m = data.meta || {};
  const rows = data.results || [];

  const revisar = rows.filter(pideRevision).length;
  const tipo    = rows.filter(r => r.status==='TYPO').length;
  const modo = m.mode==='cdn_drive' ? 'CDN + documento de Drive' : 'CDN';

  let html = `<div class="v-line">
      <span class="v-count ${revisar?'hit':'clean'}">${revisar}</span>
      <span class="v-what">${revisar===1?'línea pide<br>revisión':'líneas piden<br>revisión'}</span>
      <span class="v-ctx">
        <b>${esc(m.name||m.game||'—')}</b> · idioma <b>${esc(m.lang||'—')}</b> · ${esc(modo)}${m.version?` · versión <b>${esc(m.version)}</b>`:''}<br>
        ${esc(m.pairs)} pares del documento contra ${esc(m.entries)} textos del juego${tipo?` · ${tipo} de tipografía, a criterio del equipo`:''}
      </span>
    </div>`;

  // Aviso de estructura no reconocida: el motor lo manda cuando el documento
  // tiene textos y el paquete no dio ninguno. Sin esto el informe salía entero
  // en NOT_FOUND y parecía que al juego le faltaba la traducción.
  html += enlacesHtml(m.enlaces || {});
  html += avisosHtml(data);

  html += `<div class="r-bar">
      <div class="r-tabs" id="tabs" role="tablist" aria-label="Secciones del documento"></div>
      <div class="r-tools">
        <div class="r-vista" id="vista" role="group" aria-label="Cómo mostrar las diferencias">
          <button type="button" data-v="lados"
            title="Cada línea con su propio texto completo y lo distinto subrayado">Por lados</button>
          <button type="button" data-v="inline"
            title="Los dos textos en una línea: lo quitado tachado y lo puesto subrayado">Entrelazadas</button>
        </div>
        <label class="s-check" title="Pulsa para ver solo lo que pide revisión"><input type="checkbox" id="onlyErrors"> Solo lo que pide revisión</label>
        <input type="text" id="q" placeholder="Buscar…" aria-label="Buscar en el informe">
        <span class="r-stat" id="stat"></span>
      </div>
    </div><div id="content" data-vista="${store.get('vista')}"></div>`;
  sec.innerHTML = html;

  const groups={};
  rows.forEach(r=>{ (groups[r.section]=groups[r.section]||[]).push(r); });
  // Orden documentado en docs/ARQUITECTURA.md §4.2: lo "meta" en su orden natural, después
  // el resto alfabético, y GAME_ONLY al final (es inventario, no error).
  const META=['NOMBRE_DEL_JUEGO','GAME RULES','FREE GAMES FEATURE','TÍTULO LÍNEAS'];
  const rank=s=> s==='GAME_ONLY' ? 900 : (META.indexOf(s)>=0 ? META.indexOf(s) : 500);
  const order=Object.keys(groups).sort((a,b)=> rank(a)-rank(b) || a.localeCompare(b));

  const tabsEl=$('#tabs'), content=$('#content');
  let tabHtml='';
  order.forEach((secName, idx)=>{
    const list=groups[secName];
    const nErr=list.filter(pideRevision).length;
    tabHtml += `<button type="button" class="r-tab" role="tab" id="tab-${idx}"
      aria-controls="pane-${idx}" aria-selected="false" tabindex="-1"
      title="${esc(secName)} — ${list.length} ${list.length===1?'línea':'líneas'}${nErr?`, ${nErr} pide${nErr===1?'':'n'} revisión`:', todo coincide'}"
      >${esc(secName)}<span class="r-tab-n">${list.length}</span>${nErr?`<span class="r-tab-err">${nErr}</span>`:''}</button>`;

    let pane = `<div class="r-pane" role="tabpanel" id="pane-${idx}" aria-labelledby="tab-${idx}" hidden>`;
    list.forEach((r,i)=> { pane += rowHtml(r, i+1, secName, m); });
    pane += `<div class="r-empty" hidden>Ninguna línea coincide con el filtro.</div></div>`;
    content.insertAdjacentHTML('beforeend', pane);
  });
  tabsEl.innerHTML = tabHtml;

  const tabs=[...tabsEl.querySelectorAll('.r-tab')];
  const panes=[...content.querySelectorAll('.r-pane')];
  if(!restaurar){ store.set('cmpSolo', false); store.set('cmpBuscar', ''); }
  $('#onlyErrors').checked = store.get('cmpSolo');
  $('#q').value = store.get('cmpBuscar');
  const inicial = seccionInicial(order, groups, restaurar ? store.get('cmpSeccion') : '');
  activeTab=inicial;
  store.set('cmpSeccion', order[inicial] || '');
  function showTab(i, focus){
    activeTab=i;
    store.set('cmpSeccion', order[i]);
    tabs.forEach((b,j)=>{ b.setAttribute('aria-selected', j===i?'true':'false');
                          b.tabIndex = j===i?0:-1; });   // un solo tab-stop
    panes.forEach((p,j)=>{ p.hidden = j!==i; });
    if(focus) tabs[i].focus();
    applyFilter();
  }
  // Todo lo de aquí abajo es nuevo en cada render (innerHTML): un manejador cada uno.
  tabs.forEach((b,j)=>{ b.addEventListener('click', ()=>showTab(j)); });
  tabsEl.addEventListener('keydown', e=>{
    const n=tabs.length; let i=null;
    if(e.key==='ArrowRight'||e.key==='ArrowDown') i=(activeTab+1)%n;
    else if(e.key==='ArrowLeft'||e.key==='ArrowUp') i=(activeTab-1+n)%n;
    else if(e.key==='Home') i=0;
    else if(e.key==='End') i=n-1;
    if(i!==null){ e.preventDefault(); showTab(i,true); }
  });
  if(tabs.length) showTab(inicial);

  $('#onlyErrors').addEventListener('change', ()=>{ store.set('cmpSolo', $('#onlyErrors').checked); applyFilter(); });
  $('#q').addEventListener('input', ()=>{ store.set('cmpBuscar', $('#q').value); applyFilter(); });
  content.addEventListener('click', onCopy);
  content.addEventListener('click', onZona);

  // El modo se recuerda entre comparaciones y al recargar: se elige una vez y queda.
  const vista=$('#vista');
  const pintarVista=()=>{
    content.dataset.vista=store.get('vista');
    [...vista.querySelectorAll('button')].forEach(b=>
      b.setAttribute('aria-pressed', b.dataset.v===store.get('vista') ? 'true' : 'false'));
  };
  vista.addEventListener('click', e=>{
    const b=e.target.closest('button');
    if(!b) return;
    store.set('vista', b.dataset.v==='inline' ? 'inline' : 'lados');
    pintarVista();
  });
  pintarVista();
  collapseSetup(m);
}

/* Comparación laxa, solo para decidir si vale la pena repetir el inglés al lado
   del texto propio: en GAME_ONLY de fra, "LION" es igual en los dos. */
export function norm_simple(s){
  return (s||'').replace(/[\u2022\s]+/g,' ').trim().toLowerCase();
}

export function rowHtml(r, n, secName, m){
  const base = STATUS[r.status] || {label:r.status, tone:'quiet'};
  const tone = toneOf(r);
  const st = {label:base.label, tone:tone};
  const doc = r.doc_ja||'', game = r.game_ja||'';
  const flag = tone==='flag';
  const cls = `r-row ${ROW_TONE[tone]}`;
  const key = r.game_key ? `<span class="r-key" title="Recurso del juego">${esc(r.game_key)}</span>` : '';

  // En un hallazgo el lema SÍ es el inglés de referencia: los dos testigos del
  // idioma van justo debajo, uno sobre otro. Aquí no hay ambigüedad.
  let cuerpo = `<p class="r-lemma">${esc(r.en)}</p>`;
  const vacio = r.status==='NOT_FOUND' || r.status==='GAME_JA_MISSING';

  if(r.status!=='MATCH' && r.status!=='GAME_ONLY'){
    // Aparato: los dos testigos, uno debajo del otro, al mismo margen.
    // Si el juego no tiene el texto no hay con qué comparar, así que el lado del
    // documento va en limpio: marcarlo entero como "insertado" no informaba nada.
    if(vacio){
      cuerpo += `<div class="r-wit"><span class="r-wit-lab">doc</span>
          <span class="r-wit-txt">${esc(doc)}</span></div>`;
      cuerpo += `<div class="r-wit"><span class="r-wit-lab">juego</span>
           <span class="r-wit-txt void">${r.status==='NOT_FOUND'
             ? 'no hay este texto en el juego' : 'la clave existe, sin traducir'}</span></div>`;
    } else {
      // Se dibujan las DOS formas y se muestra una; el botón de la barra cambia de
      // una a otra sin volver a comparar nada. Antes el diff se marcaba en las dos
      // líneas a la vez, así que cada una traía los dos textos entrelazados: el
      // doble de ruido para la misma información, y con muchas diferencias no se
      // podía leer ninguna de las dos versiones.
      // por palabra: es lo que hace legible el modo por lados (ver diffGrupos)
      const gr = diffGrupos(doc, game, true);
      cuerpo += `<div class="r-wit"><span class="r-wit-lab">doc</span><span class="r-wit-txt"
          ><span class="w-lados">${unLado(gr,'a')}</span
          ><span class="w-inline">${esc(doc)}</span></span></div>`;
      cuerpo += `<div class="r-wit"><span class="r-wit-lab">juego</span><span class="r-wit-txt"
          ><span class="w-lados">${unLado(gr,'b')}</span
          ><span class="w-inline">${diffSpan(doc, game)}</span></span></div>`;
    }

    // La firma: nombrar el carácter cuando la diferencia es ambigua a la vista.
    if(doc && game){
      const nota = charNote(doc, game);
      if(nota) cuerpo += `<p class="r-note"><span class="r-note-k">Carácter</span>${nota}</p>`;
      else if(r.kind==='MAYÚSCULAS/MINÚSCULAS')
        cuerpo += `<p class="r-note"><span class="r-note-k">Solo el caso</span>mismo texto, cambia mayúsculas y minúsculas</p>`;
      else if(r.kind) cuerpo += `<p class="r-note"><span class="r-note-k">${esc(r.kind)}</span></p>`;
    }
    // El nombre del juego no vive en el info.json (ADR 0005): sale
    // NOT_FOUND en los 12 idiomas, siempre. Decirlo acá evita que la herramienta
    // grite lo mismo en cada corrida y enseñe a ignorar el encabezado.
    // Sin zona NI en inglés: el documento describe algo que la build publicada
    // no trae (en G462 son las secciones JACKPOT LINK y MEGA BOOST enteras).
    // Se dice, con el enlace al archivo para comprobarlo, en vez de dejar la
    // fila sin respaldo y sin explicación.
    if(r.zona && !r.zona.id && !esperado(r)){
      const u = hrefSeguro(((LAST&&LAST.meta&&LAST.meta.enlaces)||{}).info_json_eng);
      cuerpo += `<p class="r-note info"><span class="r-note-k">info.json</span>ni en inglés aparece este texto: el juego publicado no trae esta parte${u?` · <a href="${esc(u)}" target="_blank" rel="noopener noreferrer">abrir el info.json en inglés</a>`:''}</p>`;
    }
    if(esperado(r))
      cuerpo += `<p class="r-note info"><span class="r-note-k">Esperado</span>el nombre del juego no viene en el info.json, así que este aviso sale siempre</p>`;
  }

  const copia = flag ? `<button type="button" class="r-copy" data-n="${n}">Copiar</button>` : '';
  // El respaldo: el trozo del info.json del que salió (o donde debería estar)
  // este texto. Se dibuja al abrirlo, no antes: un informe de 200 filas no
  // tiene por qué pintar 200 JSON que nadie va a mirar.
  const zbtn = (r.zona && r.zona.id)
    ? `<button type="button" class="r-zbtn" data-zrow="${n}" aria-expanded="false"
        title="Ver el bloque del info.json del que sale este texto">Ver en el info.json</button>` : '';
  const marca = `<span class="r-mark ${st.tone}">${esc(st.label)}</span>`;
  // Lo que coincide y el inventario ocupan UNA línea; solo los hallazgos se abren.
  const unaLinea = (r.status==='MATCH' || r.status==='GAME_ONLY');
  // El texto que se verificó es el del IDIOMA, no el inglés de referencia: en una
  // revisión de coreano hay que ver coreano. Antes esta línea pintaba r.en y el
  // informe entero salía en inglés (34 de 36 filas en fra, 36 de 36 en krs), con el
  // texto real escondido en el title del navegador. El inglés queda al lado, en
  // gris y recortado, porque sirve para ubicar la regla de un vistazo.
  const propio = (unaLinea ? (doc || game) : '') || r.en;
  const refEn = (unaLinea && r.en && norm_simple(r.en) !== norm_simple(propio))
    ? `<span class="r-ref" title="${esc(r.en)}">${esc(r.en)}</span>` : '';
  const bloque = unaLinea
    ? `<div class="r-one"><p class="r-lemma" lang="${esc(m&&m.lang||'')}">${esc(propio)}</p>${refEn}${marca}</div>`
    : `<div class="r-head">${marca}${key}${zbtn}${copia}</div>${cuerpo}` +
      (zbtn ? `<div class="r-zona" hidden></div>` : '');

  return `<article class="${cls}" data-status="${esc(r.status)}" data-sec="${esc(secName)}"
      data-en="${esc(r.en)}" data-ja="${esc(doc)}" data-game="${esc(game)}"
      data-key="${esc(r.game_key||'')}" data-label="${esc(st.label)}"
      ${r.zona&&r.zona.id?`data-zi="${ZONA_FILAS.push(r.zona)-1}"`:''}
      ${flag?'data-flag="1"':''}
      ${r.status==='MATCH'&&doc?`title="${esc(doc)}"`:''}>
      <div class="r-idx">${n}</div>
      <div class="r-main">${bloque}</div>
    </article>`;
}

/* ---------------------------------------------- respaldo en el info.json */
export let ZONA_FILAS = [];

// Avisos del informe: `aviso` (el paquete no dio ningún texto) y `avisos`, lo
// que el motor no pudo leer (red caída, un info.json ilegible): sin ellos el
// informe parecía completo y faltaban textos (M-04).
// `sin_revisar` (D-01): el documento tiene menos pares que el mínimo;
// las filas se muestran igual, pero «sin hallazgos» no quiere decir «correcto».
export function avisosHtml(data){
  const todos = (data.aviso ? [data.aviso] : []).concat(Array.isArray(data.avisos) ? data.avisos : []);
  const sr = data.sin_revisar;
  const cab = sr ? `<p class="r-note aviso"><span class="r-note-k">Sin revisar</span>${esc(sr.que_es || '')}${sr.detalle ? ' (' + esc(sr.detalle) + ')' : ''}</p>` : '';
  return cab + todos.map(a => `<p class="r-note aviso"><span class="r-note-k">Revisar antes</span>${esc(a)}</p>`).join('');
}

export function enlacesHtml(e){
  const partes = [];
  const lk = (lab, url, txt, tit) => { const h = hrefSeguro(url); if(h)
    partes.push(`<span><span class="v-lk">${lab}</span><a href="${esc(h)}" target="_blank"
      rel="noopener noreferrer" title="${esc(tit)}">${esc(txt)}</a></span>`); };
  lk('Documento', e.docx, e.docx_nombre || 'abrir en Drive', 'Abrir el documento en Google Drive (pestaña nueva)');
  lk('info.json', e.info_json, 'idioma comparado', e.info_json || '');
  lk('info.json', e.info_json_eng, 'inglés', e.info_json_eng || '');
  return partes.length ? `<div class="v-links">${partes.join('')}</div>` : '';
}

/* JSON -> HTML con los valores de `marcas` resaltados. `marcas` son rutas
   relativas al bloque (["items","lines",3]); se comparan como texto. */
export function jsonHtml(v, marcas){
  const set = new Set((marcas||[]).map(m => JSON.stringify(m.map(String))));
  const hit = ruta => set.has(JSON.stringify(ruta.map(String)));
  const pad = n => '  '.repeat(n);
  function val(x, ruta, nivel){
    if(Array.isArray(x)){
      if(!x.length) return '<span class="j-p">[]</span>';
      return '<span class="j-p">[</span>\n' + x.map((y,i) =>
        pad(nivel+1) + val(y, ruta.concat(i), nivel+1)).join('<span class="j-p">,</span>\n')
        + '\n' + pad(nivel) + '<span class="j-p">]</span>';
    }
    if(x && typeof x === 'object'){
      const ks = Object.keys(x);
      if(!ks.length) return '<span class="j-p">{}</span>';
      return '<span class="j-p">{</span>\n' + ks.map(k =>
        pad(nivel+1) + `<span class="j-k">${esc(JSON.stringify(k))}</span><span class="j-p">: </span>`
        + val(x[k], ruta.concat(k), nivel+1)).join('<span class="j-p">,</span>\n')
        + '\n' + pad(nivel) + '<span class="j-p">}</span>';
    }
    const s = esc(JSON.stringify(x));
    return hit(ruta) ? `<mark class="j-hit">${s}</mark>` : s;
  }
  return val(v, [], 0);
}

export function zonaHtml(z){
  const zs = (LAST && LAST.zonas) || {};
  const bloque = zs[z.id];
  if(!bloque) return '<div class="r-zona-aviso">No tengo el info.json de esta comparación.</div>';
  const e = (LAST.meta && LAST.meta.enlaces) || {};
  const url = hrefSeguro(bloque.idioma === 'eng' ? e.info_json_eng : e.info_json);
  const arch = bloque.archivo === 'info' ? 'info.json' : bloque.archivo + '.json';
  let h = `<div class="r-zona-h"><span>${esc(arch)}${bloque.idioma==='eng'?' (inglés)':''}</span>
      <code>${esc(bloque.ruta)}</code>
      ${url?`<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">abrir el archivo completo</a>`:''}</div>`;
  if(z.aproximada)
    h += `<div class="r-zona-aviso">${bloque.idioma==='eng'
      ? 'El idioma comparado no tiene este bloque: se muestra dónde está en inglés.'
      : 'El motor no encontró este texto, así que el bloque se ubicó por el inglés: esto es lo que el juego tiene ahí.'}</div>`;
  const marcadas = z.marcas || [];
  h += `<pre tabindex="0">${jsonHtml(bloque.json, marcadas)}</pre>`;
  return h;
}

export function onZona(e){
  const b = e.target.closest('.r-zbtn');
  if(!b) return;
  const row = b.closest('.r-row');
  const panel = row.querySelector('.r-zona');
  const z = ZONA_FILAS[+row.dataset.zi];
  if(!panel || !z) return;
  const abrir = panel.hidden;
  if(abrir && !panel.dataset.pintado){
    panel.innerHTML = zonaHtml(z);
    panel.dataset.pintado = '1';
  }
  panel.hidden = !abrir;
  b.setAttribute('aria-expanded', abrir ? 'true' : 'false');
  b.textContent = abrir ? 'Ocultar info.json' : 'Ver en el info.json';
  if(abrir){
    const m = panel.querySelector('.j-hit');
    if(m) m.scrollIntoView({block:'nearest'});
  }
}

/* El trabajo termina en un ticket de Jira: que no haya que retipear nada. */
export function onCopy(e){
  const b = e.target.closest('.r-copy');
  if(!b) return;
  const row = b.closest('.r-row'), m = (LAST&&LAST.meta)||{};
  const t = [
    `[${m.name||m.game||''} · ${m.lang||''}] ${row.dataset.sec} #${b.dataset.n} — ${row.dataset.label}`,
    `EN:    ${row.dataset.en}`,
    `Doc:   ${row.dataset.ja}`,
    `Juego: ${row.dataset.game || '(no está en el juego)'}`,
    row.dataset.key ? `Recurso: ${row.dataset.key}` : '',
    (m.enlaces && m.enlaces.docx) ? `Documento: ${m.enlaces.docx}` : '',
    (m.enlaces && m.enlaces.info_json) ? `info.json: ${m.enlaces.info_json}` : ''
  ].filter(Boolean).join('\n');
  const done = ()=>{ b.textContent='Copiado'; b.classList.add('done');
                     setTimeout(()=>{ b.textContent='Copiar'; b.classList.remove('done'); }, 1400); };
  if(navigator.clipboard && navigator.clipboard.writeText){
    navigator.clipboard.writeText(t).then(done, ()=>fallback(t,done));
  } else fallback(t,done);
}
export function fallback(text, done){
  const ta=document.createElement('textarea');
  ta.value=text; ta.style.position='fixed'; ta.style.opacity='0';
  document.body.appendChild(ta); ta.select();
  try{ document.execCommand('copy'); done(); } finally { ta.remove(); }
}

export function applyFilter(){
  const only=$('#onlyErrors').checked;
  const q=($('#q').value||'').trim().toLowerCase();
  const pane=document.querySelectorAll('#content .r-pane')[activeTab];
  const rows=pane?pane.querySelectorAll('.r-row'):[];
  let shown=0;
  rows.forEach(el=>{
    // data-status y no la clase: al ocultar se agrega 'hidden' y la clase deja
    // de servir como identidad del estado.
    const pide = el.dataset.flag==='1';
    const txt=(el.dataset.en+' '+el.dataset.sec+' '+el.dataset.ja+' '+el.dataset.game).toLowerCase();
    const ok=(!only||pide)&&(!q||txt.indexOf(q)>=0);
    el.classList.toggle('hidden',!ok);
    if(ok)shown++;
  });
  if(pane){
    const empty=pane.querySelector('.r-empty');
    if(empty) empty.hidden = shown>0 || rows.length===0;
  }
  $('#stat').textContent = rows.length ? `${shown} de ${rows.length}` : '';
}

/* Qué compara la pestaña Comparativa. Pura: la prueba tests/test_frontend.cjs. */
export function cmpListaHTML(items, modo){
  if(!items.length) return '<p class="s-hint">Marca arriba los idiomas a comparar.</p>';
  return '<ul class="c-lista">'+items.map(x=>'<li><b>'+esc(x.d.idioma)+'</b> · '+
    (modo ? (x.vid ? 'documento verificado y aprobado'+(x.por ? ' por '+esc(x.por) : '')
                   : '<span class="c-no">sin verificación aprobada: no se compara</span>')
          : 'el original · '+esc(nombreCorto(x.d.name)))+'</li>').join('')+'</ul>';
}
export function itemsCmp(){
  return docsElegidos().map(d=>{
    const vid=vidAprobado(d), e=VS[d.id], v=verifDeDoc(d, VERIFICADOS);
    const por=(e && e.job && e.job.aprob && e.job.aprob.por) || (v && v.aprobado && v.aprobado_por) || '';
    return {d, vid, por};
  });
}
export function pintarCmp(){
  const it=itemsCmp(), modo=modoVerificado();
  const c=$('#cmpLista');
  if(c) c.innerHTML = cmpListaHTML(it, modo);
  const n=$('#tabCmpN');
  if(n) n.textContent = !it.length ? '' : (modo ? it.filter(x=>x.vid).length+'/'+it.length+' listos' : it.length+' idioma(s)');
  sincronizarComparar();
}

/* ¿Por qué Comparar está bloqueado? '' = no lo está. Pura: la prueba
   tests/test_frontend.cjs. */
export function bloqueoComparar(modo, aprobados, elegidos){
  if(!modo || aprobados>0) return '';
  return elegidos
    ? 'Bloqueado por el modo verificado: ninguno de los idiomas marcados tiene una verificación aprobada. Ve a la pestaña «Verificaciones», verifícalos, decide cada fila y apruébalos con tu nombre. Para comparar los originales sin verificar, desmarca «Modo verificado».'
    : 'Bloqueado por el modo verificado: marca arriba los idiomas a revisar, verifícalos y apruébalos en la pestaña «Verificaciones». Para comparar los originales sin verificar, desmarca «Modo verificado».';
}
export function sincronizarComparar(){
  const b=$('#btn'), w=$('#btnWrap'), p=$('#btnPop'); if(!b || !w || !p) return;
  const it=itemsCmp();
  const m=bloqueoComparar(modoVerificado(), it.filter(x=>x.vid).length, it.length);
  b.setAttribute('aria-disabled', m ? 'true' : 'false');
  p.textContent=m;
  if(m) w.dataset.bloq='1'; else delete w.dataset.bloq;
}

/* ---------------------------------------------------------------- comparar */
/* Varios idiomas: uno tras otro contra el CDN; cada resultado queda en su
   pestaña. items: [{key, etiqueta, body, verificado}]. */
export let RESULTADOS={};
export let CMP_ITEMS=[], CMP_ACTIVO='', CMP_FECHA='';
export function guardarComparacion(){
  if(!CMP_ITEMS.length) return;
  IDB.poner('comparacion', {game:$('#game').value.trim(), fecha:CMP_FECHA, activo:CMP_ACTIVO,
    items:CMP_ITEMS.map(x=>({key:x.key, etiqueta:x.etiqueta, verificado:!!x.verificado})), resultados:RESULTADOS});
}
export function initComparativa(){
  (function(){
    IDB.leer('comparacion').then(c=>{
      if(!c || !Array.isArray(c.items) || !c.items.length || !c.resultados) return;
      if(CMP_ITEMS.length) return;          // ya se comparó algo en esta visita
      RESULTADOS=c.resultados; CMP_ITEMS=c.items; CMP_FECHA=c.fecha||'';
      const key = c.items.some(x=>x.key===c.activo) ? c.activo : c.items[0].key;
      mostrarResultado(c.items, key, true);
      setStatus('Comparación del '+fechaCorta(c.fecha)+' · '+(c.game||'')+' (recuperada al recargar la página).','ok');
    });
  })();
  (function(){
    const b=$('#btnCancel');
    if(b && b.addEventListener) b.addEventListener('click', cancelarComparativa);
  })();
  // Pestañas de los idiomas comparados: un solo manejador, sobre los de ahora.
  const bar=$('#multiRes');
  if(bar) bar.addEventListener('click', ev=>{
    const b=ev.target.closest('[data-res]');
    if(b){ mostrarResultado(CMP_ITEMS, b.dataset.res); guardarComparacion(); }
  });
  // F-09: como las pestañas de arriba: flechas, Inicio y Fin; abrir es elegir.
  // Las que todavía no tienen resultado (deshabilitadas) se saltan.
  if(bar) bar.addEventListener('keydown', ev=>{
    const b=ev.target && ev.target.closest && ev.target.closest('[data-res]'); if(!b) return;
    const hay=CMP_ITEMS.filter(x=>RESULTADOS[x.key]);
    const j=pestanaVecina(hay.length, hay.findIndex(x=>x.key===b.dataset.res), ev.key);
    if(j<0) return;
    ev.preventDefault();
    mostrarResultado(CMP_ITEMS, hay[j].key); guardarComparacion();
    const n=bar.querySelector('[data-res="'+String(hay[j].key).replace(/["\\]/g, '\\$&')+'"]'); if(n && n.focus) n.focus();
  });
  $('#btn').addEventListener('click', ()=>{
    const it0=itemsCmp();
    const bloq=bloqueoComparar(modoVerificado(), it0.filter(x=>x.vid).length, it0.length);
    if(bloq){ setStatus(bloq,'err'); return; }
    const faltaC=sisFalta(SIS && SIS.items, ['drive_lectura','cdn','demo']);
    if(faltaC){ setStatus(faltaC,'err'); sisAbrir(true); return; }
    abrirPestana('cmp');
    const mr=$('#multiRes'); if(mr) mr.hidden=true;
    const game=$('#game').value.trim();
    if(!game){ setStatus('Escribe el juego (nombre o código).','err'); return; }
    const modo = modoVerificado();
    if(modo){
      // Pasos 3 y 4 del modo verificado: solo los idiomas con verificado APROBADO.
      const ok=it0.filter(x=>x.vid);
      const cv=nuevaCorrida();
      compararVarios(ok.map(x=>({key:x.vid, etiqueta:x.d.idioma, verificado:true,
        body:{game, lang:'auto', drive:true, cdn:true, verificado_id:x.vid, error_test:false}})), cv);
      return;
    }
    if(!it0.length){ setStatus('Marca arriba al menos un idioma.','err'); return; }
    const cc=nuevaCorrida();
    const errTest=$('#errTest').checked;
    // Un solo idioma elegido a mano: manda ese idioma; si no, el del nombre.
    const manual = it0.length===1 && store.get('idiomaManual') && $('#lang').value!=='auto' ? $('#lang').value : '';
    compararVarios(it0.map(x=>({key:x.d.id, etiqueta:x.d.idioma,
      body:{game, lang: manual || x.d.lang || 'auto', drive:true, cdn:true,
            docx_id:x.d.id, docx_name:x.d.name, error_test:errTest}})), cc);
  });
}
/* F-09: una pestaña por idioma con id, aria-controls y una sola parada de
   tabulador (la abierta; si ninguna lo está, la primera con resultado). Con
   dos o más, #results es su tabpanel, nombrado por la pestaña abierta. */
export function pintarMultiRes(items, activo){
  const bar=$('#multiRes'); if(!bar) return;
  bar.hidden = items.length<2;
  const parada = items.some(x=>x.key===activo && RESULTADOS[x.key]) ? activo
               : ((items.find(x=>RESULTADOS[x.key]) || {}).key);
  bar.innerHTML = items.map((x, i)=>{
    const d=RESULTADOS[x.key];
    const n = !d ? '…' : (d.motivo==='cancelado' ? 'cancelada' : d.error ? 'error' : String((d.results||[]).filter(pideRevision).length));
    return '<button type="button" class="btn" role="tab" id="res-tab-'+i+'" aria-controls="results" data-res="'+esc(x.key)+'"'+
           ' aria-selected="'+(x.key===activo)+'" tabindex="'+(x.key===parada ? 0 : -1)+'"'+
           (d?'':' disabled')+'>'+esc(x.etiqueta)+' · '+esc(n)+'</button>';
  }).join('');
  const res=$('#results'); if(!res || !res.setAttribute) return;
  const i=items.findIndex(x=>x.key===activo);
  if(items.length>=2 && i>=0){ res.setAttribute('role', 'tabpanel'); res.setAttribute('aria-labelledby', 'res-tab-'+i); }
  else { res.removeAttribute('role'); res.removeAttribute('aria-labelledby'); }
}
/* Respuestas de /api/compare que no son un fallo del comparador: no hay con qué
   comparar (el juego no publica el idioma o el CDN no respondió). */
export const SIN_REVISAR={idioma_no_publicado:1, cdn_no_responde:1};
export function mostrarResultado(items, key, restaurar){
  const d=RESULTADOS[key]; if(!d) return;
  CMP_ACTIVO=key;
  pintarMultiRes(items, key);
  if(d.error){
    if(d.motivo==='cancelado'){ $('#results').innerHTML='<p class="s-status">'+esc(d.error)+'</p>'; return; }
    $('#results').innerHTML='<p class="s-status err">'+esc((SIN_REVISAR[d.motivo]?'Sin revisar: ':'Error: ')+d.error)+'</p>'; return;
  }
  render(d, restaurar);
}
/* Comparativa en marcha: {cancelada, ctrl (AbortController), informe}. */
export let CORRIDA=null;
export function nuevaCorrida(){
  CORRIDA={cancelada:false, ctrl:(typeof AbortController!=='undefined' ? new AbortController() : null), informe:''};
  const b=$('#btnCancel'); if(b){ b.hidden=false; b.disabled=false; }
  return CORRIDA;
}
export function cerrarCorrida(c){
  if(CORRIDA!==c) return;
  CORRIDA=null;
  const b=$('#btnCancel'); if(b) b.hidden=true;
}
export function cancelarComparativa(){
  const c=CORRIDA; if(!c || c.cancelada) return;
  c.cancelada=true;
  const b=$('#btnCancel'); if(b) b.disabled=true;
  setStatus('Cancelando la comparativa…','busy');
  if(c.ctrl) c.ctrl.abort();
}
/* Lo que se guarda de un idioma que no llegó a compararse. */
export function cmpCancelada(amedias){
  return {error: amedias ? 'Cancelada a mitad: este idioma no se comparó.' : 'Cancelada: este idioma no se comparó.', motivo:'cancelado'};
}
export function compararVarios(items, corrida){
  RESULTADOS={}; CMP_ITEMS=items; CMP_ACTIVO=''; CMP_FECHA=fechaAhora();
  const c=corrida || nuevaCorrida();
  let i=0, primero='';
  pintarMultiRes(items, '');
  $('#btn').disabled=true;
  marcarOcupado('#results', true);         // F-10: ocupado lo que se repinta, no #status
  const sig=()=>{
    if(c.cancelada && i<items.length){
      items.slice(i).forEach(x=>{ if(!RESULTADOS[x.key]) RESULTADOS[x.key]=cmpCancelada(false); });
      i=items.length;
    }
    if(i>=items.length){
      cerrarCorrida(c);
      $('#btn').disabled=false;
      marcarOcupado('#results', false);
      const canc=items.filter(x=>RESULTADOS[x.key] && RESULTADOS[x.key].motivo==='cancelado');
      if(canc.length){
        const malos=items.filter(x=>RESULTADOS[x.key] && RESULTADOS[x.key].error && RESULTADOS[x.key].motivo!=='cancelado');
        const hechos=items.length-canc.length;
        if(!primero){ primero=items[0].key; mostrarResultado(items, primero); } else pintarMultiRes(items, CMP_ACTIVO||primero);
        guardarComparacion();
        setStatus('Comparativa cancelada: '+hechos+' de '+items.length+' idioma(s) comparados'+
                  (malos.length?', '+malos.length+' con error':'')+'.', malos.length?'err':'');
        notificar('', 'Comparación cancelada · '+$('#game').value.trim(),
                  hechos+' de '+items.length+' idioma(s) comparados', [], '');
        entCargar();
        return;
      }
      const malos=items.filter(x=>RESULTADOS[x.key] && RESULTADOS[x.key].error);
      const d0=RESULTADOS[items[0].key]||{};
      if(items.length===1) setStatus(malos.length ? (SIN_REVISAR[d0.motivo] ? 'Sin revisar: ' : 'Error: ')+d0.error : 'Comparación terminada.', malos.length?'err':'ok');
      else setStatus('Comparación terminada: '+items.length+' idiomas'+(malos.length?', '+malos.length+' con error':'')+
                     '. Elige arriba de los resultados cuál ver.', malos.length?'err':'ok');
      const rev=items.map(x=>{ const d=RESULTADOS[x.key]||{};
        return x.etiqueta+': '+(d.error ? 'error' : (d.results||[]).filter(pideRevision).length); }).join(' · ');
      notificar('', 'Comparación terminada · '+$('#game').value.trim(), rev+(malos.length ? '' : ' (líneas que piden revisión)'),
                [], malos.length?'err':'ok');
      entCargar();
      return;
    }
    const x=items[i++];
    setStatus(x.msg || ('Comparando '+(items.length>1?i+' de '+items.length+' · ':'')+x.etiqueta+
              (x.verificado?' (verificado y aprobado)':'')+' contra el info.json publicado en el CDN…'),'busy');
    api('/api/compare', {cuerpo:x.body, signal: c.ctrl ? c.ctrl.signal : undefined})
      .then(r=>{
        RESULTADOS[x.key] = r.red ? (c.cancelada ? cmpCancelada(true) : {error:r.error})
                          : r.ok ? r.datos : Object.assign({}, r.datos, {error:r.error});
      })
      .finally(()=>{
        if(!primero){ primero=x.key; mostrarResultado(items, x.key); } else pintarMultiRes(items, CMP_ACTIVO||primero);
        guardarComparacion();
        sig();
      });
  };
  sig();
}
