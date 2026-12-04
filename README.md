# BluffJack-AI

**Un crupier virtual multimodal para una partida de cartas de farol entre dos personas.** Retransmite la mesa como un programa de póker
(cartas, fichas, bote y probabilidades), lleva la partida por **voz y teclado** y, con una cámara, muestra las señales observables de cada jugador
**con su incertidumbre**. Al final de cada mano descubre las cartas y **comprueba si sus sospechas eran ciertas**: se audita contra la verdad y aprende.

![La mesa en directo, con los jugadores ocultos por privacidad](docs/mockups_v2/capturas_reales/mesa_en_directo_privacidad.png)

> **Qué NO es:** no es un detector de mentiras. Mide señales (pulso relativo, parpadeo, gestos, empuje de fichas, tono de voz) y estima cuánto se parece
> una decisión a las jugadas engañosas anteriores *de esa misma persona*. Siempre enseña su acierto real al lado. Todo se procesa en local y **no se guarda vídeo ni audio**.

Proyecto final individual de Alejandro Varela García (asignatura de interacción multimodal, UIE 2026).
Mockups y diagramas: [`docs/`](docs/). La memoria se entrega aparte en PDF.

---

## 1. Requisitos

| | Perfil `full` | Perfil `light` | Perfil `cpu` |
|---|---|---|---|
| Para qué | todo en GPU (mi portátil) | sin LLM ni rPPG neuronal | cualquier ordenador, **sin tarjeta NVIDIA** |
| GPU | NVIDIA con ≥ 6 GB (CUDA 12) | NVIDIA con ≥ 4 GB | no hace falta |
| Cámara | iPhone por USB (iVCam/Camo) o webcam | idem | idem, o ninguna (modo repetición) |
| Sistema | Windows 11 | Windows 11 | Windows / Linux / macOS (probado en Windows 11) |

- **Python 3.11** (`environment.yml` lo fija). *Nota de honestidad:* en mi máquina de desarrollo los tests se ejecutaron con Python 3.12; el CI de GitHub usa 3.11.
- Para jugar **sin móvil ni micrófono** basta el **modo repetición** (apartado 4): reproduce una mano grabada de *características* (no hay vídeo crudo).

## 2. Instalación paso a paso (Windows)

```bash
# 1. Crear el entorno (conda) con las versiones fijadas
conda env create -f environment.yml
conda activate bluffjack
```

Alternativa sin conda (Python 3.11 ya instalado):

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pip install -e .
```

**PyTorch con GPU** (solo para el perfil `full`; elige en pytorch.org la versión de CUDA 12 que corresponda):

```bash
pip install torch --index-url https://download.pytorch.org/whl/cu124
```

**Modelos preentrenados** (no caben en la entrega: el campus admite 50 MB). Se bajan desde su origen oficial y se verifican por huella:

```bash
python scripts/download_models.py
```

**Comprobar que todo está bien** (dice qué falta y cómo arreglarlo; usa `--sin-hardware` para no abrir cámara ni micro):

```bash
python scripts/check_install.py --sin-hardware
```

Opcional: el **narrador con LLM** necesita [Ollama](https://ollama.com/download) y `ollama pull phi3:mini` (el modelo que eligió E9). Sin él se usan plantillas.

## 3. Cómo ejecutarlo

```bash
python -m bluffjack                                   # directo: iPhone por USB, perfil de settings.yaml (full)
python -m bluffjack --source webcam --profile light   # con la webcam del portátil
python -m bluffjack --profile cpu --source replay     # SIN hardware: reproduce la mano de demostración
```

Se abre la mesa en el navegador (`http://127.0.0.1:8765`). Todo lo configurable vive en [`config/settings.yaml`](config/settings.yaml)
(fuente de vídeo, perfil, umbrales, voz, calibración); no hace falta tocar código. Si falta un componente (modelo, cámara, micro, LLM)
la aplicación **arranca igual** y lo marca como no disponible: el teclado es una alternativa completa a la voz.

### iPhone 13 Pro como cámara en Windows
En Windows no existe Continuity Camera (es de Mac): el iPhone llega como webcam mediante una app de terceros por USB. Se prueban **iVCam** (control de exposición,
enfoque y balance de blancos) y **Camo** (sin marca de agua, hasta 720p). Móvil en horizontal, a 1,2–1,5 m, la lente un poco por encima de la mesa e inclinada hacia
los jugadores; en la imagen deben verse las dos caras, el cuello, las manos y la zona del bote. Elige el índice de cámara con `capture.device_index`.

