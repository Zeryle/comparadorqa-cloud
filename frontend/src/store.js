/* src/store.js — estado de la página que sobrevive a recargar (versión mínima del
   store.js del original: solo lo que usa la comparativa). La vista (por lados o
   entrelazadas) se elige una vez y queda; el filtro y la búsqueda son de la sesión.
   IDB es el IndexedDB del original: la última comparación (con varios idiomas pasa
   de lo que cabe en localStorage) y vuelve al recargar. */
import { lsGet, lsSet } from './util.js';

const CLAVE = 'cqa-cloud-sesion';
const IDB_NOMBRE = 'cqa-cloud';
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

export const IDB = {
  p: null,
  abrir() {
    if (this.p) return this.p;
    this.p = new Promise((res, rej) => {
      if (typeof indexedDB === 'undefined') return rej(new Error('sin IndexedDB'));
      const q = indexedDB.open(IDB_NOMBRE, 1);
      q.onupgradeneeded = () => q.result.createObjectStore('kv');
      q.onsuccess = () => res(q.result);
      q.onerror = () => rej(q.error);
    });
    return this.p;
  },
  poner(k, v) {
    return this.abrir().then(db => new Promise((res, rej) => {
      const tx = db.transaction('kv', 'readwrite'); tx.objectStore('kv').put(v, k);
      tx.oncomplete = () => res(); tx.onerror = () => rej(tx.error);
    })).catch(() => {});
  },
  leer(k) {
    return this.abrir().then(db => new Promise((res, rej) => {
      const q = db.transaction('kv').objectStore('kv').get(k);
      q.onsuccess = () => res(q.result); q.onerror = () => rej(q.error);
    })).catch(() => null);
  },
};
