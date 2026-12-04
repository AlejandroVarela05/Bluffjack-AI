// Aquí dibujo la cápsula de cada jugador, con el vídeo, el anillo del pulso, las barras con incertidumbre y los chips
// de señales. Creo el esqueleto de cada cápsula una sola vez y luego actualizo sus partes con dos funciones. La
// primera es actualizarPod, que recibe el "state" con el nombre, el nivel y las fichas, y la segunda es
// actualizarSenales, que recibe el mensaje "signals" a 10 Hz con la activación, el índice de farol, el pulso y los
// chips.
//
// Lo hago así, y destaco la parte de honestidad que más me importa. Nunca pinto "% Miente", y la barra de farol
// muestra la probabilidad del modelo junto a su acierto real con ese jugador, con algo como "acierta 7 de 11, 40 a 80
// %", y con menos de 5 eventos aparece un "Calibrando (n = 3)" en gris. La barra de activación lleva una banda de
// incertidumbre, de modo que con poca calidad la banda crece y el usuario lo ve. El anillo late al ritmo del pulso
// estimado, con una duración de la animación de 60 entre el pulso, y se pone gris y discontinuo si la señal es débil,
// mientras que el valor antiguo aparece tachado en gris. Por último, hay como máximo dos índices y cuatro chips por
// jugador, por el diseño minimalista, y el detalle va en un panel plegable.
import { esc } from "./store.js";

const FORMAS = { ok: "●", aviso: "◆", alerta: "▲" };
const ultimos = { 1: [], 2: [] };      // traza de pulso reciente por asiento

export function iniciarPods() {
  for (const seat of [1, 2]) {
    document.getElementById(`pod-${seat}`).innerHTML = `
      <h2><span class="nombre">Jugador ${seat}</span><span class="fichas"></span></h2>
      <div class="nivel"></div>
      <div class="video-redondo"><img alt="Vídeo en directo del jugador ${seat}" src="/video/${seat}"><div class="anillo debil"></div></div>
      <div class="pulso-valor">Pulso: sin señal</div>
      <svg class="traza" viewBox="0 0 100 26" preserveAspectRatio="none" aria-hidden="true"><polyline fill="none" stroke="var(--info)" stroke-width="1.5" points=""/></svg>
      <div class="indice" data-i="activacion"><div class="titulo"><span>Activación (± duda)</span><b class="v">–</b></div>
        <div class="barra"><div class="banda"></div><div class="valor"></div></div></div>
      <div class="indice" data-i="farol"><div class="titulo"><span>Índice de farol</span><b class="v">–</b></div>
        <div class="barra gris"><div class="valor"></div></div><div class="nota-honesta acierto">Calibrando (n = 0)</div></div>
      <div class="chips"></div>
      <details class="detalle"><summary>Detalle numérico</summary><div class="det"></div></details>`;
  }
}

export function actualizarPod(seat, j, esTurno) {
  const pod = document.getElementById(`pod-${seat}`);
  pod.querySelector(".nombre").textContent = j.nombre;
  pod.querySelector(".fichas").textContent = `${j.fichas} fichas`;
  const nivel = j.nivel + (j.nivel_observado ? ` · observado: ${j.nivel_observado}` : "");
  pod.querySelector(".nivel").textContent = `Nivel ${nivel}`;
  pod.classList.toggle("turno", esTurno);
}

export function actualizarSenales(seat, d) {
  const pod = document.getElementById(`pod-${seat}`);
  if (!d) return;
  if (d.sin_biometria) {
    pod.querySelector(".chips").innerHTML = `<span class="chip confirmado">Sin análisis biométrico (a petición)</span>`;
    pod.querySelector(".anillo").className = "anillo debil";
    return;
  }
    // Aquí va el pulso, con un anillo que late a su ritmo, gris si es débil y tachado si es antiguo.
  const p = d.pulso || {};
  const anillo = pod.querySelector(".anillo");
  const fiable = p.hr > 0 && d.calidad?.pulso >= 0.5 && d.disponible?.pulso !== false;
  anillo.className = "anillo" + (fiable ? "" : " debil");
  if (fiable) anillo.style.setProperty("--duracion-pulso", `${60 / p.hr}s`);
  const pv = pod.querySelector(".pulso-valor");
  pv.textContent = p.hr > 0 ? `Pulso ${Math.round(p.hr)}${fiable ? "" : " · señal débil"}` : "Pulso: sin señal";
  pv.classList.toggle("viejo", !!p.viejo && p.hr > 0);
  if (p.hr > 0) {
    ultimos[seat].push(p.hr); if (ultimos[seat].length > 60) ultimos[seat].shift();
    const xs = ultimos[seat], mn = Math.min(...xs), mx = Math.max(...xs, mn + 1);
    pod.querySelector("polyline").setAttribute("points", xs.map((v, i) => `${(i / 59) * 100},${24 - ((v - mn) / (mx - mn)) * 22}`).join(" "));
  }
    // Aquí va la activación con su banda de incertidumbre.
  const a = pod.querySelector('[data-i="activacion"]');
  a.querySelector(".v").textContent = Math.round(d.activacion);
  a.querySelector(".valor").style.width = `${d.activacion}%`;
  const banda = a.querySelector(".banda"), mitad = d.incertidumbre * 50;
  banda.style.left = `${Math.max(0, d.activacion - mitad)}%`;
  banda.style.width = `${Math.min(100, d.activacion + mitad) - Math.max(0, d.activacion - mitad)}%`;
    // Aquí va el índice de farol, siempre acompañado de su acierto real y del número de manos en que se basa.
  const f = pod.querySelector('[data-i="farol"]');
  const fa = d.farol || {};
  const barra = f.querySelector(".barra");
  if (fa.calibrando || fa.p_ultima == null) {
    barra.classList.add("gris"); f.querySelector(".valor").style.width = "0%";
    f.querySelector(".v").textContent = "–";
    f.querySelector(".acierto").textContent = `Calibrando (n = ${fa.n_eventos ?? 0})`;
  } else {
    barra.classList.remove("gris");
    f.querySelector(".valor").style.width = `${Math.round(fa.p_ultima * 100)}%`;
    f.querySelector(".v").textContent = `${Math.round(fa.p_ultima * 100)} %`;
    f.querySelector(".acierto").textContent = fa.n > 0
      ? `acierta ${fa.aciertos} de ${fa.n}${fa.ic ? ` (${Math.round(fa.ic[0] * 100)}–${Math.round(fa.ic[1] * 100)} %)` : ""} · se parece a sus faroles anteriores`
      : "aún sin aciertos medidos · se parece a sus faroles anteriores";
  }
    // Aquí van los chips, como máximo cuatro, con forma, que es círculo, rombo o triángulo, además de color.
  pod.querySelector(".chips").innerHTML = (d.chips || []).slice(0, 4)
    .map((c) => `<span class="chip ${esc(c.estado)}">${FORMAS[c.forma] || "●"} ${esc(c.nombre)}</span>`).join("");
    // Aquí va el detalle numérico plegable.
  const calidades = Object.entries(d.calidad || {}).map(([k, v]) => `${k}: ${v}`).join(" · ");
  pod.querySelector(".det").innerHTML = `Calidad → ${esc(calidades)}<br>Incertidumbre ${d.incertidumbre}`
    + (d.incongruencia ? "<br>▲ Aviso de incongruencia (experimental)" : "");
}