## 4. Escenario de demostración elegido

El enunciado pide un recorrido que funcione sin tocar código. El de BluffJack-AI es **una mano completa con un jugador que va de farol**:

1. **Arranque:** `python -m bluffjack` → se abre la mesa con la **pantalla de consentimiento** (aviso de reconocimiento de emociones, voz sintética, solo fichas) → cada jugador pone su nombre y nivel → **calibración** (30 s; 15 s si el sistema ya conocía al jugador).
2. **Mano 1 (recorrido base):** reparto → el narrador dice «podéis mirar las cartas» → primera ronda de apuestas **por voz** → un jugador pide carta y **enseña una carta con voz dudosa**: el sistema **pide confirmación** con las candidatas (n-best) → ambos se plantan → **segunda ronda de apuestas** → **showdown** → **auditoría** («lo que dejaste ver»: qué sospechó el sistema, qué era de verdad y si acertó) → marcador *IA vs rival*.
3. **Mano 2 (límites, en directo):** con **F5–F9** se provoca cortar la cámara, meter ruido, tapar una cara, quitar el micro o apagar la luz → aparece el **banner de modo degradado** y el juego sigue; se pulsa una tecla en lugar de hablar y funciona igual. **F2** enseña las latencias en vivo; **X** el «modo rayos X»; **P** el modo proyector.
4. **Resumen de sesión** (acierto con intervalo, informe HTML) y **borrado de datos**.

### Sin móvil ni micrófono: modo repetición
`python -m bluffjack --profile cpu --source replay` ejecuta **el recorrido base completo con la voz simulada**: la partida de [`replays/demo_session.jsonl`](replays/demo_session.jsonl) reproduce las órdenes reconocidas
(con su confianza) y las señales ya extraídas. Solo hay que aceptar los dos asientos en la pantalla inicial y, cuando termine la calibración, pulsar **Espacio** («cartas repartidas»): a partir de ahí la mano
se juega sola (incluida la confirmación de la carta dudosa). En este modo no hay vídeo: la interfaz enseña una silueta.

> ⚠ **Honestidad:** `demo_session.jsonl` es **sintético** (lo genera [`scripts/make_demo_replay.py`](scripts/make_demo_replay.py)); no es una grabación real de personas. Las partidas reales quedan en `data/sessions/`, que Git ignora porque son datos biométricos.

## 5. Controles de teclado (alternativa completa a la voz)

| Acción | Voz | Tecla |
|---|---|---|
| Listo / siguiente | «listo», «siguiente» | `Espacio` |
| Apostar / subir | «apuesto veinte», «subo a cincuenta» | `A` / `R` + cantidad + `Intro` |
| Pasar / igualar / retirarse | «paso» · «igualo», «voy» · «me retiro» | `K` · `C` · `F` |
| Pedir carta / plantarse | «pido carta» · «me planto» | `H` · `S` |
| Enseñar carta | «enseño reina de picas» | `V` + valor (A,2-9,0,J,Q,K) + palo (1♠ 2♥ 3♦ 4♣) |
| Elegir candidata / otra | «uno», «dos», «tres» / «otra» | `1` `2` `3` / `O` o `Esc` |
| Deshacer (5 s) · ayuda · repetir | «deshacer» · «ayuda» · «repite» | `Ctrl+Z` · `F1` · `F3` |
| Rayos X · proyector · latencias | | `X` · `P` · `F2` |
| Fallos provocados (demo) | | `F5` cámara · `F6` ruido · `F7` cara tapada · `F8` micro · `F9` luz |

## 6. Reglas del juego
Baraja francesa de 52 cartas, fichas ficticias. Cada jugador tiene siempre **una carta boca abajo y el resto boca arriba**. Valores: 2–10 su número, J/Q/K = 10, el As vale 1 u 11.
Reparto → apuestas → pedir o plantarse (quien pide mira su nueva carta en secreto, elige cuál deja oculta y **enseña la otra en voz alta**) → **showdown**: gana la mejor suma ≤ 21; si ambos se pasan, el que se pase por menos.

## 7. Experimentos, tests y resultados

