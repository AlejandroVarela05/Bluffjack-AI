"""Aquí genero los bocetos, o mockups, de baja fidelidad en SVG, que son v1, la idea original, y v2, la
versión final. Dibujo cada pantalla como una composición de cajas y textos descritos como datos y los escribo
en docs/mockups_v1/ y docs/mockups_v2/. Los v2 son los de la sección 8.2 del documento de arquitectura, que
son las pantallas P0 a P6, y además, en docs/mockups_v2/capturas_reales/ están las capturas de la interfaz ya
implementada.

Hay una advertencia importante. Los bocetos v1 de este script son una reconstrucción a partir de la
descripción de la idea original, con cosas como "% Miente", "% Exageración", "% Nerviosismo" y "de 71 a 84 en
5 s". La guía de entrega da por no entregado lo que el profesor no ha visto en clase, así que hay que
sustituir los archivos de mockups_v1/ por los bocetos originales que se enseñaron en clase, o conservarlos
junto a estos. Los v2 sí son los diseñados para esta versión.

Se usa con python docs/make_mockups.py.
"""

from __future__ import annotations

from html import escape
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
ANCHO, ALTO = 960, 600


def caja(x, y, w, h, texto="", relleno="#f2f4f3", borde="#555", redondeo=10, tam=13, negrita=False, color="#222", alinear="start"):
    t = ""
    if texto:
        lineas = texto.split("\n")
        tx = x + 10 if alinear == "start" else x + w / 2
        for i, l in enumerate(lineas):
            t += (f'<text x="{tx}" y="{y + 20 + i * (tam + 4)}" font-size="{tam}" fill="{color}" '
                  f'text-anchor="{alinear}" font-weight="{"700" if negrita else "400"}">{escape(l)}</text>')
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{redondeo}" fill="{relleno}" stroke="{borde}" stroke-width="1.5"/>{t}'


def circulo(cx, cy, r, texto=""):
    t = f'<text x="{cx}" y="{cy + 4}" font-size="12" text-anchor="middle" fill="#555">{escape(texto)}</text>' if texto else ""
    return f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="#e7ecea" stroke="#555" stroke-width="1.5"/>{t}'


def barra(x, y, w, valor, etiqueta, banda=0.0):
    b = f'<rect x="{x + w * max(0, valor - banda)}" y="{y}" width="{w * min(1, 2 * banda)}" height="12" fill="#bbb" opacity="0.7"/>' if banda else ""
    return (f'<text x="{x}" y="{y - 4}" font-size="12" fill="#333">{escape(etiqueta)}</text>'
            f'<rect x="{x}" y="{y}" width="{w}" height="12" rx="6" fill="#ddd"/>'
            f'<rect x="{x}" y="{y}" width="{w * valor}" height="12" rx="6" fill="#6a9ec9"/>{b}')


def svg(titulo: str, subtitulo: str, cuerpo: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {ANCHO} {ALTO}" font-family="Segoe UI, Arial, sans-serif">'
            f'<rect width="{ANCHO}" height="{ALTO}" fill="#fff"/>'
            f'<text x="20" y="28" font-size="18" font-weight="700" fill="#111">{escape(titulo)}</text>'
            f'<text x="20" y="48" font-size="12" fill="#666">{escape(subtitulo)}</text>{cuerpo}</svg>')


def tapete(extra=""):
    return ('<ellipse cx="480" cy="290" rx="250" ry="150" fill="#d9ecdf" stroke="#2f7a52" stroke-width="2"/>'
            + caja(450, 150, 60, 80, "BJ", "#b9cde0", alinear="middle") + extra)


