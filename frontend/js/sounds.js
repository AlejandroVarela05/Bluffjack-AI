// Aquí genero los sonidos cortos con la API de audio del navegador, que son el de carta, el de fichas y el de "te
// escucho". Creo los sonidos al instante con osciladores y ruido, sin archivos de audio externos, y con un volumen
// propio, separado del volumen del narrador. Lo hago así por tres motivos, que son cero problemas de licencia, cero
// peso extra y respuesta inmediata, ya que el tono de "te escucho" debe sonar en menos de 100 ms. El contexto de
// audio solo se puede activar tras un gesto del usuario, y por eso se desbloquea con la primera tecla o clic.
import { guardar, leer } from "./store.js";

let ctx = null;
let volumen = leer("volumenEfectos", 0.5);

function contexto() {
  if (!ctx) { try { ctx = new (window.AudioContext || window.webkitAudioContext)(); } catch { ctx = null; } }
  return ctx;
}
export function desbloquear() { const c = contexto(); if (c && c.state === "suspended") c.resume(); }
export function fijarVolumen(v) { volumen = v; guardar("volumenEfectos", v); }
export function obtenerVolumen() { return volumen; }

function tono(frec, dur, tipo = "sine", vol = 0.3, inicio = 0) {
  const c = contexto(); if (!c || volumen === 0) return;
  const t0 = c.currentTime + inicio;
  const o = c.createOscillator(), g = c.createGain();
  o.type = tipo; o.frequency.value = frec;
  g.gain.setValueAtTime(0, t0); g.gain.linearRampToValueAtTime(vol * volumen, t0 + 0.005);
  g.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
  o.connect(g).connect(c.destination); o.start(t0); o.stop(t0 + dur + 0.02);
}
function ruido(dur, vol = 0.25, filtro = 2500, inicio = 0) {
  const c = contexto(); if (!c || volumen === 0) return;
  const n = Math.floor(c.sampleRate * dur), buf = c.createBuffer(1, n, c.sampleRate), d = buf.getChannelData(0);
  for (let i = 0; i < n; i++) d[i] = (Math.random() * 2 - 1) * (1 - i / n);
  const s = c.createBufferSource(), f = c.createBiquadFilter(), g = c.createGain();
  s.buffer = buf; f.type = "bandpass"; f.frequency.value = filtro; g.gain.value = vol * volumen;
  s.connect(f).connect(g).connect(c.destination); s.start(c.currentTime + inicio);
}

const SONIDOS = {
  te_escucho: () => tono(880, 0.09, "sine", 0.22),
  carta: () => { ruido(0.07, 0.3, 3500); ruido(0.05, 0.2, 1800, 0.06); },
  fichas: () => { for (let i = 0; i < 3; i++) tono(1800 - i * 150, 0.05, "triangle", 0.18, i * 0.045); },
};
export function sonar(nombre) { try { (SONIDOS[nombre] || (() => {}))(); } catch { /* el sonido nunca debe romper la página */ } }
