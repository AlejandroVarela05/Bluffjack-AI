// Aquí monto la pantalla P3, que es la confirmación de carta con las 2 o 3 candidatas (n-best). Cuando el reconocedor
// duda de una carta, ya sea por confianza baja, carta repetida o alternativas muy parecidas, enseño las candidatas
// como imágenes grandes. Se elige con las teclas 1, 2 o 3, con un clic o diciendo "uno", "dos" o "tres", y "otra" o
// Esc cancela y se vuelve a pedir la carta.
//
// Lo hago así porque equivocarse con una carta corrompe el estado del juego, que es un coste alto del error, y por
// eso la política es preguntar en vez de adivinar, como es la prevención de errores (Nielsen 5). Además, elegir
// viendo la carta es más rápido y menos ambiguo que leer texto.
import { cartaHTML, hablada } from "../cards.js";
import { esc } from "../store.js";
import { enviar } from "../ws.js";

export function mostrarConfirmacion(el, m) {
  el.innerHTML = `<div class="tarjeta"><h1 id="t-p3">¿Qué carta es?</h1>
    <p class="nota-honesta">${esc(m.motivo === "carta repetida" ? "Esa carta ya está en la mesa." : "No lo he oído con seguridad.")} Elige una (1, 2 o 3) — «otra» o Esc para repetir.</p>
    <div class="candidatas">${m.candidatas.map((c, i) => `<div class="candidata"><button data-i="${i + 1}" aria-label="Opción ${i + 1}: ${hablada(c)}" style="background:none;border:none">
      ${cartaHTML(c, { grande: true })}</button><div><kbd>${i + 1}</kbd> ${hablada(c)}</div></div>`).join("")}</div>
    <p style="text-align:center"><button id="b-otra">Otra (O / Esc)</button></p></div>`;
  el.querySelectorAll("button[data-i]").forEach((b) => b.addEventListener("click", () => enviar({ type: "confirm", choice: Number(b.dataset.i) })));
  el.querySelector("#b-otra").addEventListener("click", () => enviar({ type: "confirm", choice: 0 }));
  el.hidden = false;
  el.querySelector("button")?.focus();
}
