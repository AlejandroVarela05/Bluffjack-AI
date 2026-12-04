"""Aquí defino los nombres de las señales y de los rasgos, que son el diccionario que comparten todos los
módulos. Por un lado defino las unas 65 señales por fotograma y asiento que se guardan para entrenar el
encoder, y por otro los rasgos que entran al modelo de farol, agrupados en bloques.

Lo hago así porque el modelo de farol tiene pocas etiquetas, unas 200 o 300 decisiones, de modo que no se
pueden ajustar 46 pesos libremente sin memorizar ruido. Por eso agrupo los rasgos en cinco bloques con una
puntuación por bloque (sección 7.14) y regularizo hacia unos pesos iniciales razonados a mano. Además, tener
todos los nombres en un único archivo evita que dos módulos hablen de lo mismo con nombres distintos.
"""

from __future__ import annotations

# Los 52 coeficientes de expresión, o blendshapes, que da MediaPipe Face Landmarker, en su orden oficial.
BLENDSHAPES: tuple[str, ...] = (
    "_neutral", "browDownLeft", "browDownRight", "browInnerUp", "browOuterUpLeft", "browOuterUpRight",
    "cheekPuff", "cheekSquintLeft", "cheekSquintRight", "eyeBlinkLeft", "eyeBlinkRight",
    "eyeLookDownLeft", "eyeLookDownRight", "eyeLookInLeft", "eyeLookInRight", "eyeLookOutLeft",
    "eyeLookOutRight", "eyeLookUpLeft", "eyeLookUpRight", "eyeSquintLeft", "eyeSquintRight",
    "eyeWideLeft", "eyeWideRight", "jawForward", "jawLeft", "jawOpen", "jawRight", "mouthClose",
    "mouthDimpleLeft", "mouthDimpleRight", "mouthFrownLeft", "mouthFrownRight", "mouthFunnel",
    "mouthLeft", "mouthLowerDownLeft", "mouthLowerDownRight", "mouthPressLeft", "mouthPressRight",
    "mouthPucker", "mouthRight", "mouthRollLower", "mouthRollUpper", "mouthShrugLower",
    "mouthShrugUpper", "mouthSmileLeft", "mouthSmileRight", "mouthStretchLeft", "mouthStretchRight",
    "mouthUpperUpLeft", "mouthUpperUpRight", "noseSneerLeft", "noseSneerRight",
)
assert len(BLENDSHAPES) == 52

# Pares de izquierda y derecha para calcular la asimetría de un gesto.
PARES_ASIMETRIA = (
    ("mouthSmileLeft", "mouthSmileRight"), ("browDownLeft", "browDownRight"),
    ("browOuterUpLeft", "browOuterUpRight"), ("mouthFrownLeft", "mouthFrownRight"),
)

# Los de tensión, que alimentan la detección de eventos faciales breves.
BLENDSHAPES_TENSION = ("browDownLeft", "browDownRight", "browInnerUp", "mouthPressLeft", "mouthPressRight",
                       "mouthFrownLeft", "mouthFrownRight", "mouthStretchLeft", "mouthStretchRight",
                       "eyeSquintLeft", "eyeSquintRight")
# Mientras el jugador habla se ignoran los de boca y mandíbula, lo que llamo speech gating.
BLENDSHAPES_BOCA = ("mouthPressLeft", "mouthPressRight", "mouthFrownLeft", "mouthFrownRight",
                    "mouthStretchLeft", "mouthStretchRight")

# Señales extra por fotograma, además de los 52 blendshapes, de modo que 52 más 13 son 65.
SENALES_EXTRA: tuple[str, ...] = (
    "head_yaw", "head_pitch", "head_roll", "gaze_h", "gaze_v", "mano_cara_dist", "vel_muneca",
    "flujo_cuello", "apertura_boca", "pulso_hr", "pulso_snr", "ancho_cara", "cara_presente",
)
SENALES_FOTOGRAMA: tuple[str, ...] = BLENDSHAPES + SENALES_EXTRA
N_SENALES = len(SENALES_FOTOGRAMA)
assert N_SENALES == 65

# Rasgos por decisión del jugador, agrupados en bloques (sección 7.14).
BLOQUES_RASGOS: dict[str, tuple[str, ...]] = {
    "cara": ("n_eventos_breves", "max_amp_breve", "apartar_mirada", "delta_parpadeo_z", "asimetria_z", "duracion_expresion"),
    "manos_empuje": ("mano_cara_n", "mano_cara_dur", "inquietud_z", "push_duracion_z", "push_vel_max_z",
                     "push_submov_z", "push_sparc_z", "push_pausa_z", "push_visto"),
    "cuello": ("tragos_ventana", "trago_al_anunciar"),
    "voz_habla": ("latencia_decision_z", "f0_z", "intensidad_z", "activacion_vocal", "exclamacion_pos",
                  "exclamacion_neg", "muletillas", "ritmo_habla"),
    "juego": ("apuesta_sobre_bote", "suma_visible_norm", "p_pasarse", "es_agresiva"),
    "embedding": tuple(f"emb_{i}" for i in range(16)) + ("rareza",),
}
BLOQUES: tuple[str, ...] = tuple(BLOQUES_RASGOS)
NOMBRES_RASGOS: tuple[str, ...] = tuple(r for b in BLOQUES for r in BLOQUES_RASGOS[b])
N_RASGOS = len(NOMBRES_RASGOS)

