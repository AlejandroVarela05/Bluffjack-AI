// Aquí dibujo la mesa a partir del "state" que manda el servidor. Pongo el número de mano y el bote en la barra
// superior, las cartas de cada jugador, con las visibles y la oculta boca abajo, el mazo, las pilas de fichas del
// bote y la probabilidad de pasarse de cada jugador. Lo hago así porque es una función pura del estado, de modo que
// dado un estado siempre dibuja lo mismo. Para animar solo lo nuevo comparo con el estado anterior y añado la clase
// "entra" únicamente a las cartas que antes no estaban, y así no se repite la animación de las cartas que ya había.
// La carta recién enseñada se resalta.
import { cartaHTML, reversoHTML } from "./cards.js";
import { pilasHTML } from "./chips.js";
import { S } from "./store.js";

export function pintarMesa(estado, previo) {
  document.getElementById("n-mano").textContent = estado.mano;
  document.getElementById("n-bote").textContent = estado.bote;

    // Dibujo el mazo, con tres reversos apilados, y el bote con sus fichas.
  document.getElementById("mazo").innerHTML = reversoHTML() + reversoHTML() + reversoHTML();
  const boteAnterior = previo ? previo.bote : 0;
  document.getElementById("bote").innerHTML =
    `<div class="etiqueta">BOTE ${estado.bote}</div><div class="pila">${pilasHTML(estado.bote, boteAnterior)}</div>`;

  for (const seat of [1, 2]) {
    const j = estado.jugadores[String(seat)];
    const anterior = previo ? previo.jugadores[String(seat)] : null;
    const contenedor = document.getElementById(`mano-${seat}`);
    const ganadora = estado.ganadores.includes(seat) && ["REVISION", "AUDITORIA", "RESUMEN"].includes(estado.fase);
    contenedor.classList.toggle("ganador-brillo", ganadora);

    let html = "";
        // La carta oculta va boca abajo hasta el showdown, y después se revela, con borde azul.
    if (j.oculta_revelada) html += cartaHTML(j.oculta_revelada, { clase: "oculta-revelada entra" });
    else for (let i = 0; i < j.n_ocultas; i++) html += reversoHTML();
        // En las visibles solo animo las que no estaban antes, y la última enseñada se resalta.
    j.visibles.forEach((cod, i) => {
      const eraNueva = !anterior || !anterior.visibles.includes(cod);
      const esUltima = i === j.visibles.length - 1;
      html += cartaHTML(cod, { clase: `${eraNueva ? "entra" : ""} ${esUltima ? "reciente" : ""}` });
    });
    contenedor.innerHTML = html;

        // Pongo la probabilidad de pasarse al estilo televisión, con el recuento exacto, por ejemplo "33 de 49".
    const [malas, total] = j.pasarse_cuenta;
    document.getElementById(`prob-${seat}`).textContent =
      `${j.suma_visible} visibles · P(pasarse) ${Math.round(j.p_pasarse * 100)} % (${malas} de ${total})`;
    document.getElementById(`pod-${seat}`).classList.toggle("turno", estado.turno === seat &&
      ["APUESTAS", "APUESTAS_2", "PEDIR", "ENSEÑAR"].includes(estado.fase));
  }
    // Dibujo la barra de frases válidas ahora, que son las del jugador con el turno, siguiendo reconocer antes que
  // recordar (Nielsen 6).
  const turno = estado.turno || 1;
  const legales = (estado.acciones_legales[String(turno)] || []);
    // Primero siempre digo en qué fase estamos y qué toca hacer, que es la visibilidad del estado, y después las teclas
  // equivalentes.
  const g = estado.guia || {};
  const ahora = g.titulo ? `AHORA: ${g.titulo}. ${g.que_hacer}` : "";
  const teclas = legales.length ? `  ·  Teclado: ` + legales.map((a) => `${a.frase} (${a.tecla})`).join(" · ") : "";
  const textoAtajos = (ahora + teclas) || "Deshacer: Ctrl+Z · Ayuda: F1 · Proyector: P · Rayos X: X · Latencias: F2";
  document.getElementById("texto-atajos").textContent = textoAtajos;
}
