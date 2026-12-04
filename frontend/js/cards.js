// Aquí dibujo las cartas como SVG, sin usar archivos de imagen de terceros. Creo el HTML de cada carta a partir de su
// código, por ejemplo "QS" o "10H", el reverso con el logo de BluffJack y el texto hablado de una carta para el
// lector de pantalla. Lo hago con SVG y variables CSS porque así la baraja de cuatro colores, que es una opción de
// accesibilidad, se activa cambiando solo variables, sin volver a generar nada, y porque cada palo lleva siempre su
// símbolo además del color, de modo que nunca dependo solo del color.

const SIMBOLO = { S: "♠", H: "♥", D: "♦", C: "♣" };
const NOMBRE_VALOR = { A: "as", 2: "dos", 3: "tres", 4: "cuatro", 5: "cinco", 6: "seis", 7: "siete", 8: "ocho", 9: "nueve",
  10: "diez", J: "sota", Q: "reina", K: "rey" };
const NOMBRE_PALO = { S: "picas", H: "corazones", D: "diamantes", C: "tréboles" };

export function partes(codigo) { return { valor: codigo.slice(0, -1), palo: codigo.slice(-1) }; }
export function hablada(codigo) { const { valor, palo } = partes(codigo); return `${NOMBRE_VALOR[valor]} de ${NOMBRE_PALO[palo]}`; }
export function corta(codigo) { const { valor, palo } = partes(codigo); return `${valor}${SIMBOLO[palo]}`; }

/** Devuelvo el HTML de una carta boca arriba. */
export function cartaHTML(codigo, { grande = false, clase = "" } = {}) {
  const { valor, palo } = partes(codigo);
  const color = `var(--palo-${palo.toLowerCase()})`;
  return `<svg class="carta ${grande ? "grande" : ""} ${clase}" viewBox="0 0 64 90" role="img" aria-label="${hablada(codigo)}" data-carta="${codigo}">
    <rect x="1" y="1" width="62" height="88" rx="7" fill="#fbfaf5" stroke="#2b2b2b"/>
    <text x="7" y="19" font-size="16" font-weight="700" fill="${color}">${valor}</text>
    <text x="7" y="35" font-size="16" fill="${color}">${SIMBOLO[palo]}</text>
    <text x="32" y="62" font-size="32" text-anchor="middle" fill="${color}">${SIMBOLO[palo]}</text>
    <text x="57" y="84" font-size="12" text-anchor="end" fill="${color}" transform="rotate(180 57 84)">${valor}</text>
  </svg>`;
}

/** Devuelvo el reverso de carta, con la BJ de BluffJack. */
export function reversoHTML({ grande = false, clase = "" } = {}) {
  return `<svg class="carta ${grande ? "grande" : ""} ${clase}" viewBox="0 0 64 90" role="img" aria-label="carta boca abajo">
    <rect x="1" y="1" width="62" height="88" rx="7" fill="#25507a" stroke="#0e2a44"/>
    <rect x="6" y="6" width="52" height="78" rx="4" fill="none" stroke="#9ec5e8" stroke-dasharray="3 3"/>
    <text x="32" y="53" font-size="20" font-weight="800" text-anchor="middle" fill="#cfe4f6">BJ</text>
  </svg>`;
}

/** Devuelvo una carta que se voltea en 3D de reverso a anverso, y la usa el showdown. */
export function cartaVolteable(codigo, { grande = false, volteada = false } = {}) {
  return `<div class="carta-3d ${grande ? "grande" : ""} ${volteada ? "volteada" : ""}"><div class="giro">
    <div class="cara">${reversoHTML({ grande })}</div><div class="cara frente">${cartaHTML(codigo, { grande })}</div></div></div>`;
}
