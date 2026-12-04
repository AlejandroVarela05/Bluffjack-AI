// Aquí arranco todo y decido qué pantalla mostrar según la fase que dice el servidor. Para empezar conecto el
// WebSocket, monto las pantallas P0 a P6, traduzco las teclas a mensajes "key" y mido el tiempo de pintado para la
// telemetría (E2), que va desde que llega un "state" hasta que el navegador lo pinta. Lo hago así porque la regla de
// oro es que la página nunca decide nada del juego, ya que solo pinta lo que dice el servidor y le manda las teclas.
// Por eso aquí no hay ninguna regla del póker, solo "si la fase es X, muestra Y".
import { alternarProyector, iniciarA11y } from "./a11y.js";
import { actualizarPod, actualizarSenales, iniciarPods } from "./pods.js";
import { pintarMesa } from "./scene.js";
import { montarP0, saludar } from "./screens/p0_entry.js";
import { actualizarCalibracion, actualizarSemaforos, montarP1 } from "./screens/p1_calibration.js";
import { actualizarGestos, montarGestos } from "./screens/p1b_gestos.js";
import { mostrarConfirmacion } from "./screens/p3_confirm.js";
import { mostrarShowdown } from "./screens/p4_showdown.js";
import { mostrarResumen } from "./screens/p5_summary.js";
import { mostrarPerfiles } from "./screens/p6_profile.js";
import { desbloquear, sonar } from "./sounds.js";
import { S, esc } from "./store.js";
import { alRecibir, conectar, enviar } from "./ws.js";
import { alternarRayosX } from "./xray.js";

const $ = (id) => document.getElementById(id);
const JUEGO = new Set(["REPARTO", "VENTANA", "APUESTAS", "APUESTAS_2", "PEDIR", "VENTANA_ROBO", "ENSEÑAR", "CONFIRMAR", "SHOWDOWN", "FIN_SIN_SHOWDOWN", "AUDITORIA", "REVISION"]);

// Aquí va el arranque.
iniciarA11y();
iniciarPods();
montarP0($("p0"));
montarP1($("p1"));
montarGestos($("p1b"));

// Aquí va qué pantalla mostrar.
function mostrarPantalla(fase) {
  $("p0").hidden = fase !== "ENTRADA" && fase !== "INICIO";
  $("p1").hidden = fase !== "CALIBRACION";
  $("p1b").hidden = fase !== "GESTOS";
  $("p5").hidden = fase !== "RESUMEN";
  $("p3").hidden = fase !== "CONFIRMAR";
  $("p4").hidden = !(fase === "REVISION" || fase === "AUDITORIA");
  document.getElementById("mesa").style.visibility = JUEGO.has(fase) ? "visible" : "hidden";
}

// Aquí van los mensajes del servidor.
alRecibir("hello", (m) => { S.config = m.config; });

alRecibir("state", (m) => {
  S.previo = S.estado; S.estado = m.state; S.evento = m.evento; S.veredicto = m.veredicto || S.veredicto;
  const e = m.state;
  mostrarPantalla(e.fase);
  pintarMesa(e, S.previo);
  for (const seat of [1, 2]) actualizarPod(seat, { ...e.jugadores[String(seat)], nivel_observado: S.perfiles[seat]?.nivel_observado },
    e.turno === seat && ["APUESTAS", "APUESTAS_2", "PEDIR", "ENSEÑAR"].includes(e.fase));
  if (e.fase === "REVISION" || e.fase === "AUDITORIA") mostrarShowdown($("p4"), e, S.veredicto);
  if (m.sin_biometria) for (const s of [1, 2]) if (m.sin_biometria[String(s)]) actualizarSenales(s, { sin_biometria: true });
    // Mido el pintado (E2), desde la marca de llegada hasta el siguiente cuadro de animación.
  const llegada = m._llegada;
  requestAnimationFrame(() => enviar({ type: "paint", dt_ms: Math.round(performance.now() - llegada) }));
});

alRecibir("signals", (m) => {
  S.senales = m;
  for (const seat of [1, 2]) actualizarSenales(seat, m.jugadores?.[String(seat)]);
  if (!$("p1").hidden) actualizarSemaforos(m);
    // Los iconos de estado fijos de la barra superior (Nielsen 1) laten según la calidad del asiento 1 o 2.
  const q = Math.max(m.jugadores?.["1"]?.calidad?.pulso ?? 0, m.jugadores?.["2"]?.calidad?.pulso ?? 0);
  fijarEstado("pulso", q >= 0.5 ? "ok" : q > 0 ? "warning" : "gris", q >= 0.5 ? "ok" : q > 0 ? "débil" : "sin señal");
});

