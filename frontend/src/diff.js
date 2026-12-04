/* static/js/diff.js — diff por caracteres y nombres de caracteres invisibles.
   Salió del <script> de index.html (F-16). */
import { esc } from './util.js';

/* ------------------------------------------------------------ diff por LCS */
export function lcsOps(a, b) {
  const n = a.length, m = b.length;
  const dp = [];
  for (let i = 0; i <= n; i++) dp.push(new Uint16Array(m + 1));
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--)
    dp[i][j] = a[i] === b[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
  const out = []; let i = 0, j = 0;
  while (i < n && j < m) {
    if (a[i] === b[j]) { out.push(['e', a[i], b[j]]); i++; j++; }
    else if (dp[i + 1][j] >= dp[i][j + 1]) { out.push(['d', a[i], '']); i++; }
    else { out.push(['a', '', b[j]]); j++; }
  }
  while (i < n) out.push(['d', a[i++], '']);
  while (j < m) out.push(['a', '', b[j++]]);
  return out;
}

// Espacios y tabulaciones se dibujan: si no, la diferencia marcada es un hueco.
export const toVis = s => (s||'').replace(/ /g,'·').replace(/\t/g,'⇥');

/* Los dos textos agrupados en tramos IGUAL / CAMBIO. De acá salen las dos formas
   de mostrar una diferencia, que sirven para cosas distintas:

   POR LADOS      cada línea muestra su PROPIO texto, completo y en orden, con sus
                  tramos distintos subrayados. Se puede leer cada versión.
   ENTRELAZADAS   una sola línea con los dos textos intercalados, lo quitado
                  tachado y lo puesto subrayado. Compacto y perfecto cuando la
                  diferencia es un carácter (se ven pegados), ilegible cuando hay
                  muchas: las dos versiones se pisan y no se lee ninguna. */
export function diffGrupos(a, b, porPalabra){
  // `lcsOps` compara con === sobre cualquier cosa indexable, así que sirve igual
  // para una cadena (carácter por carácter) que para un arreglo de palabras.
  // POR PALABRA es lo que hace legible el modo por lados: comparando por carácter,
  // '[SYMBOL_12]' contra '##sym_12.png##' se marcaba como '[[SYMBOL]_12[]' — un
  // confeti de letras sueltas que es peor que no marcar nada. El split conserva
  // los espacios como fichas propias para que el texto se pueda rearmar tal cual.
  const ta = porPalabra ? (a||'').split(/(\s+)/) : (a||'');
  const tb = porPalabra ? (b||'').split(/(\s+)/) : (b||'');
  const g=[]; let modo=null, bufA=[], bufB=[];
  const cerrar=()=>{
    if(modo) g.push({modo, a:bufA.join(''), b:bufB.join('')});
    modo=null; bufA=[]; bufB=[];
  };
  lcsOps(ta, tb).forEach(op=>{
    const m = op[0]==='e' ? 'igual' : 'cambio';
    if(m!==modo) cerrar(), modo=m;
    if(op[0]==='e'){ bufA.push(op[1]); bufB.push(op[2]); }
    else if(op[0]==='d') bufA.push(op[1]);
    else bufB.push(op[2]);
  });
  cerrar();
  // Un tramo IGUAL que es solo espacio entre dos cambios no informa nada y parte
  // la marca en pedacitos: «posizione» «solo» «sui» «rulli». Se absorbe para que
  // quede una sola marca continua sobre todo el trecho que difiere.
  const fus=[];
  for(const x of g){
    const p1=fus[fus.length-1], p2=fus[fus.length-2];
    if(x.modo==='cambio' && p1 && p1.modo==='igual' && !p1.a.trim()
       && p2 && p2.modo==='cambio'){
      p2.a += p1.a + x.a; p2.b += p1.b + x.b;
      fus.pop();
      continue;
    }
    fus.push(x);
  }
  return fus;
}

