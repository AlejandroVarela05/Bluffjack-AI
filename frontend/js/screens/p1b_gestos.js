// Aquí monto la pantalla de comprobación de gestos, que es opcional y va justo después de la calibración. Pido cinco
// gestos uno a uno y muestro, por jugador, un ✓ grande cuando el sistema lo ha detectado. Todo el texto va en grande
// y sin jerga, para que cualquiera sepa qué hacer sin leer letra pequeña.
//
// Lo hago así porque es una comprobación rápida de que el sistema ve bien a esta persona antes de jugar, y no cambia
// la línea base ni se guarda como dato. La página no decide nada, ya que solo pinta la lista y los ✓ que manda el
// servidor, y manda "listo" para continuar.
import { enviar } from "../ws.js";

let montada = false;

export function montarGestos(el) {
  if (montada) return;
  montada = true;
  const video = (n) => `<div class="tarjeta gestos-jugador"><h2>Jugador ${n}</h2>
    <div class="video-redondo" style="width:170px;height:170px"><img alt="Vídeo del jugador ${n}" src="/video/${n}"><div class="anillo debil"></div></div>
    <div class="gestos-cuenta" id="gestos-cuenta-${n}">0 de 5</div></div>`;
  el.innerHTML = `<h1 id="t-p1b">Comprobación de gestos</h1>
    <div class="cal-guia">
      <div class="cal-titulo">Probad los gestos, con calma</div>
      <div class="cal-detalle">Hacedlos de uno en uno o a la vez, <b>exagerando un poco</b>. Cuando el sistema vea el gesto, saldrá un ✓.</div>
    </div>
    <div class="gestos-cuerpo">
      ${video(1)}
      <div class="tarjeta gestos-lista"><table class="gestos-tabla" id="gestos-tabla"></table></div>
      ${video(2)}
    </div>
    <div class="tarjeta cal-botones">
      <button id="b-gestos-seguir" class="primario">Continuar a la partida (Espacio)</button>
    </div>
    <p class="gestos-nota">Si algún gesto no sale después de intentarlo 2 o 3 veces, no pasa nada: continuad igualmente.
      Esto es solo una prueba y <b>no cambia vuestros datos</b>.</p>`;
  document.getElementById("b-gestos-seguir").addEventListener("click", () => enviar({ type: "click", action: "listo" }));
}

export function actualizarGestos(m) {
  const tabla = document.getElementById("gestos-tabla");
  if (!tabla) return;
  const hechos = m.hechos || {};
  const marca = (seat, clave) => ((hechos[String(seat)] || []).includes(clave)
    ? `<span class="gesto-ok" aria-label="detectado">✓</span>` : `<span class="gesto-no" aria-label="aún no">·</span>`);
  tabla.innerHTML = `<tr><th></th><th>Jugador 1</th><th>Jugador 2</th></tr>` + (m.gestos || []).map((g) =>
    `<tr><td class="gesto-texto">${g.texto}</td><td class="gesto-celda">${marca(1, g.clave)}</td><td class="gesto-celda">${marca(2, g.clave)}</td></tr>`).join("");
  for (const n of [1, 2]) {
    const c = document.getElementById(`gestos-cuenta-${n}`);
    if (c) c.textContent = `${(hechos[String(n)] || []).length} de ${(m.gestos || []).length}`;
  }
}
