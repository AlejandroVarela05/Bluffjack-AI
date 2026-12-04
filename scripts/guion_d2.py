"""Aquí preparo el guion en pantalla de D2-mini, que dice qué tengo que hacer y decir en cada segundo de los
unos 20 minutos (secciones 6B.2 y 18.11). Para empezar convierto las listas de tiempos que genera
make_cues.py, que son pautas, bloques y avisos, en una secuencia de segmentos, cada uno con lo que se muestra
arriba de la ventana de grabación. Ese contenido es el aviso del bloque que viene, la pauta exacta del
momento, como "TOCA LA NARIZ", una ayuda de cómo hacerla, el texto que hay que leer en voz alta en los bloques
de hablar y el descanso entre pautas. La función segmento_en(guion, t) devuelve el segmento de cada instante.

Lo hago así por varios motivos. Las pautas aparecen en el mismo instante que las dice el audio, que es el t_s
de D2_cues.csv, de modo que el texto no cambia cuándo se hace el gesto y solo evita dudas sobre qué había que
hacer. Nunca muestro la pauta siguiente por adelantado, porque anticiparla cambiaría el gesto y con ello la
medida de los detectores. En los bloques sin pautas, que son hablar y luz baja, hay frases escritas para leer,
y así hablo siempre con naturalidad y sin quedarme en blanco, y todas las grabaciones, si hay que repetirla,
dicen lo mismo. Por último, todo es una función pura de los tiempos, sin cámara ni ventana, para poder
comprobar con tests que cubre los unos 20 minutos sin huecos.
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass

# Este es el protocolo v2, que hice tras ver con la primera grabación que 4 s desde que empezaba la voz eran
# muy pocos. Cada pauta tiene tres momentos. En la preparación, la voz y el rótulo naranja dicen qué viene,
# T_PREP_S segundos antes del pitido. En el ya, suena un pitido y el rótulo se pone verde, y la ventana de
# acierto de E5 cuenta desde este instante, que es el t_s del CSV. Por último, en el descanso, que es el
# resto, hay tiempo para bajar el brazo del todo y relajar la cara antes de la siguiente.
T_PREP_S = 3.0               # segundos de preparación antes del pitido
DURACION_PAUTA_S = 3.5       # lo que dura la ventana de acierto en E5 desde el pitido, y lo que se queda el rótulo en verde
DURACION_FIN_S = 8.0

NOMBRE_BLOQUE = {
    "B1_reposo": "REPOSO", "B2_hablando": "HABLANDO", "B3_manos": "MANOS", "B4_gestos_breves": "GESTOS DE LA CARA",
    "B5_mirada": "MIRADA", "B6_luz_baja": "LUZ BAJA", "B7_tragar": "TRAGAR Y ASENTIR", "B8_empujar_fichas": "EMPUJAR FICHAS",
}

# Es lo que se lee en pantalla durante el aviso previo a cada bloque, y el audio dice algo equivalente.
TEXTO_AVISO = {
    "B1_reposo": "Quédate QUIETO, mirando a la pantalla, SIN hablar. Dura 1 minuto.",
    "B2_hablando": "Lee en voz alta, con naturalidad, el texto que irá saliendo. Dura 1 minuto.",
    "B3_manos": "La voz y la pantalla dicen qué viene. Cuando suene el pitido y se ponga VERDE, hazlo con calma (tienes unos 3 s) y baja del todo la mano.",
    "B4_gestos_breves": "Gestos de la cara. Cuando suene el pitido y se ponga VERDE, haz el gesto con naturalidad y relaja la cara.",
    "B5_mirada": "Mirada. Cuando suene el pitido y se ponga VERDE, mira donde diga y vuelve a mirar la pantalla.",
    "B6_luz_baja": "BAJA AHORA LA LUZ de la habitación. Después quédate quieto y di en voz alta las frases que salgan. Dura 3 minutos.",
    "B7_tragar": "SUBE OTRA VEZ LA LUZ. Después, cuando suene el pitido y se ponga VERDE, haz lo que diga.",
    "B8_empujar_fichas": "Fichas. Al pitido, desliza las fichas con toda la mano hasta el bote, de modo que tu MUÑECA entre en el rectángulo verde. Después saca la mano del rectángulo y recoge las fichas.",
}

# Esta es la parte de fichas, en su versión v2, con cuatro tandas de empujes, con una ficha por empuje, y un
# tramo neutro para recoger las fichas del bote entre tandas.
for _i, _n in enumerate(("UNO", "DOS", "TRES", "CUATRO")):
    _l = "abcd"[_i]
    NOMBRE_BLOQUE[f"B8{_l}_empujar_fichas"] = f"EMPUJES, TANDA {_n}"
    NOMBRE_BLOQUE[f"B9{_l}_recoger"] = "RECOGER FICHAS"
    TEXTO_AVISO[f"B8{_l}_empujar_fichas"] = ("Una ficha por empuje. Al pitido, desliza la ficha con toda la mano hasta el bote, de modo que tu MUÑECA "
                                           "entre en el rectángulo verde, y saca la mano del rectángulo.")
    TEXTO_AVISO[f"B9{_l}_recoger"] = "Ahora RECOGE las fichas del bote. Dura 30 segundos."
# Aquí explico cómo se hace cada pauta, y es mi interpretación para que todas las repeticiones sean parecidas.
AYUDAS = {
    "toca la nariz": "Toca la nariz con la mano una vez, con calma, y baja la mano a la mesa. Puedes acabar durante el descanso.",
    "toca la boca": "Toca la boca con la mano una vez, con calma, y baja la mano a la mesa. Puedes acabar durante el descanso.",
    "toca el cuello": "Toca el cuello con la mano una vez, con calma, y baja la mano a la mesa. Puedes acabar durante el descanso.",
    "tócate el pelo": "Tócate el pelo una vez, con calma, y baja la mano a la mesa. Puedes acabar durante el descanso.",
    "coge una carta y mírala cerca de la cara": "Coge una carta, acércala a la cara, mírala un momento y déjala en la mesa. Puedes acabar durante el descanso.",
    "frunce el ceño, rápido": "Frunce el ceño menos de 1 segundo y relaja la cara.",
    "aprieta los labios, rápido": "Aprieta los labios menos de 1 segundo y relaja la cara.",
    "sube las cejas, rápido": "Sube las cejas menos de 1 segundo y relaja la cara.",
    "frunce el ceño y mantén dos segundos": "Frunce el ceño y cuenta «uno, dos» antes de relajar.",
    "aprieta los labios y mantén dos segundos": "Aprieta los labios y cuenta «uno, dos» antes de relajar.",
    "sube las cejas y mantén dos segundos": "Sube las cejas y cuenta «uno, dos» antes de relajar.",
    "mira al asiento dos": "Gira los ojos hacia la mitad VACÍA de la imagen y vuelve a mirar a la mesa.",
    "aparta la mirada a un lado": "Mira a un lado cualquiera 1-2 s y vuelve a mirar a la mesa.",
    "mira la carta con la cabeza baja": "Baja la cabeza mirando la carta un momento y vuelve a levantarla. Puedes acabar durante el descanso.",
    "traga saliva": "Traga saliva una vez, sin mover la cabeza.",
    "asiente con la cabeza": "Asiente con la cabeza una sola vez.",
    "di una palabra corta": "Di en voz alta una palabra corta, por ejemplo «vale».",
    "empuja las fichas dudando": "Despacio: entra en el rectángulo, párate 1 s, retrocede un poco, vuelve a empujar y saca la mano del rectángulo.",
    "empuja las fichas seguro y directo": "Un solo movimiento rápido y firme, sin pausas: desliza las fichas con toda la mano y saca la mano del rectángulo.",
}

# Es el texto para leer en voz alta en B2, de unos 10 s por trozo, y con 6 trozos son 60 s.
TEXTO_B2 = [
    "Hoy me he levantado, he desayunado con calma y me he puesto a trabajar en el proyecto final.",
    "Después he comido algo ligero y he estado revisando el código de un juego de cartas con reconocimiento de voz.",
    "Me parece curioso que un ordenador pueda entender órdenes como paso, igualo o subo a cincuenta.",
    "Ahora mismo estoy grabando una prueba para medir si el programa detecta bien mis gestos.",
    "Mientras hablo muevo un poco la cabeza y las cejas, como haría en una conversación normal con un amigo.",
    "Para terminar este minuto, os cuento que esta tarde pienso descansar un rato y ver una serie.",
]
DURACION_TROZO_B2_S = 10.0

# Son las frases para decir en voz alta en B6, que es la luz baja, con el segundo dentro del bloque y la
# frase. Entre frases me quedo quieto.
FRASES_B6 = [
    (20, "Ahora mismo hay poca luz en la habitación."),
    (60, "Sigo quieto, mirando a la mesa."),
    (100, "Voy contando los minutos que quedan."),
    (140, "Esta grabación sirve para medir si mis gestos se detectan bien."),
    (180, "Me quedan un par de minutos con la luz baja."),
    (215, "Ya casi termina este bloque."),
]
DURACION_FRASE_B6_S = 10.0


@dataclass(frozen=True)
class Segmento:
    t0: float
    t1: float
    modo: str                   # el modo puede ser espera, aviso, pauta, descanso, tarea o fin
    # línea pequeña de arriba, por ejemplo "BLOQUE 3 de 8" seguido del nombre del bloque, como MANOS
    titulo: str
    texto: str                  # lo grande
    ayuda: str = ""             # explicación de cómo hacerlo
    progreso: str = ""          # progreso, por ejemplo "pauta 4 de 28"
    # instante hacia el que se cuenta atrás, que es el empiece del bloque en los avisos y el fin del bloque en
    # el resto
    t_cuenta: float | None = None
    oscuro: bool = False        # es verdadero en la luz baja, y entonces el rótulo se atenúa para no iluminar la escena


def _bloque_titulo(i: int, n: int, bloque: str) -> str:
    return f"BLOQUE {i + 1} de {n} · {NOMBRE_BLOQUE[bloque]}"


def _segmentos_de_bloque(i: int, n: int, bloque: str, ini: float, fin: float, pautas: list[tuple[float, str]]) -> list[Segmento]:
    titulo = _bloque_titulo(i, n, bloque)
    descanso = Segmento(0, 0, "descanso", titulo, "Relájate", "Baja el brazo del todo, manos en la mesa y cara tranquila. Sin prisa.", t_cuenta=fin)
    if bloque == "B1_reposo":
        return [Segmento(ini, fin, "tarea", titulo, "QUIETO, SIN HABLAR", "Mira a la pantalla con la cara relajada. No toques nada.", t_cuenta=fin)]
    if bloque == "B2_hablando":
        out = []
        for k, frase in enumerate(TEXTO_B2):
            a = ini + k * DURACION_TROZO_B2_S
            b = fin if k == len(TEXTO_B2) - 1 else min(a + DURACION_TROZO_B2_S, fin)
            out.append(Segmento(a, b, "tarea", titulo, frase, "Léelo en voz alta con naturalidad.", f"trozo {k + 1} de {len(TEXTO_B2)}", fin))
        return out
    if bloque == "B6_luz_baja":
        out, cursor = [], ini
        quieto = Segmento(0, 0, "tarea", titulo, "QUIETO, MIRANDO A LA MESA", "Luz baja. Respira con normalidad.", t_cuenta=fin, oscuro=True)
        for k, (off, frase) in enumerate(FRASES_B6):
            a, b = ini + off, min(ini + off + DURACION_FRASE_B6_S, fin)
            if a > cursor:
                out.append(Segmento(cursor, a, quieto.modo, titulo, quieto.texto, quieto.ayuda, t_cuenta=fin, oscuro=True))
            out.append(Segmento(a, b, "tarea", titulo, frase, "Dilo en voz alta, tranquilo.", f"frase {k + 1} de {len(FRASES_B6)}", fin, True))
            cursor = b
        if cursor < fin:
            out.append(Segmento(cursor, fin, quieto.modo, titulo, quieto.texto, quieto.ayuda, t_cuenta=fin, oscuro=True))
        return out
    if bloque.startswith("B9"):                                # tramo neutro en el que se recogen las fichas del bote
        return [Segmento(ini, fin, "tarea", titulo, "RECOGE LAS FICHAS DEL BOTE", "Cuando acabes, vuelve a tu postura, mira la pantalla y espera el siguiente aviso.", t_cuenta=fin)]
    out = []
    cursor = ini
    for k, (t, pauta) in enumerate(pautas):                    # t es el instante del pitido, que es el t_s del CSV
        progreso = f"pauta {k + 1} de {len(pautas)}"
        t_prep = t - T_PREP_S
        if t_prep > cursor:
            out.append(Segmento(cursor, t_prep, "descanso", titulo, descanso.texto, descanso.ayuda, progreso + " hecha" if k else "", fin))
        out.append(Segmento(t_prep, t, "prepara", titulo, "PREPÁRATE: " + pauta.upper(), AYUDAS.get(pauta, ""), progreso, t))
        fin_pauta = min(t + DURACION_PAUTA_S, fin)
        out.append(Segmento(t, fin_pauta, "pauta", titulo, "¡YA! " + pauta.upper(), AYUDAS.get(pauta, ""), progreso, fin))
        cursor = fin_pauta
    if cursor < fin:
        out.append(Segmento(cursor, fin, "descanso", titulo, descanso.texto, descanso.ayuda, "", fin))
    return out


def construir_guion(pautas: list[tuple[float, str, str]], bloques: list[tuple[str, float, float]],
                    avisos: list[tuple[float, str]]) -> list[Segmento]:
    """Convierto las pautas, los bloques y los avisos de make_cues.planificar_completo en segmentos contiguos
    que cubren desde t igual a 0 hasta el final.
    """
    n = len(bloques)
    segs: list[Segmento] = []
    segs.append(Segmento(0.0, avisos[0][0], "espera", "PREPÁRATE", "Ya empieza", "Quieto, mirando a la pantalla."))
    for i, (bloque, ini, fin) in enumerate(bloques):
        t_aviso = avisos[i][0]
        segs.append(Segmento(t_aviso, ini, "aviso", f"A CONTINUACIÓN · {_bloque_titulo(i, n, bloque)}", TEXTO_AVISO[bloque], "",
                             t_cuenta=ini))
        segs += _segmentos_de_bloque(i, n, bloque, ini, fin, sorted((t, p) for t, b, p in pautas if b == bloque))
        t_siguiente = avisos[i + 1][0]
        if fin < t_siguiente:
            segs.append(Segmento(fin, t_siguiente, "descanso", "", "Relájate", "", t_cuenta=None))
    t_fin = avisos[-1][0]
    segs.append(Segmento(t_fin, t_fin + DURACION_FIN_S, "fin", "FIN DE LA GRABACIÓN", "Gracias, ya has terminado", "No pares con Esc: espera a que se cierre sola."))
    return segs


def segmento_en(guion: list[Segmento], t: float) -> Segmento | None:
    """Devuelvo el segmento que corresponde al instante t, o None si t cae fuera del guion."""
    i = bisect_right([s.t0 for s in guion], t) - 1
    if i < 0 or t >= guion[i].t1:
        return None
    return guion[i]


def duracion_total(guion: list[Segmento]) -> float:
    return guion[-1].t1


def _mmss(t: float) -> str:
    t = max(int(round(t)), 0)
    return f"{t // 60}:{t % 60:02d}"


def texto_plano(guion: list[Segmento]) -> str:
    """Devuelvo el guion entero en texto, para leerlo o imprimirlo antes de grabar."""
    lineas = ["GUION DE D2-mini (lo mismo que saldrá en pantalla, con el minuto exacto)", ""]
    for s in guion:
        if s.modo == "descanso":      # los descansos entre pautas no aportan nada al papel
            continue
        cabecera = f"{_mmss(s.t0)}  [{s.modo.upper()}]"
        lineas.append(f"{cabecera:<18} {s.texto}" + (f"  ({s.ayuda})" if s.ayuda else ""))
    return "\n".join(lineas) + "\n"






