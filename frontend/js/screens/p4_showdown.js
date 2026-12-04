// Aquí monto la pantalla P4, con el showdown y la revisión de la mano. Volteo las cartas ocultas, ilumino la mano
// ganadora y enseño la auditoría, que por cada decisión etiquetada dice qué sospechaba el sistema, qué era de verdad
// y si acertó, con las tres señales que más pesaron. Debajo pongo el marcador "¿quién lee mejor, la IA o el rival?" y
// los botones para seguir.
//
// Lo hago así porque es la parte interesante del sistema y la que quiero vender, que es un sistema multimodal que se
// equivoca, lo sabe, lo dice y aprende. Cada mano termina con una verdad objetiva, que son las cartas, y la interfaz
// enseña esa incertidumbre en lugar de esconderla. Además, convierte el sistema en un entrenador de autocontrol, con
// el mensaje "lo que dejaste ver". Y nunca dice "miente", sino "se parece a sus faroles anteriores".
import { cartaHTML, cartaVolteable, corta } from "../cards.js";
import { esc } from "../store.js";
import { enviar } from "../ws.js";

const NOMBRE_ACCION = { apostar: "apostó", subir: "subió", pasar: "pasó", igualar: "igualó", plantarse: "se plantó", carta: "enseñó una carta" };

export function mostrarShowdown(el, estado, veredicto) {
  const ganadores = estado.ganadores;
  const j = (s) => estado.jugadores[String(s)];
  const titulo = ganadores.length > 1 ? "Empate: el bote se reparte" : `Gana ${j(ganadores[0]).nombre}`;
    // La carta oculta se voltea en 3D, ya que empieza boca abajo y gira, mientras que las visibles ya estaban boca
  // arriba en la mesa.
  const bloque = (s) => `<div class="tarjeta ${ganadores.includes(s) ? "ganador-brillo" : ""}"><h2>${esc(j(s).nombre)}
    ${estado.sumas_finales?.[s] ? `· ${estado.sumas_finales[s]}` : ""}</h2>
    <div style="display:flex;gap:6px;flex-wrap:wrap">${j(s).oculta_revelada ? cartaVolteable(j(s).oculta_revelada, { volteada: false }) : ""}
    ${j(s).visibles.map((c) => cartaHTML(c)).join("")}</div></div>`;
  let filas = "";
  for (const e of veredicto?.eventos || []) {
    const sospecha = e.p == null ? "sin predicción" : `sospechaba ${Math.round(e.p * 100)} % de acción engañosa`;
    const verdad = e.etiqueta === 1 ? "fue engañosa" : "fue honesta";
    const res = e.acierto == null ? "" : e.acierto ? `<span class="acierto">✔ acertó</span>` : `<span class="fallo">✘ se equivocó</span>`;
    const top = (e.top3 || []).map((t) => `${esc(t.nombre)} ${t.signo}`).join(", ");
    filas += `<div class="fila"><b>${esc(j(e.seat).nombre)}</b> ${NOMBRE_ACCION[e.accion] || e.accion} (suma real ${e.suma_real}): ${sospecha} → ${verdad} ${res}
      ${top ? `<div class="nota-honesta">Pesó: ${top}</div>` : ""}</div>`;
  }
  const m = veredicto?.marcador;
  const marcador = m && m.n > 0 ? `<p class="nota-honesta">¿Quién lee mejor? Rival ${m.humano_aciertos}/${m.n} · IA ${m.sistema_aciertos}/${m.n}` +
    (m.mcnemar_p != null ? ` (McNemar p = ${m.mcnemar_p.toFixed(2)})` : "") + `</p>` : "";
  el.innerHTML = `<div class="tarjeta" style="max-width:1000px"><h1 id="t-p4">${esc(titulo)}</h1>
    <div class="dos-col">${bloque(1)}${bloque(2)}</div>
    <h2>Lo que dejaste ver</h2><div class="veredicto">${filas || "<p class='nota-honesta'>Nadie enseñó su carta oculta: esta mano no se etiqueta.</p>"}</div>${marcador}
    <p><button class="primario" id="b-sig">Siguiente mano (Espacio)</button> <button id="b-fin">Terminar sesión</button>
      <button id="b-perfil">Ver perfiles</button></p></div>`;
  el.querySelector("#b-sig").addEventListener("click", () => enviar({ type: "click", action: "siguiente" }));
  el.querySelector("#b-fin").addEventListener("click", () => enviar({ type: "click", action: "terminar" }));
  el.querySelector("#b-perfil").addEventListener("click", () => enviar({ type: "click", action: "ver_perfil" }));
  el.hidden = false;
    // Un instante después de pintar, giro las cartas ocultas, para que la transición CSS de 400 ms se vea de verdad.
  setTimeout(() => el.querySelectorAll(".carta-3d").forEach((c) => c.classList.add("volteada")), 120);
}
export { corta };
