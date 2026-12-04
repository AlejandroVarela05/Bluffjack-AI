// Aquí monto la pantalla P5, que es el resumen de la sesión. Enseño las manos jugadas, el acierto del sistema con su
// intervalo, el marcador final de IA frente a rival, las latencias y las órdenes corregidas, y ofrezco abrir el
// informe HTML, ver los perfiles y borrar los datos. Lo hago así porque los resultados quedan guardados y listos para
// la memoria, y el botón de borrar cumple la promesa de privacidad, ya que el jugador controla su dato hasta el
// final.
import { esc } from "../store.js";
import { enviar } from "../ws.js";

export function mostrarResumen(el, r) {
  const a = r.auditoria || {}, m = r.marcador || {};
  const filas = (pares) => pares.map(([k, v]) => `<tr><th>${esc(k)}</th><td>${esc(v)}</td></tr>`).join("");
  const lat = Object.entries(r.latencias || {}).map(([e, v]) => `<tr><th>${esc(e)}</th><td>${v.p50.toFixed(1)}</td><td>${v.p95.toFixed(1)}</td></tr>`).join("");
  el.innerHTML = `<div class="tarjeta"><h1 id="t-p5">Resumen de la sesión</h1>
    <div class="dos-col"><div><h2>Acierto del sistema</h2><table class="simple">${filas([
      ["Manos jugadas", r.manos], ["Eventos auditados", a.n ?? 0], ["Aciertos", `${a.aciertos ?? 0} de ${a.n ?? 0}`],
      ["Precisión", a.precision != null ? `${Math.round(a.precision * 100)} %` : "sin datos"],
      ["Brier", a.brier != null ? a.brier.toFixed(3) : "sin datos"]])}</table>
      <p class="nota-honesta">Con pocas manos los intervalos son anchos: es lo honesto.</p></div>
    <div><h2>¿Quién lee mejor, la IA o el rival?</h2><table class="simple">${filas([
      ["Casos", m.n ?? 0], ["Rival acierta", m.humano_aciertos ?? 0], ["IA acierta", m.sistema_aciertos ?? 0],
      ["McNemar (p)", m.mcnemar_p != null ? m.mcnemar_p.toFixed(3) : "sin discordantes"]])}</table></div></div>
    <h2>Latencias por etapa (ms)</h2><table class="simple"><tr><th>Etapa</th><th>p50</th><th>p95</th></tr>${lat || "<tr><td colspan=3>sin datos</td></tr>"}</table>
    <p>Confirmaciones n-best: ${r.confirmaciones ?? 0} · Deshacer: ${r.deshacer ?? 0}</p>
    <p><button class="primario" id="b-inf">Abrir informe HTML</button> <button id="b-perf">Ver perfiles</button>
      <button id="b-borrar">Borrar mis datos</button> <button id="b-salir">Salir</button></p>
    <p id="msg-borrado" role="status" class="nota-honesta"></p></div>`;
  el.querySelector("#b-inf").addEventListener("click", () => window.open("/api/informe", "_blank"));
  el.querySelector("#b-perf").addEventListener("click", () => enviar({ type: "click", action: "ver_perfil" }));
  el.querySelector("#b-borrar").addEventListener("click", () => {
    enviar({ type: "click", action: "borrar_todo" });
    el.querySelector("#msg-borrado").textContent = "✔ Registros de la sesión y perfiles de esta sesión borrados.";
  });
  el.querySelector("#b-salir").addEventListener("click", () => enviar({ type: "click", action: "salir" }));
}
