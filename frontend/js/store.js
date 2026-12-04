// Aquí tengo el pequeño almacén compartido del navegador. Para empezar guardo lo último que dijo el servidor, que son
// el estado, las señales y los banners, y dos ayudas muy básicas, $ y html. Lo hago así porque la página nunca decide
// nada del juego, ya que solo recuerda lo que le llega del servidor para poder pintarlo, y cada módulo lo lee desde
// un único sitio.

export const S = {
  estado: null,        // último mensaje "state" completo
  previo: null,        // el estado anterior, que sirve para animar solo lo nuevo
  evento: "",          // qué evento provocó el último estado
  veredicto: null,     // resultado de la auditoría del showdown
  senales: null,       // último mensaje "signals"
  config: null,        // configuración pública, con el perfil, la fuente y los componentes
  fallos: [],          // fallos F5 a F9 activos
  perfiles: {},        // perfiles recibidos por asiento
  conectado: false,
};

/** Es un atajo para seleccionar un elemento por su id o selector. */
export const $ = (sel, raiz = document) => (sel.startsWith("#") || sel.startsWith(".") || sel.includes(" ") || sel.includes("[")
  ? raiz.querySelector(sel) : raiz.getElementById ? raiz.getElementById(sel) : raiz.querySelector(sel));

/** Escapo el texto para meterlo en innerHTML sin riesgo, porque los nombres los escribe el usuario. */
export function esc(texto) {
  return String(texto ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

/** Hago la lectura y la escritura de forma segura en localStorage, que puede lanzar error en una ventana privada, así que uso try/catch. */
export function guardar(clave, valor) { try { localStorage.setItem(clave, JSON.stringify(valor)); } catch { /* sin almacenamiento */ } }
export function leer(clave, porDefecto) { try { const v = localStorage.getItem(clave); return v === null ? porDefecto : JSON.parse(v); } catch { return porDefecto; } }
