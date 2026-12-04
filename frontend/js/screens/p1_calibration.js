// Aquí monto la pantalla P1, que es la calibración guiada de los dos asientos. Enseño el vídeo de cada jugador con
// una silueta guía, de cara, cuello y manos, semáforos animados, de luz, cara, manos, cuello, pulso y micrófono, un
// corazón que late cuando el pulso es estable, la frase para leer y un progreso de 30 s, o de 15 s si el jugador ya
// es conocido. Los consejos son accionables, como "acércate" o "más luz".
//
// Lo hago así porque la línea base de cada persona es lo que hace comparables sus señales, con las z robustas, y una
// colocación guiada mejora la calidad desde el principio (Nielsen 9, ayudar a recuperarse de errores). Si un asiento
// no se calibra, se ofrece reintentar o jugar sin biometría, y nunca se bloquea el juego.
import { S } from "../store.js";
import { enviar } from "../ws.js";

// Es lo que se le dice a cada persona en cada paso, en grande y sin jerga. El servidor manda el paso, los segundos
// que le quedan y, en el de la frase, a quién le toca leer, ya que se lee por turnos, primero el jugador 1 y luego el
// 2.
const FRASE = "El zorro marrón salta sobre el perro dormido.";
const SEMAFOROS = [["cara", "Cara"], ["manos", "Manos"], ["cuello", "Cuello"], ["pulso", "Pulso"]];
const PASOS = {
  colocacion: { titulo: "Colocaos en el círculo", detalle: "Que se vean bien la cara, el cuello y las manos de los dos. Sentaos cómodos.", quien: "los dos" },
  reposo: { titulo: "Quedaos quietos", detalle: "Mirad a la mesa, sin hablar y sin moveros. Es para conoceros en reposo.", quien: "los dos" },
  empuje: { titulo: "Empujad las fichas al bote", detalle: "Cada uno 3 veces, despacio, hacia el bote (centro de la mesa).", quien: "los dos" },
};

export function montarP1(el) {
  const asiento = (n) => `<div class="tarjeta" id="cal-tarjeta-${n}"><h2>Jugador ${n}</h2>
    <div class="video-redondo" style="width:190px;height:190px"><img alt="Vídeo del jugador ${n}" src="/video/${n}"><div class="anillo debil"></div></div>
    <div class="cal-estado" id="cal-estado-${n}"></div>
    <div class="semaforos" id="sem-${n}"></div><div class="pulso-valor" id="cal-pulso-${n}">♡ buscando pulso…</div></div>`;
  el.innerHTML = `<h1 id="t-p1">Calibración</h1>
    <div class="cal-guia" role="status" aria-live="polite">
      <div class="cal-paso" id="cal-paso">Paso 1 de 4</div>
      <div class="cal-titulo" id="cal-titulo">Colocaos en el círculo</div>
      <div class="cal-detalle" id="cal-detalle">Que se vean bien la cara, el cuello y las manos de los dos.</div>
      <div class="cal-frase" id="cal-frase" hidden>«${FRASE}»</div>
      <div class="cal-reloj" id="cal-reloj"></div>
    </div>
    <div class="progreso grande"><div id="barra-cal" style="width:0%"></div></div>
    <div class="dos-col">${asiento(1)}${asiento(2)}</div>
    <div class="tarjeta cal-botones">
      <button id="b-saltar" class="primario">Saltar / listo (Espacio)</button>
      <button id="b-reintentar">Reintentar</button>
      <button id="b-sinbio">Jugar sin biometría</button></div>`;
  document.getElementById("b-saltar").addEventListener("click", () => enviar({ type: "click", action: "calibrado" }));
  document.getElementById("b-reintentar").addEventListener("click", () => enviar({ type: "click", action: "reintentar" }));
  document.getElementById("b-sinbio").addEventListener("click", () => enviar({ type: "click", action: "sin_biometria" }));
}

export function actualizarCalibracion(m) {
  const $ = (id) => document.getElementById(id);
  $("barra-cal").style.width = `${Math.round(m.progreso * 100)}%`;
  $("cal-paso").textContent = `Paso ${m.paso || 1} de ${m.n_pasos || 4}`;
  const segs = Math.ceil(m.resto_s || 0);
  const lee = m.tramo === "frase";
  let titulo, detalle;
  if (lee) {
    const turno = m.turno_lectura || 1;
    titulo = `Jugador ${turno}: lee la frase en voz alta`;
    detalle = `Léela una vez, con calma y con voz normal. Jugador ${turno === 1 ? 2 : 1}: ahora escucha y no hables, ya te tocará.`;
  } else {
    ({ titulo, detalle } = PASOS[m.tramo] || { titulo: m.consejo || "", detalle: "" });
  }
  $("cal-titulo").textContent = titulo;
  $("cal-detalle").textContent = detalle;
  $("cal-frase").hidden = !lee;
  $("cal-reloj").textContent = segs > 0 ? `${segs} s` : "";
    // Marco la tarjeta de quien tiene que hacer algo ahora, y en la frase solo la del que lee.
  for (const n of [1, 2]) {
    const activa = !lee || m.turno_lectura === n;
    $(`cal-tarjeta-${n}`).classList.toggle("cal-activa", lee && activa);
    $(`cal-tarjeta-${n}`).classList.toggle("cal-espera", lee && !activa);
    $(`cal-estado-${n}`).textContent = lee ? (activa ? "▶ LEE AHORA" : "espera tu turno") : "";
  }
}

/** Los semáforos se alimentan de la calidad que llega en "signals", que es verde con círculo, ámbar con rombo o gris con triángulo, y siempre con texto. */
export function actualizarSemaforos(senales) {
  for (const n of [1, 2]) {
    const d = senales?.jugadores?.[String(n)];
    const cont = document.getElementById(`sem-${n}`);
    if (!cont || !d) continue;
    if (d.sin_biometria) { cont.innerHTML = `<span class="semaforo">▲ sin biometría</span>`; continue; }
    cont.innerHTML = SEMAFOROS.map(([k, t]) => {
      const q = d.calidad?.[k] ?? 0;
      const [forma, txt] = q >= 0.6 ? ["●", "bien"] : q >= 0.3 ? ["◆", "regular"] : ["▲", "mal"];
      const color = q >= 0.6 ? "var(--ok)" : q >= 0.3 ? "var(--aviso)" : "var(--gris)";
      return `<span class="semaforo"><span style="color:${color}">${forma}</span> ${t}: ${txt}</span>`;
    }).join("");
    const hr = d.pulso?.hr;
    const estable = hr > 0 && d.calidad?.pulso >= 0.6;
    document.getElementById(`cal-pulso-${n}`).textContent = estable ? `♥ ${Math.round(hr)} (estable)` : "♡ buscando pulso…";
  }
}
void S;
