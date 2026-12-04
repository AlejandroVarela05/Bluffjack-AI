// Aquí dibujo las pilas de fichas del bote. Convierto una cantidad, por ejemplo 60, en pilas de fichas de 100, 50 y
// 10, con un máximo por pila para que el dibujo no crezca sin límite. Las fichas nuevas se deslizan hacia el bote. Lo
// hago así porque ver crecer el bote da el ambiente de retransmisión, y porque las fichas son siempre ficticias, ya
// que el juego es sin dinero real.

const DENOMINACIONES = [100, 50, 10];
const MAX_POR_PILA = 6;

/** Devuelvo el HTML de las pilas para una cantidad, y marco como nuevas las que aparecen respecto a antes. */
export function pilasHTML(cantidad, anterior = 0) {
  let resto = cantidad;
  let salida = "";
  for (const d of DENOMINACIONES) {
    const n = Math.floor(resto / d);
    resto -= n * d;
    if (n === 0) continue;
    let fichas = "";
    for (let i = 0; i < Math.min(n, MAX_POR_PILA); i++) {
      const nueva = cantidad > anterior && i === Math.min(n, MAX_POR_PILA) - 1;
      fichas += `<div class="ficha f${d} ${nueva ? "nueva" : ""}" style="--dy:-40px"></div>`;
    }
    salida += `<div class="pila-col" title="${n} fichas de ${d}">${fichas}</div>`;
  }
  return salida || `<span class="nota-honesta">sin fichas</span>`;
}