```bash
python -m pytest -q                        # 320 tests (reglas, máquina de estados, parser, fusión, perfiles, repetición...)
python -m ruff check src tests experiments training scripts
python -m experiments.run_all              # repite E1–E9 y regenera results/INDEX.md y results/report.html
python -m experiments.ejecutar E8      # solo uno (o varios: E3c E6 E5) y regenera el informe
```
Cada experimento deja su carpeta en `results/<id>/<fecha>_<commit>/` (config, versiones, `log.txt`, métricas con intervalos, tablas, figuras) y **nunca se sobrescribe nada**, tampoco las ejecuciones fallidas.
Los que aún no tienen datos o modelos **se saltan y lo dicen**; no se inventa ningún número. Estado actual en [`results/INDEX.md`](results/INDEX.md).

## 8. Estructura

```
bluffjack-ai/
├── config/                 settings.yaml, grammar_es.json, narrator_es.yaml, level_priors.yaml, table_talk_es.yaml
├── src/bluffjack/
│   ├── runtime/            eventos, bus, reloj, ciclo de vida, GPU/CPU, fallos provocados
│   ├── interaction/        Gestor de interacción: máquina de estados, fusión, políticas, fisión, teclado
│   ├── game/               cartas, reglas, estado, probabilidad, etiquetas de farol (sin modelos)
│   ├── modalities/         capture/ vision/ audio/ output/  (cada una percibe o emite; no decide)
│   ├── inference/          línea base, calidad, bloques de rasgos, modelo de farol, niveles, auditoría...
│   ├── profiles/           perfiles SQLite y estadísticas
│   ├── web/  + frontend/   servidor FastAPI/WebSocket y página (sin compilar, sin CDN)
│   ├── storage/ telemetry/ registro de sesión, privacidad, latencias y recursos
├── training/               encoder autosupervisado, cabeza de gestos, ajuste fino de WavLM
├── experiments/            runner, report, run_all y E1–E9
├── scripts/                download_models, check_install, make_cues, make_synthetic_commands, make_demo_replay
├── tests/  replays/  results/
└── docs/                   mockups_v1/v2, diagrams_v1/v2, decisions/, design_changes.md, consent/, user_study/, memoria/
```

## 9. Limitaciones conocidas (resumen; detalle en la memoria)
- El **pulso sin contacto** necesita ventanas de ~10 s: sirve como tendencia, no para reaccionar a medio segundo, y a 1,2 m puede no ser fiable (se publica con su calidad y se excluye si es mala).
- La expresión facial **no es una emoción**; no se detectan microexpresiones, solo «eventos faciales breves».
- El clasificador de activación vocal se entrena con actores ingleses (RAVDESS): cambio de dominio frente a jugadores españoles.
- **Lo que encontré al probarlo con el iPhone y el micrófono reales.** El 02/12/2026 ejecuté por fin el pipeline completo con el iPhone y el micrófono, jugando con mi padre, y 11 de los 12 pasos del recorrido salieron bien, así que ya no es una pieza sin probar. Aun así, la prueba me mostró límites reales, ya que el fallo provocado con F6 (ruido en el micro) no sacó ningún banner, el sistema trabajó a 24 fps de mediana y no a los 30 previstos, y con música baja de fondo acerté 15 de 20 órdenes (75 %), por debajo del 85 % que pido con ruido. Todo se midió en una sola sesión y en un solo portátil, así que lo leo como una alarma y no como una medida (detalle en el punto 8 de la sección 6 de la memoria).
- Con pocas manos por jugador el modelo de farol se queda cerca de su punto de partida (*prior*) y los intervalos son anchos.

## 10. Privacidad y ética
Aviso previo y consentimiento en la pantalla inicial; todo local; **sin vídeo ni audio guardados** (el registro solo contiene números y el código lo impide);
perfiles por **nombre** (nunca por cara) y solo con «recuérdame»; opción de **jugar sin análisis biométrico** por asiento; botón de **borrar todo**. Se juega con fichas, nunca con dinero.

## 11. Créditos y licencias
MediaPipe (Apache 2.0), Vosk (Apache 2.0), Silero VAD (MIT), faster-whisper (MIT), openSMILE, Piper (motor GPL; **revisar la licencia de la voz elegida**), SpeechBrain (Apache 2.0), rPPG-Toolbox,
datasets UBFC-rPPG y RAVDESS (libres), SUS en español validado (Sevilla-Gonzalez et al., 2020). Las cartas, fichas y sonidos de la interfaz son propios (ver `frontend/assets/LICENSES.md`).

