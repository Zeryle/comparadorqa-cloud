/* src/store.js — estado de la página que sobrevive a recargar (versión mínima del
   store.js del original: solo lo que usa la comparativa). La vista (por lados o
   entrelazadas) se elige una vez y queda; el filtro y la búsqueda son de la sesión. */
import { lsGet, lsSet } from './util.js';

const CLAVE = 'cqa-cloud-sesion';
const SESION = (() => { try { const o = JSON.parse(lsGet(CLAVE) || 'null'); return o && typeof o === 'object' ? o : {}; } catch (e) { return {}; } })();
const DATOS = {
  vista: SESION.vista === 'inline' ? 'inline' : 'lados',   // 'lados' por defecto: se puede LEER con muchas diferencias
  cmpSolo: false, cmpBuscar: '', cmpSeccion: '', idiomaManual: '',
};

export const store = {
  get(k) { return DATOS[k]; },
  set(k, v) {
    DATOS[k] = v;
    if (k === 'vista') lsSet(CLAVE, JSON.stringify({ vista: v }));
  },
};
