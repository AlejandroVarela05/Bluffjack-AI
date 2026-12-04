// Aquí tengo el modo rayos X, que se activa con la tecla X. Pido al servidor que dibuje encima del vídeo la malla
// facial, el esqueleto de las manos, las regiones del pulso, la franja del cuello, la zona del bote y la trayectoria
// del último empuje. Lo hago en el servidor, y el navegador solo manda "xray", porque el vídeo MJPEG sale ya
// compuesto desde memoria. Así el navegador sigue sin tocar nada de la lógica y la demo enseña lo que mide de verdad
// el sistema, que es transparencia.
import { enviar } from "./ws.js";
let activo = false;
export function alternarRayosX() {
  activo = !activo;
  enviar({ type: "click", action: "xray" });
  document.body.dataset.xray = activo ? "1" : "0";
}
