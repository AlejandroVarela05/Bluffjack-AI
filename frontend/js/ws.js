// Aquí gestiono la conexión WebSocket con el servidor. Conecto con /ws, reparto cada mensaje al manejador de su
// "type" y reconecto con espera creciente si se cae. Lo hago así porque el servidor manda siempre el estado completo
// al conectar, de modo que una pestaña recargada o reconectada se recupera sola, sin lógica de sincronización.
// Además, "enviar" descarta el mensaje, en lugar de fallar, si todavía no hay conexión, y así una tecla pulsada justo
// al reconectar no rompe nada.
import { S } from "./store.js";

const manejadores = {};
let socket = null;
let espera = 500;

export function alRecibir(tipo, fn) { (manejadores[tipo] ||= []).push(fn); }

export function enviar(obj) {
  if (socket && socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify(obj));
}

export function conectar() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  socket = new WebSocket(`${proto}://${location.host}/ws`);
  socket.onopen = () => { S.conectado = true; espera = 500; (manejadores["_conexion"] || []).forEach((f) => f(true)); };
  socket.onmessage = (e) => {
    let msg;
    try { msg = JSON.parse(e.data); } catch { return; }       // un mensaje roto no debe parar la página
    msg._llegada = performance.now();
    (manejadores[msg.type] || []).forEach((f) => { try { f(msg); } catch (err) { console.error("Error en manejador", msg.type, err); } });
  };
  socket.onclose = () => {
    S.conectado = false;
    (manejadores["_conexion"] || []).forEach((f) => f(false));
    setTimeout(conectar, espera);
    espera = Math.min(espera * 2, 5000);                       // espera creciente, con un tope de 5 s
  };
  socket.onerror = () => socket.close();
}