alRecibir("narrator", (m) => {
  $("texto-narrador").textContent = m.texto;
  $("subtitulo-aria").textContent = m.texto;             // es una región ARIA live, así que el lector de pantalla la anuncia
});
alRecibir("transcript", (m) => {
  const t = $("transcripcion");
  t.textContent = m.final ? `«${m.texto}» (${Math.round(m.confianza * 100)} %)` : "…";
  t.classList.add("on"); clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove("on"), m.final ? 3500 : 1500);
});
alRecibir("confirm_request", (m) => mostrarConfirmacion($("p3"), m));
alRecibir("rejected", (m) => anadirBanner("rechazo", "info", `${m.motivo}${m.legales.length ? " · Puedes: " + m.legales.slice(0, 3).join(" · ") : ""}`, true, 6000));
alRecibir("banner", (m) => {
  const nombre = { camara: "camara", audio: "audio", narrador: "narrador", pulso: "pulso" }[m.modalidad];
  if (nombre) fijarEstado(nombre, m.activo ? (m.nivel === "error" ? "error" : "warning") : "ok", m.activo ? "degradado" : "ok");
  anadirBanner(m.modalidad + (m.seat || ""), m.nivel, m.texto, m.activo);
});
alRecibir("sound", (m) => { if (m.nombre === "te_escucho") { $("te-escucho").classList.add("on"); setTimeout(() => $("te-escucho").classList.remove("on"), 900); } sonar(m.nombre); });
alRecibir("gesture_check", (m) => actualizarGestos(m));
alRecibir("calibration", (m) => { if (m.seat === 1) actualizarCalibracion(m); });
alRecibir("keyboard_feedback", (m) => { $("buffer-teclado").textContent = m.buffer || ""; });
alRecibir("summary", (m) => mostrarResumen($("p5"), m));
alRecibir("profile", (m) => {
  S.perfiles[m.seat] = m; saludar(m);
    // Solo abro la pantalla de perfiles si estoy en la revisión o en el resumen, y en la entrada solo saludo.
  if (S.estado && ["REVISION", "AUDITORIA", "RESUMEN"].includes(S.estado.fase) && !$("p6").dataset.cerradoPorUsuario) mostrarPerfiles($("p6"), S.perfiles);
});
alRecibir("telemetry", (m) => {
  S.fallos = m.fallos;
  if (!$("panel-f2").hidden) pintarF2(m);
});
alRecibir("fault", (m) => anadirBanner("fallo-" + m.nombre, "info", `Fallo provocado «${m.nombre}»: ${m.activo ? "ACTIVO" : "desactivado"} (se repite con la misma tecla)`, true, 4000));
alRecibir("_conexion", (ok) => { if (!ok) anadirBanner("conexion", "error", "Conexión con el servidor perdida: reintentando…", true); else quitarBanner("conexion"); });

// Aquí van los iconos de estado y los banners.
function fijarEstado(mod, estado, texto) {
  const el = document.querySelector(`.estado[data-mod="${mod}"]`);
  if (!el) return;
  el.dataset.estado = estado;
  el.querySelector(".forma").textContent = { ok: "●", warning: "◆", error: "▲", gris: "▲" }[estado] || "●";
  el.querySelector("em").textContent = texto;
}
function quitarBanner(id) { document.getElementById(`b-${id}`)?.remove(); }
function anadirBanner(id, nivel, texto, activo, ms = 0) {
  quitarBanner(id);
  if (!activo || !texto) return;
  const forma = nivel === "error" ? "▲" : nivel === "info" ? "●" : "◆";
  const d = document.createElement("div");
  d.className = `banner ${nivel}`; d.id = `b-${id}`; d.innerHTML = `<i class="forma">${forma}</i> ${esc(texto)}`;
  $("banners").appendChild(d);
  if (ms) setTimeout(() => d.remove(), ms);
}

// Aquí va el panel F2 de latencias.
function pintarF2(m) {
  const filas = Object.entries(m.latencias).map(([e, v]) => `<tr><th>${esc(e)}</th><td>${v.p50.toFixed(1)}</td><td>${v.p95.toFixed(1)}</td><td>${v.max.toFixed(1)}</td></tr>`).join("");
  const r = m.recursos || {};
  $("panel-f2").innerHTML = `<b>Latencias (ms)</b><table class="simple"><tr><th></th><th>p50</th><th>p95</th><th>máx</th></tr>${filas || "<tr><td colspan=4>sin datos</td></tr>"}</table>
    <div>RAM proceso: ${r.ram_proceso_mb ? Math.round(r.ram_proceso_mb) + " MB" : "–"} · CPU: ${r.cpu_pct ?? "–"} % · VRAM: ${r.vram_mb ? Math.round(r.vram_mb) + " MB" : "–"}</div>
    <div>Fallos activos: ${m.fallos.length ? esc(m.fallos.join(", ")) : "ninguno"}</div>`;
}

// Aquí va el teclado. La página no interpreta las teclas, sino que las manda al servidor, que las traduce a órdenes
// con EntradaTeclado. Solo atiendo en local las que son de la interfaz, que son P, para el proyector, X, para los
// rayos X, y F2, para el panel de latencias.
document.addEventListener("keydown", (e) => {
  desbloquear();                                              // el audio del navegador necesita un gesto del usuario
  const destino = e.target;
  if (destino && ["INPUT", "TEXTAREA", "SELECT"].includes(destino.tagName)) return;   // no robo teclas a los formularios
  if (destino && destino.tagName === "BUTTON" && (e.key === " " || e.key === "Enter")) return;  // ni a los botones enfocados
  if (["F5", "F6", "F7", "F8", "F9"].includes(e.key)) { e.preventDefault(); enviar({ type: "debug_fault", key: e.key }); return; }
  if (e.key === "F2") { e.preventDefault(); $("panel-f2").hidden = !$("panel-f2").hidden; return; }
  if (e.key === "F1" || e.key === "F3" || e.key === "Tab") e.preventDefault();
  if (!e.ctrlKey && (e.key === "p" || e.key === "P")) { alternarProyector(); return; }
  if (!e.ctrlKey && (e.key === "x" || e.key === "X")) { alternarRayosX(); return; }
  if (e.key === " ") e.preventDefault();                       // para que el espacio no haga scroll
  if (e.altKey || e.metaKey) return;
  enviar({ type: "key", key: e.key, ctrl: e.ctrlKey });
});
document.addEventListener("pointerdown", desbloquear, { once: true });

conectar();