# A qué bloque pertenece cada rasgo y su posición dentro del vector.
BLOQUE_DE_RASGO: dict[str, str] = {r: b for b in BLOQUES for r in BLOQUES_RASGOS[b]}
INDICE_DE_RASGO: dict[str, int] = {r: i for i, r in enumerate(NOMBRES_RASGOS)}

# Dirección esperada de cada rasgo respecto a una acción engañosa, que es una hipótesis a priori que el modelo
# aprende a corregir con datos. El valor 1 significa que cuanto más valor, más sospecha de farol, y el valor
# menos 1 significa lo contrario.
SIGNO_A_PRIORI: dict[str, float] = {
    "n_eventos_breves": 1, "max_amp_breve": 1, "apartar_mirada": 1, "delta_parpadeo_z": 1, "asimetria_z": 1,
    "duracion_expresion": 1, "mano_cara_n": 1, "mano_cara_dur": 1, "inquietud_z": 1, "push_duracion_z": 1,
    "push_vel_max_z": -1, "push_submov_z": 1, "push_sparc_z": -1, "push_pausa_z": 1, "push_visto": 0,
    "tragos_ventana": 1, "trago_al_anunciar": 1, "latencia_decision_z": 1, "f0_z": 1, "intensidad_z": -1,
    "activacion_vocal": 1, "exclamacion_pos": -1, "exclamacion_neg": 1, "muletillas": 1, "ritmo_habla": 1,
    "apuesta_sobre_bote": 1, "suma_visible_norm": -1, "p_pasarse": 1, "es_agresiva": 1, "rareza": 1,
}

# Cada rasgo entra al modelo acotado, más o menos entre menos 1 y 1. Sin esto, los contadores y amplitudes en
# bruto (hasta unos 27 gestos faciales, amplitudes de unos 96, apuesta sobre bote de 20 y similares),
# multiplicados por los pesos iniciales, hacían que el índice de farol se saturase en torno al 100 % en
# cualquier decisión, y eso se vio en la primera partida con dos personas. Hay tres formas de acotar. La forma
# tanh con una escala s aplica la tangente hiperbólica de v dividido entre s, y sirve para contadores,
# duraciones y amplitudes, de modo que v igual a s da 0,76 y un v muy grande da 1. La forma z con un z máximo
# recorta una puntuación z entre menos z máximo y z máximo y la divide entre z máximo. La forma tope con un
# valor m recorta v entre menos m y m y lo divide entre m. Los rasgos que no aparecen aquí ya están entre 0 y
# 1, como las probabilidades y los indicadores de 0 o 1.
ACOTADO_RASGO: dict[str, tuple[str, float]] = {
    "n_eventos_breves": ("tanh", 10.0), "max_amp_breve": ("tanh", 50.0), "apartar_mirada": ("tanh", 10.0),
    "duracion_expresion": ("tanh", 3.0), "mano_cara_n": ("tanh", 3.0), "mano_cara_dur": ("tanh", 5.0),
    "tragos_ventana": ("tanh", 2.0), "muletillas": ("tanh", 3.0), "ritmo_habla": ("tanh", 4.0),
    "asimetria_z": ("z", 3.5), "delta_parpadeo_z": ("z", 3.5), "inquietud_z": ("z", 3.5),
    "push_duracion_z": ("z", 3.5), "push_vel_max_z": ("z", 3.5), "push_submov_z": ("z", 3.5), "push_sparc_z": ("z", 3.5),
    "push_pausa_z": ("z", 3.5), "latencia_decision_z": ("z", 3.5), "f0_z": ("z", 3.5), "intensidad_z": ("z", 3.5),
    "apuesta_sobre_bote": ("tope", 2.0),
}

# Los detectores de gestos son ruidosos, ya que la mirada esquiva salta cada 3 s más o menos en una partida
# normal, porque mirar las cartas o al rival cuenta como esquivar. Por eso reduzco su peso inicial a una
# cuarta parte, para que no domine la sospecha mientras el modelo aprende del jugador.
FACTOR_PRIOR_RASGO: dict[str, float] = {"apartar_mirada": 0.25}

# Nombres legibles para explicar cada predicción, como empuje titubeante o latencia larga.
NOMBRE_LEGIBLE: dict[str, str] = {
    "n_eventos_breves": "gestos faciales breves", "max_amp_breve": "gesto facial intenso",
    "apartar_mirada": "mirada esquiva", "delta_parpadeo_z": "cambio de parpadeo", "asimetria_z": "gesto asimétrico",
    "duracion_expresion": "expresión sostenida", "mano_cara_n": "manos a la cara", "mano_cara_dur": "mano a la cara larga",
    "inquietud_z": "manos inquietas", "push_duracion_z": "empuje lento", "push_vel_max_z": "empuje decidido",
    "push_submov_z": "empuje titubeante", "push_sparc_z": "empuje suave", "push_pausa_z": "pausa al empujar",
    "push_visto": "empuje visto", "tragos_ventana": "tragar saliva", "trago_al_anunciar": "tragar al anunciar",
    "latencia_decision_z": "latencia larga", "f0_z": "voz más aguda", "intensidad_z": "voz más fuerte",
    "activacion_vocal": "activación vocal", "exclamacion_pos": "exclamación de alegría",
    "exclamacion_neg": "exclamación negativa", "muletillas": "muletillas", "ritmo_habla": "habla rápida",
    "apuesta_sobre_bote": "apuesta grande", "suma_visible_norm": "suma visible alta", "p_pasarse": "riesgo de pasarse",
    "es_agresiva": "acción agresiva", "rareza": "comportamiento raro en ti",
}
