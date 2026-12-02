import "./estilo.css";

const $ = (id) => document.getElementById(id);
const ESTADOS = { MATCH: "Coincide", TYPO: "Errata", DIFF: "Distinto", NOT_FOUND: "No está en el juego" };

async function api(ruta, opciones) {
  const r = await fetch(ruta, opciones);
  const cuerpo = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(cuerpo.detail || `Error ${r.status}`);
  return cuerpo;
}

function celda(fila, texto, clase) {
  const td = fila.insertCell();
  td.textContent = texto ?? "";
  if (clase) td.className = clase;
  return td;
}

function resumen(conteos) {
  return Object.entries(conteos).map(([k, n]) => `${ESTADOS[k] || k}: ${n}`).join(" · ");
}

async function estado() {
  const caja = $("estado");
  try {
    const r = await fetch("/api/health");
    const e = await r.json();
    const ok = r.ok && e.db === "ok";
    caja.textContent = ok ? `API ok · BD ok · ${e.host}` : `API ok · BD ${e.db}`;
    caja.className = "estado " + (ok ? "ok" : "mal");
  } catch {
    caja.textContent = "API sin respuesta";
    caja.className = "estado mal";
  }
}

async function cargarJuegos() {
  const sel = $("juego");
  try {
    const juegos = await api("/api/juegos");
    sel.replaceChildren(...juegos.map((j) => new Option(`${j.codigo} · ${j.nombre} (${j.idiomas.join(", ")})`, j.codigo)));
  } catch (e) {
    $("mensaje").textContent = "No se pudo leer el catálogo: " + e.message;
  }
}

function mostrar(c) {
  $("resultado").hidden = false;
  $("resumen").textContent = `${c.juego} · ${c.nombre} · ${c.lang} · ${c.pares} pares — ${resumen(c.conteos)}`
    + (c.sin_revisar ? " (sin revisar: pocos pares)" : "");
  const cuerpo = $("filas");
  cuerpo.replaceChildren();
  for (const f of c.filas) {
    const tr = cuerpo.insertRow();
    celda(tr, ESTADOS[f.estado] || f.estado, "est " + f.estado.toLowerCase());
    celda(tr, f.seccion);
    celda(tr, f.en);
    celda(tr, f.doc_texto);
    celda(tr, f.juego_texto);
  }
}

async function cargarHistorial() {
  const cuerpo = $("historial");
  try {
    const lista = await api("/api/comparaciones");
    cuerpo.replaceChildren();
    for (const c of lista) {
      const tr = cuerpo.insertRow();
      tr.tabIndex = 0;
      tr.className = "clic";
      tr.onclick = tr.onkeydown = async (ev) => {
        if (ev.type === "keydown" && ev.key !== "Enter") return;
        mostrar(await api(`/api/comparaciones/${c.id}`));
        $("resultado").scrollIntoView({ behavior: "smooth" });
      };
      celda(tr, c.id);
      celda(tr, new Date(c.creada).toLocaleString("es-PE"));
      celda(tr, c.juego);
      celda(tr, c.lang);
      celda(tr, c.documento);
      celda(tr, resumen(c.conteos));
    }
    if (!lista.length) celda(cuerpo.insertRow(), "Todavía no hay comparaciones.").colSpan = 6;
  } catch (e) {
    cuerpo.replaceChildren();
    celda(cuerpo.insertRow(), "Historial no disponible: " + e.message, "mal").colSpan = 6;
  }
}

$("form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const boton = ev.submitter;
  boton.disabled = true;
  $("mensaje").textContent = "Comparando…";
  try {
    mostrar(await api("/api/comparaciones", { method: "POST", body: new FormData(ev.target) }));
    $("mensaje").textContent = "";
    cargarHistorial();
  } catch (e) {
    $("mensaje").textContent = e.message;
  } finally {
    boton.disabled = false;
    estado();
  }
});

estado();
cargarJuegos();
cargarHistorial();
setInterval(estado, 5000);
