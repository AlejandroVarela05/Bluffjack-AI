# Licencias de los recursos de la interfaz

Para evitar problemas de licencia y de peso, **la interfaz no usa archivos de terceros**:

- **Cartas, fichas y reverso**: dibujados por mí como SVG en `frontend/js/cards.js` y con CSS (`frontend/css/table.css`). No hay imágenes.
- **Sonidos** (carta, fichas, «te escucho»): generados en el navegador con la API de audio (osciladores y ruido) en `frontend/js/sounds.js`. No hay archivos de audio.
- **Tipografía**: la del sistema (`Segoe UI`, `system-ui`, `Roboto`). No se descarga ninguna fuente.
- **Librerías de JavaScript**: ninguna. La página usa JavaScript estándar con módulos, así que funciona sin internet y sin instalar Node.

> El documento de arquitectura proponía el «Boardgame pack» de Kenney (CC0). Lo descarté en la implementación porque con SVG propio la
> **baraja de cuatro colores** (accesibilidad) se activa con variables CSS y se evita depender de un paquete externo. Si en el futuro se
> quisieran gráficos más elaborados, el pack de Kenney es CC0 y se podría añadir en esta carpeta con su licencia.
