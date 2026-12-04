// Aquí me ocupo de la accesibilidad, con la escala de letra, el alto contraste, la baraja de cuatro colores, el
// movimiento reducido y el volumen. Ofrezco un pequeño panel, con el botón "Aa", que cambia variables CSS en el
// elemento html y recuerda la elección en el navegador con try/catch, de modo que si no hay almacenamiento
// simplemente no se recuerda. Lo hago así porque la accesibilidad se diseña desde el principio. Si alguien no puede
// hablar o no quiere, todo tiene teclado. Para el daltonismo uso la paleta Okabe-Ito, formas y la baraja de cuatro
// colores. Para la baja visión hay una escala del 100 al 200 %, alto contraste y cartas grandes. Y para la sordera o
// el ruido hay subtítulos de todo lo que dice el narrador y el tono se puede sustituir por un destello.
//
// Dejo sin hacer, de forma consciente, el control solo por mirada, un modo para acromatopsia completa, la lengua de
// signos y la descripción completa de la mesa para lector de pantalla, aunque los subtítulos sí van en una región
// ARIA.
import { guardar, leer } from "./store.js";
import { fijarVolumen, obtenerVolumen } from "./sounds.js";

const raiz = document.documentElement;
const ajustes = { escala: 1, altoContraste: false, cuatroColores: false, movimientoReducido: false, ...leer("a11y", {}) };

function aplicar() {
  raiz.style.setProperty("--escala", ajustes.escala);
  raiz.dataset.altoContraste = ajustes.altoContraste ? "1" : "0";
  raiz.dataset.cuatroColores = ajustes.cuatroColores ? "1" : "0";
  raiz.dataset.movimientoReducido = ajustes.movimientoReducido ? "1" : "0";
  guardar("a11y", ajustes);
}

export function iniciarA11y() {
  aplicar();
  const dlg = document.getElementById("panel-a11y");
  dlg.innerHTML = `<h2 id="t-a11y">Accesibilidad</h2>
    <label class="campo">Tamaño de letra: <output id="o-escala">${Math.round(ajustes.escala * 100)} %</output>
      <input type="range" id="r-escala" min="1" max="2" step="0.25" value="${ajustes.escala}"></label>
    <label><input type="checkbox" id="c-contraste" ${ajustes.altoContraste ? "checked" : ""}> Alto contraste</label><br>
    <label><input type="checkbox" id="c-cuatro" ${ajustes.cuatroColores ? "checked" : ""}> Baraja de cuatro colores</label><br>
    <label><input type="checkbox" id="c-mov" ${ajustes.movimientoReducido ? "checked" : ""}> Movimiento reducido</label>
    <label class="campo">Volumen de los efectos: <input type="range" id="r-vol" min="0" max="1" step="0.1" value="${obtenerVolumen()}"></label>
    <p><button id="b-cerrar-a11y" class="primario">Cerrar</button></p>`;
  document.getElementById("btn-a11y").addEventListener("click", () => dlg.showModal());
  document.getElementById("b-cerrar-a11y").addEventListener("click", () => dlg.close());
  const enlazar = (id, clave, tipo) => document.getElementById(id).addEventListener("input", (e) => {
    ajustes[clave] = tipo === "num" ? Number(e.target.value) : e.target.checked;
    if (clave === "escala") document.getElementById("o-escala").textContent = `${Math.round(ajustes.escala * 100)} %`;
    aplicar();
  });
  enlazar("r-escala", "escala", "num"); enlazar("c-contraste", "altoContraste"); enlazar("c-cuatro", "cuatroColores");
  enlazar("c-mov", "movimientoReducido");
  document.getElementById("r-vol").addEventListener("input", (e) => fijarVolumen(Number(e.target.value)));
}

export function alternarProyector() {
  raiz.dataset.proyector = raiz.dataset.proyector === "1" ? "0" : "1";     // modo proyector, que se activa con la tecla P
}
