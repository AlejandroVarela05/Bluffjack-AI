// Aquí dibujo el radar de estilo de juego, en SVG, de la pantalla P6. Es un radar de cinco ejes, que son agresividad,
// farol, expresividad, control y rapidez, de 0 a 100. Lo hago así porque hace visible el modelado del usuario. Es una
// descripción de estilo de juego y no un diagnóstico de la persona, y lo pinto con SVG a mano para no depender de
// ninguna librería externa.
const EJES = [["agresividad", "Agresividad"], ["farol", "Farol"], ["expresividad", "Expresividad"], ["control", "Control"], ["rapidez", "Rapidez"]];

export function radarSVG(valores) {
  const cx = 140, cy = 140, r = 100, n = EJES.length;
  const punto = (i, v) => { const a = (-Math.PI / 2) + (2 * Math.PI * i) / n; return [cx + Math.cos(a) * r * v, cy + Math.sin(a) * r * v]; };
  const rejilla = [0.25, 0.5, 0.75, 1].map((k) =>
    `<polygon points="${EJES.map((_, i) => punto(i, k).join(",")).join(" ")}" fill="none" stroke="var(--borde)"/>`).join("");
  const ejes = EJES.map(([clave, etiqueta], i) => {
    const [x, y] = punto(i, 1.17);
    return `<line x1="${cx}" y1="${cy}" x2="${punto(i, 1)[0]}" y2="${punto(i, 1)[1]}" stroke="var(--borde)"/>
      <text x="${x}" y="${y}" text-anchor="middle" font-size="12" fill="var(--texto)">${etiqueta} ${Math.round(valores[clave] ?? 0)}</text>`;
  }).join("");
  const area = EJES.map(([clave], i) => punto(i, Math.min(1, Math.max(0, (valores[clave] ?? 0) / 100))).join(",")).join(" ");
  return `<svg class="radar" viewBox="0 0 280 280" role="img" aria-label="Radar de estilo de juego">
    ${rejilla}${ejes}<polygon points="${area}" fill="rgba(86,180,233,.35)" stroke="var(--info)" stroke-width="2"/></svg>`;
}
