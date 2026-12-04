// Aquí monto la pantalla P6, que es el perfil del jugador y una novedad de la v2. Enseño el radar de estilo, el nivel
// declarado frente al observado, cuántas veces ha acertado el sistema con esa persona y un botón "borrar mi perfil".
// Lo hago así porque hace visible el modelado del usuario y le da el control, ya que el jugador ve lo que el sistema
// ha aprendido de él y puede eliminarlo.
import { radarSVG } from "../profile.js";
import { esc } from "../store.js";
import { enviar } from "../ws.js";

export function mostrarPerfiles(el, perfiles) {
  const bloque = (p) => !p ? "" : `<div class="tarjeta"><h2>${esc(p.nombre)}</h2>
    ${radarSVG(p.radar)}
    <p>Nivel declarado: <b>${esc(p.nivel_declarado)}</b> · observado: <b>${esc(p.nivel_observado || "aún no (faltan eventos)")}</b></p>
    <p>Manos: ${p.manos} · El sistema ha acertado ${p.aciertos} de ${p.n}
      ${p.ic ? `(${Math.round(p.ic[0] * 100)}–${Math.round(p.ic[1] * 100)} %)` : ""}</p>
    <p class="nota-honesta">${p.recordado ? "Tu perfil se guardará en este ordenador." : "Jugador temporal: no se guarda nada."}</p>
    <button data-seat="${p.seat}">Borrar mi perfil</button></div>`;
  el.innerHTML = `<div class="tarjeta" style="max-width:1000px"><h1 id="t-p6">Perfiles de jugador</h1>
    <p class="nota-honesta">Es una descripción de ESTILO DE JUEGO, no un diagnóstico de la persona.</p>
    <div class="dos-col">${bloque(perfiles[1])}${bloque(perfiles[2])}</div>
    <p><button class="primario" id="b-cerrar-perfil">Cerrar</button></p></div>`;
  el.dataset.cerradoPorUsuario = "";
  el.querySelector("#b-cerrar-perfil").addEventListener("click", () => { el.hidden = true; el.dataset.cerradoPorUsuario = "1"; });
  el.querySelectorAll("button[data-seat]").forEach((b) => b.addEventListener("click", () => {
    enviar({ type: "click", action: "borrar_perfil", seat: Number(b.dataset.seat) });
    b.textContent = "✔ Perfil borrado"; b.disabled = true;
  }));
  el.hidden = false;
  el.querySelector("#b-cerrar-perfil").focus();
}