// Un lado, completo, con lo suyo marcado. `cual` es 'a' (doc) o 'b' (juego).
export function unLado(grupos, cual){
  let out='';
  grupos.forEach(g=>{
    const t=g[cual];
    if(!t) return;
    if(g.modo==='igual'){ out+=esc(t); return; }
    // El punto medio solo cuando la diferencia ES el espacio. Dentro de un trecho
    // largo es ruido, y ahí el subrayado ya alcanza para ver dónde difiere.
    out += `<span class="d-mark">${esc(t.trim() ? t : toVis(t))}</span>`;
  });
  return out;
}

export function diffSpan(expected, found){
  if(expected===found) return esc(found);
  let out='', bufE='', bufF='';
  const flush=()=>{
    if(bufE) out+=`<span class="d-out">${esc(toVis(bufE))}</span>`;
    if(bufF) out+=`<span class="d-in">${esc(toVis(bufF))}</span>`;
    bufE=bufF='';
  };
  lcsOps(expected||'', found||'').forEach(op=>{
    // op es ['e',a,b] | ['d',a,''] | ['a','',b]: lo insertado viaja en op[2].
    // Usar op[1] para las inserciones las dejaba vacías y el texto añadido no se
    // veía nunca — solo se veía tachado lo quitado, sin con qué se reemplazaba.
    if(op[0]==='e'){ flush(); out+=esc(op[1]); }
    else if(op[0]==='d') bufE+=op[1];
    else bufF+=op[2];
  });
  flush();
  return out;
}

/* ------------------------------------- FIRMA: inspector de caracteres ------
   Los caracteres que de verdad causan confusión en estos documentos. La lista
   es corta a propósito: son los que aparecieron comparando los 12 idiomas de
   101 Lions (la autocorrección de Word cambia guiones y comillas). Cualquier
   otro carácter se muestra igual, solo que con su código y sin nombre.        */
export const CHARNAME = {
  0x0020:'espacio', 0x00a0:'espacio duro', 0x2007:'espacio de cifra',
  0x202f:'espacio fino', 0x3000:'espacio ideográfico', 0x0009:'tabulación',
  0x002d:'guion', 0x2010:'guion', 0x2011:'guion sin corte', 0x2012:'raya de cifras',
  0x2013:'raya corta', 0x2014:'raya', 0x2212:'signo menos', 0xff0d:'guion ancho completo',
  0x0027:'apóstrofo recto', 0x2019:'apóstrofo curvo', 0x2018:'comilla simple izq.',
  0x0022:'comilla recta', 0x201c:'comilla curva izq.', 0x201d:'comilla curva der.',
  0x002e:'punto', 0x3002:'punto ideográfico', 0x00b7:'punto medio', 0x30fb:'punto katakana',
  0x002c:'coma', 0x3001:'coma ideográfica', 0x00ad:'guion blando'
};
export function cpTag(ch){
  const cp = ch.codePointAt(0);
  const hex = 'U+' + cp.toString(16).toUpperCase().padStart(4,'0');
  const name = CHARNAME[cp];
  return `<span class="r-cp"><b>${esc(toVis(ch))}</b> <span class="r-cp-code">${hex}${name?' '+esc(name):''}</span></span>`;
}
// ¿La diferencia se reduce a unos pocos caracteres sueltos? Entonces se nombran.
export function charNote(a, b){
  const pares=[]; let bufA='', bufB='';
  const flush=()=>{ if(bufA||bufB) pares.push([bufA,bufB]); bufA=bufB=''; };
  lcsOps(a||'', b||'').forEach(op=>{
    if(op[0]==='e') flush();
    else if(op[0]==='d') bufA+=op[1];
    else bufB+=op[2];        // lo insertado va en op[2], no en op[1]
  });
  flush();
  // solo sustituciones de un carácter por otro, y como mucho tres
  const utiles = pares.filter(p => [...p[0]].length===1 && [...p[1]].length===1 && p[0]!==p[1]);
  if(!utiles.length || utiles.length>3 || utiles.length!==pares.length) return '';
  const vistos=new Set(), partes=[];
  utiles.forEach(([x,y])=>{
    const k=x+'>'+y; if(vistos.has(k)) return; vistos.add(k);
    partes.push(`${cpTag(x)} <span class="r-cp-code">→</span> ${cpTag(y)}`);
  });
  return partes.join(' &nbsp; ');
}
