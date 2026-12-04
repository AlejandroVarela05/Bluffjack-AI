// Aquí monto la pantalla P0, que es la portada, el consentimiento y la entrada de los dos jugadores. Muestro el logo
// y, para cada asiento, pido el nombre, o alias, el nivel, que puede ser novato, intermedio o experto, la casilla
// "recuérdame" y la opción "jugar sin análisis biométrico". Antes de empezar enseño el aviso obligatorio.
//
// Lo hago así por ética y por el marco legal, de la sección 11. El sistema infiere intenciones a partir de datos
// biométricos, así que se trata como un sistema de reconocimiento de emociones de pleno derecho, con aviso previo
// (art. 50.3 del Reglamento de IA), consentimiento explícito y revocable y procesado local. El narrador es una IA que
// habla con personas (art. 50.1), y lo dice. La exclusión es voluntaria y por asiento, de modo que quien no quiera
// ser analizado juega igual y su asiento no publica ni registra ningún rasgo. Por último, el perfil se identifica por
// el nombre, nunca por la cara, y solo se guarda si se marca "recuérdame".
import { esc } from "../store.js";
import { enviar } from "../ws.js";

const NIVELES = [["novato", "Novato — enseño lo que siento"], ["intermedio", "Intermedio — conozco las señales clásicas"],
  ["experto", "Experto — no doy señales"]];

function formAsiento(n) {
  return `<fieldset class="tarjeta" id="f-${n}"><legend>Jugador ${n}</legend>
    <label class="campo">Nombre o alias <input type="text" id="nombre-${n}" maxlength="32" autocomplete="off" placeholder="Jugador ${n}"></label>
    <label class="campo">Nivel <select id="nivel-${n}">${NIVELES.map(([v, t]) => `<option value="${v}">${t}</option>`).join("")}</select></label>
    <label><input type="checkbox" id="recordar-${n}"> Recuérdame (guardar mi perfil en este ordenador)</label><br>
    <label><input type="checkbox" id="sinbio-${n}"> Jugar sin análisis biométrico</label>
    <p><button class="primario" id="aceptar-${n}">Acepto y me siento</button> <span id="estado-${n}" class="nota-honesta" role="status"></span></p>
  </fieldset>`;
}

export function montarP0(el) {
  el.innerHTML = `<div class="logo" id="t-p0">♠ BluffJack-AI ♥</div>
    <p style="text-align:center">Un crupier virtual que retransmite la mesa y te enseña las señales que dejas escapar.</p>
    <div class="aviso-legal tarjeta">
      <b>Antes de jugar, léelo (aviso previo):</b>
      <ul>
        <li>Este sistema <b>analiza tu cara, tus manos y tu voz</b> para estimar señales (pulso relativo, parpadeo, gestos, tono de voz). Es
          un sistema de <b>reconocimiento de emociones/intenciones</b>: puede equivocarse y <b>no detecta mentiras</b>.</li>
        <li>Todo se procesa <b>en este portátil</b>. <b>No se guarda vídeo ni audio</b>: solo números de las señales, y solo si juegas.</li>
        <li>El narrador es una <b>voz sintética (IA)</b>, no una persona.</li>
        <li>Se juega con <b>fichas, nunca con dinero</b>. Puedes parar cuando quieras y <b>borrar tus datos</b> al terminar.</li>
        <li>Si prefieres no ser analizado, marca <i>Jugar sin análisis biométrico</i>: el juego funciona igual.</li>
        <li>Debes ser mayor de edad para participar.</li>
      </ul></div>
    <div class="dos-col">${formAsiento(1)}${formAsiento(2)}</div>
    <p style="text-align:center" class="nota-honesta">Pulsa «Acepto» en cada asiento. Cuando los dos hayan aceptado empieza la calibración.</p>`;
  for (const n of [1, 2]) {
    document.getElementById(`aceptar-${n}`).addEventListener("click", () => {
      const nombre = document.getElementById(`nombre-${n}`).value;
      enviar({ type: "seat_setup", seat: n, nombre, nivel: document.getElementById(`nivel-${n}`).value,
        recordar: document.getElementById(`recordar-${n}`).checked, sin_biometria: document.getElementById(`sinbio-${n}`).checked });
      document.getElementById(`estado-${n}`).textContent = "✔ Listo";
      document.getElementById(`aceptar-${n}`).disabled = true;
    });
  }
}

/** Si el sistema ya conoce a un jugador, lo saluda con algo como "Hola, Alejandro, 47 manos jugadas". */
export function saludar(perfil) {
  const e = document.getElementById(`estado-${perfil.seat}`);
  if (!e) return;
  e.textContent = `✔ Hola, ${perfil.nombre}: ${perfil.manos} manos jugadas` +
    (perfil.nivel_observado ? ` · nivel observado ${perfil.nivel_observado}` : "") + " (calibración corta)";
}
export { esc };