# Aquí va v1, que es la idea original, en forma de reconstrucción.
def v1() -> dict[str, str]:
    p = {}
    p["P0_inicio_v1"] = svg("Mockup v1 · Inicio", "Idea original: elegir partida y empezar",
        caja(330, 180, 300, 60, "BluffJack-AI", negrita=True, tam=22, alinear="middle") + caja(380, 280, 200, 44, "Empezar partida", "#cfe3d4", alinear="middle")
        + caja(380, 340, 200, 44, "Ajustes", alinear="middle"))
    p["P1_calibracion_v1"] = svg("Mockup v1 · Calibración", "Idea original: mira a la cámara y espera",
        caja(280, 100, 400, 260, "Vídeo en directo (1080p, 60 fps por wifi)", "#e9e9e9", alinear="middle")
        + caja(380, 400, 200, 44, "Calibrando… 100 %", "#cfe3d4", alinear="middle"))
    p["P2_mesa_v1"] = svg("Mockup v1 · Mesa", "Idea original: «% Miente», «% Exageración», «% Nerviosismo» como verdades con decimales",
        tapete()
        + caja(20, 70, 200, 330, "Jugador 1", "#fff") + barra(35, 130, 170, 0.84, "% Miente 84,2") + barra(35, 175, 170, 0.31, "% Exageración 31,0")
        + barra(35, 220, 170, 0.62, "% Nerviosismo 62,5") + caja(35, 255, 170, 40, "Pulso: de 71 a 84 en 5 s", "#fdf3d6")
        + caja(740, 70, 200, 330, "Jugador 2", "#fff") + barra(755, 130, 170, 0.12, "% Miente 12,0") + barra(755, 175, 170, 0.20, "% Exageración 20,0")
        + barra(755, 220, 170, 0.35, "% Nerviosismo 35,1")
        + caja(20, 430, 920, 44, "Un humano dice «Podéis mirar las cartas»  ·  Voz: «apuesto veinte»", "#e4eef7"))
    p["P3_resultado_v1"] = svg("Mockup v1 · Resultado de la mano", "Idea original: sin auditoría contra la verdad",
        caja(280, 130, 400, 200, "Gana el jugador 1\nSuma 19 contra 17", "#fff", tam=18, alinear="middle") + caja(380, 360, 200, 44, "Otra mano", "#cfe3d4", alinear="middle"))
    p["notas_v1"] = svg("Mockups v1 · Notas", "Qué tenía la idea original (y por qué cambió, ver design_changes.md)",
        caja(40, 90, 880, 380, "• Porcentajes con decimales («% Miente 84,2») presentados como verdades.\n• Vídeo a 60 fps y 1080p por wifi.\n• Un humano dice «Podéis mirar las cartas».\n"
             "• Sin pantalla de consentimiento, sin perfiles, sin niveles, sin modo degradado.\n• Cálculo de probabilidades con datasets de Kaggle.\n"
             "• Resultados con cifras escritas sin experimento detrás.", "#fff", tam=15))
    return p


