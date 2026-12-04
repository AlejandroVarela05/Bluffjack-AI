# Hoja de la prueba en directo (Parte B)

Fecha: 02 / 12 / 2026  Con quién: padre   Perfil usado: ☒ cpu  ☐ light

## Antes de empezar
☒ iVCam abierto en el móvil y en el PC  ☒ Ollama abierto (opcional con cpu)  ☒ iPhone encima de la pantalla a 1,3 m  ☒ Tú a la izquierda, el otro a la derecha  ☒ E5 ya terminó

## 1. Recorrido
| # | Qué hacéis | ✓/✗ | Si ✗: qué hicisteis → qué esperabais → qué pasó |
|---|---|---|---|
| 1 | Pantalla inicial | ✓ | |
| 2 | Aceptar, nombre y nivel | ✓ | |
| 3 | Calibración 50 s + comprobación de gestos | ✓ | El padre tardó en entender que debía pulsar «Continuar» (se anota para E8). |
| 4 | Espacio / «listo» | ✓ | |
| 5 | «Apuesto veinte» | ✓ | Apuesta en mesa a los 0,50 / 0,77 / 0,73 s (tres intentos). |
| 6 | El otro: «igualo» | ✓ | |
| 7 | «Pido carta» y «enseño reina de picas» | ✓ | |
| 8 | Decir una carta ya visible | ✓ | Pantalla 1/2/3 correcta. |
| 9 | Los dos: «me planto» | ✓ | Showdown, auditoría y marcador correctos. |
| 10 | F2 | ✓ | Captura: `docs/user_study/hojas_rellenas/captura_F2.png` |
| 11 | F5 a F9 | ✗ | F6 (ruido en el micro): pulsé, esperé 20 s y no salió banner; la partida siguió. |
| 12 | P y X | ✓ | |

## 2. Latencias (F2, en ms)
| Etapa | p50 | p95 |
|---|---|---|
| Cara (MediaPipe) | 19 | 37 |
| Manos | 27 | 76 |
| Visión total por fotograma | 34 | 96 |
| VAD | 0,01 | 3,74 |
| ASR Vosk (por orden) | 148 | 277 |
| Fusión + máquina de estados | 0,27 | 0,55 |
| WebSocket | 5,89 | 19 |
| TTS primer sonido | 161 | 276 |
| **Total voz → pantalla** (n = 76 órdenes) | **780** | **960** |

Fotogramas por segundo: 24   CPU: 73 % (picos 100 %)   RAM: 2,4 GB   GPU: ninguna.
Criterio «p95 voz → pantalla < 1000 ms»: **cumplido** (960 ms). Muestras por orden: `results/parte_b_real/latencias_por_orden.csv`.

## 3. Fallos provocados
| Tecla | Qué hace | Segundos hasta el banner | ¿Siguió la partida? | Distinto de lo esperado |
|---|---|---|---|---|
| F5 | Corta la cámara | 1,4 | ☒ sí | Banner «Cámara desconectada. Reconectar»; índices «solo con voz y juego». |
| F6 | Ruido en el micro | no salió | ☒ sí | Ruido blanco al 8 % no cruzó el umbral. |
| F7 | Tapa la cara del asiento 2 | 1,8 | ☒ sí | Banner «Sin imagen fiable: uso solo voz» para el asiento 2. |
| F8 | Quita el micro | 3,9 | ☒ sí | Banner «Mucho ruido: usa el teclado»; siguió con teclado. |
| F9 | Imagen oscura | 2,2 | ☒ sí | Bajó la calidad de cara y manos. |

Capturas: `docs/user_study/hojas_rellenas/capturas_fallos/F5…F9.png`

## 4. Voz con micro real
Sin ruido:  tú 10 de 10   ·   el padre 9 de 10
Con música baja de fondo:  tú 8 de 10   ·   el padre 7 de 10

## 5. Notas
Error de terminal: ninguno. Aviso de MediaPipe y FutureWarning de torch (normales).