# Aquí va v2, que es la versión final, con las pantallas P0 a P6.
def v2() -> dict[str, str]:
    p = {}
    p["P0_entrada_v2"] = svg("Mockup v2 · P0 Portada y entrada", "Nuevo: aviso de reconocimiento de emociones, perfiles y niveles, exclusión voluntaria",
        caja(300, 70, 360, 40, "♠ BluffJack-AI ♥", negrita=True, tam=22, alinear="middle", relleno="#fff", borde="#fff")
        + caja(40, 120, 880, 110, "Aviso previo: analiza cara, manos y voz · reconocimiento de emociones/intenciones · NO detecta mentiras\nTodo en local · sin vídeo ni audio guardados · el narrador es una IA · fichas, nunca dinero · mayor de edad", "#fdf3d6", tam=12)
        + caja(40, 250, 430, 250, "Jugador 1\nNombre o alias  [__________]\nNivel  [Novato ▾]\n☐ Recuérdame     ☐ Jugar sin análisis biométrico\n[ Acepto y me siento ]", "#fff", tam=13)
        + caja(490, 250, 430, 250, "Jugador 2\nNombre o alias  [__________]\nNivel  [Novato ▾]\n☐ Recuérdame     ☐ Jugar sin análisis biométrico\n[ Acepto y me siento ]", "#fff", tam=13)
        + caja(40, 520, 880, 40, "Si el jugador ya existe: «Hola, Alejandro: 47 manos jugadas» y calibración corta (15 s)", "#e4eef7", tam=12))
    p["P1_calibracion_v2"] = svg("Mockup v2 · P1 Calibración", "Nuevo: silueta guía, semáforos, corazón que late, consejos accionables, calibración de empujes",
        caja(40, 70, 430, 330, "Jugador 1 · silueta guía (cara, cuello, manos)", "#fff") + circulo(255, 220, 80, "vídeo")
        + caja(60, 330, 390, 44, "● Luz  ● Cara  ● Manos  ◆ Cuello  ● Pulso ♥  ● Micro", "#eef", tam=12)
        + caja(490, 70, 430, 330, "Jugador 2 · silueta guía", "#fff") + circulo(705, 220, 80, "vídeo")
        + caja(40, 420, 880, 130, "2. Quieto, mirando la mesa      Consejo: «acércate», «más luz», «baja el cuello del jersey»\nFrase para leer: «El zorro marrón salta sobre el perro dormido…»\n[██████░░░░░░░░] 30 s      [Saltar] [Reintentar] [Jugar sin biometría]", "#fff", tam=13))
    p["P2_mesa_v2"] = svg("Mockup v2 · P2 Mesa", "Cambio: señales observables con su acierto en lugar de «% Miente»; banda de incertidumbre; chips con forma",
        '<rect x="20" y="62" width="920" height="26" rx="6" fill="#eceeed" stroke="#888"/><text x="30" y="80" font-size="12">● EN DIRECTO · Mano n · Bote n fichas</text><text x="560" y="80" font-size="12">Cámara ● Pulso ● Micro ◆ Narrador ● · te escucho</text>'
        + caja(20, 98, 210, 330, "Jugador 1 · novato", "#fff") + circulo(125, 170, 38, "vídeo+anillo") + barra(35, 240, 180, 0.5, "Activación (± duda)", 0.12)
        + barra(35, 285, 180, 0.0, "Índice de farol · calibrando (n = 3)") + caja(35, 310, 180, 26, "▲ Mano a la cara", "#e4eef7", tam=11) + caja(35, 340, 180, 26, "◆ Latencia alta", "#e4eef7", tam=11)
        + caja(730, 98, 210, 330, "Jugador 2 · experto", "#fff") + circulo(835, 170, 38, "vídeo+anillo") + barra(745, 240, 180, 0.3, "Activación (± duda)", 0.2)
        + barra(745, 285, 180, 0.62, "Índice de farol · acierta 7 de 11 (40-80 %)") + caja(745, 310, 180, 26, "● Manos quietas", "#e4eef7", tam=11)
        + tapete(caja(330, 330, 130, 80, "7♦  Q♠", "#fff", tam=14) + caja(500, 330, 100, 80, "8♥", "#fff", tam=14)
                 + '<text x="330" y="425" font-size="11">17 visibles · P(pasarse) 67 %</text>')
        + caja(20, 440, 920, 44, "NARRADOR   Jugador 1 enseña reina de picas: diecisiete visibles. Te toca, jugador 2.", "#dbe9f6", negrita=False, tam=13)
        + caja(20, 492, 920, 34, "Puedes decir: pido carta · me planto (H · S)   |   Deshacer: Ctrl+Z   |   Proyector: P   |   Rayos X: X", "#fff", tam=12))
    p["P3_confirmacion_v2"] = svg("Mockup v2 · P3 Confirmación de carta", "Nuevo: candidatas n-best como imágenes grandes; 1/2/3, clic o voz; Esc cancela",
        caja(180, 100, 600, 360, "¿Qué carta es?   (no lo he oído con seguridad)", "#fff", tam=16)
        + caja(230, 170, 120, 168, "Q♠\n[1] reina de picas", "#fff", tam=14, alinear="middle") + caja(420, 170, 120, 168, "K♠\n[2] rey de picas", "#fff", tam=14, alinear="middle")
        + caja(610, 170, 120, 168, "J♠\n[3] sota de picas", "#fff", tam=14, alinear="middle") + caja(380, 380, 200, 40, "Otra (O / Esc)", alinear="middle"))
    p["P4_showdown_v2"] = svg("Mockup v2 · P4 Showdown y revisión", "Nuevo: auditoría («lo que dejaste ver»), tres señales que más pesaron, marcador IA vs rival",
        caja(40, 70, 880, 120, "Gana Jugador 1 · 13 contra 9      cartas ocultas volteadas, mano ganadora iluminada", "#fff", tam=16)
        + caja(40, 205, 880, 230, "Lo que dejaste ver\n• Jugador 1 apostó (suma real 13): sospechaba 62 % de acción engañosa → fue engañosa ✔ acertó\n   Pesó: empuje titubeante +, latencia larga +, voz tranquila −\n• Jugador 2 igualó (suma real 9): sospechaba 47 % → fue honesta ✔ acertó\n• Marcador ¿quién lee mejor? Rival 1/2 · IA 2/2", "#fff", tam=13)
        + caja(40, 450, 880, 50, "[ Siguiente mano (Espacio) ]   [ Terminar sesión ]   [ Ver perfiles ]", "#cfe3d4", tam=14))
    p["P5_resumen_v2"] = svg("Mockup v2 · P5 Resumen de sesión", "Nuevo: resultados guardados para la memoria, informe HTML y borrado de datos",
        caja(40, 70, 880, 430, "Manos jugadas · Acierto del sistema con su intervalo · Brier · Marcador IA vs rival (McNemar)\nLatencias por etapa (p50 / p95) · Órdenes corregidas (confirmaciones, deshacer)\n\n[ Abrir informe HTML ]   [ Ver perfiles ]   [ Borrar mis datos ]   [ Salir ]", "#fff", tam=14))
    p["P6_perfil_v2"] = svg("Mockup v2 · P6 Perfil del jugador", "Nueva: hace visible el modelado del usuario (RA07)",
        caja(40, 70, 880, 430, "Radar de estilo (agresividad, farol, expresividad, control, rapidez)\nNivel declarado: experto · observado: intermedio\nEl sistema ha acertado 7 de 11 con esta persona (40-80 %)\nHistorial de manos\n\n[ Borrar mi perfil ]", "#fff", tam=14)
        + circulo(250, 280, 90, "radar"))
    return p


def main() -> None:
    for carpeta, datos in (("mockups_v1", v1()), ("mockups_v2", v2())):
        destino = RAIZ / carpeta
        destino.mkdir(parents=True, exist_ok=True)
        for nombre, contenido in datos.items():
            (destino / f"{nombre}.svg").write_text(contenido, encoding="utf-8")
        print(f"{len(datos)} bocetos en {destino}")


if __name__ == "__main__":
    main()
