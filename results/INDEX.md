# Índice de resultados

Generado por `python -m experiments.report`. Cifras de la última ejecución correcta de cada experimento.

## E1
- Carpeta: `results/E1/2026-11-18_013843_nogit`
- **ventanas_totales** = 249
- **ventanas_descartadas_por_referencia_invalida** = 36
- **mae_green** = 6.675 (IC 5.288–8.249), n = 213
- **rmse_green** = 12.61, n = 213
- **pearson_green** = 0.7857, n = 213
- **mae_chrom** = 4.733 (IC 3.975–5.619), n = 213
- **rmse_chrom** = 7.647, n = 213
- **pearson_chrom** = 0.898, n = 213
- **mae_ica** = 8.526 (IC 6.764–10.51), n = 213
- **rmse_ica** = 16.36, n = 213
- **pearson_ica** = 0.6382, n = 213
- **mae_pos** = 5.169 (IC 4.192–6.222), n = 213
- **rmse_pos** = 9.48, n = 213
- **pearson_pos** = 0.8468, n = 213
- **mae_pos_snr** = 5.369 (IC 4.433–6.367), n = 213
- **rmse_pos_snr** = 9.214, n = 213
- **pearson_pos_snr** = 0.8567, n = 213
- **mae_pos_snr_kalman** = 4.062 (IC 3.501–4.674), n = 213
- **rmse_pos_snr_kalman** = 6.036, n = 213
- **pearson_pos_snr_kalman** = 0.9491, n = 213
- **criterio_nuestro_le_pos_en_mae** = 1

## E2
- Carpeta: `results/E2/2026-11-17_192934_nogit`
- **fusion_maquina_p50_ms** = 0.2524, n = 2000
- **fusion_maquina_p95_ms** = 0.3587 (IC 0.3396–0.3774), n = 2000
- **websocket_ida_vuelta_p50_ms** = 1.053, n = 200
- **websocket_ida_vuelta_p95_ms** = 1.666 (IC 1.491–1.904), n = 200
- **ram_proceso_mb** = 170.8
- **criterio_orden_reflejada_p95_lt_1000ms_parte_software** = 1
- ⚠ *alcance*: Solo la parte de SOFTWARE (fusión, máquina de estados y WebSocket en el mismo proceso, sin red real ni navegador). Pendiente de medir con hardware: cara, manos, rPPG, VAD, ASR, TTS y pintado en el navegador.

## E3
- Carpeta: `results/E3/2026-11-18_022128_nogit`
- **vosk_gramatica_acierto_sin_ruido** = 0.9219 (IC 0.8854–0.9583), n = 192
- **vosk_gramatica_acierto_con_ruido** = 0.9201 (IC 0.8976–0.941), n = 576
- **vosk_gramatica_latencia_p95_ms** = 34.8, n = 768
- **whisper_base_acierto_sin_ruido** = 0.526 (IC 0.4531–0.599), n = 192
- **whisper_base_acierto_con_ruido** = 0.5104 (IC 0.4688–0.5521), n = 576
- **whisper_base_latencia_p95_ms** = 863, n = 768
- **whisper_tiny_acierto_sin_ruido** = 0.4896 (IC 0.4219–0.5573), n = 192
- **whisper_tiny_acierto_con_ruido** = 0.4219 (IC 0.3837–0.4635), n = 576
- **whisper_tiny_latencia_p95_ms** = 833.7, n = 768
- **cartas_erroneas_que_piden_confirmacion** = 1, n = 3

## E3c
- Carpeta: `results/E3c/2026-12-02_221348_nogit`
- ⚠ *limitacion*: La verdad es quien tiene el turno, una orden dicha fuera de turno cuenta como error. Pocos hablantes.
- **acierto_labios_solo (órdenes con ambas fuentes)** = 0.8605 (IC 0.8081–0.9128), n = 172
- **acierto_voz_solo (órdenes con ambas fuentes)** = 0.8895 (IC 0.8372–0.936), n = 172
- **acierto_fusion (órdenes con ambas fuentes)** = 0.9593 (IC 0.9244–0.9826), n = 172
- **criterio_fusion_ge_cada_fuente** = 1

## E4
- Carpeta: `results/E4/2026-11-17_220413_nogit`
- **mfcc_svm_macroF1** = 0.6898, n = 208
- **mfcc_svm_AUC** = 0.9111 (IC 0.8735–0.9481), n = 208
- **mfcc_svm_ECE** = 0.1551, n = 208
- **egemaps_logistica_macroF1** = 0.8359, n = 208
- **egemaps_logistica_AUC** = 0.9394 (IC 0.9055–0.9679), n = 208
- **egemaps_logistica_ECE** = 0.1293, n = 208
- **egemaps_boosting_macroF1** = 0.8433, n = 208
- **egemaps_boosting_AUC** = 0.9518 (IC 0.9221–0.9726), n = 208
- **egemaps_boosting_ECE** = 0.08127, n = 208
- **criterio_ECE_lt_0_1_y_AUC_gt_0_5** = 1
- ⚠ *dominio*: RAVDESS son actores ingleses actuando: el acierto NO se traslada directamente a jugadores españoles hablando (E4b lo mediría).

## E5
- Carpeta: `results/E5/2026-12-01_193000_nogit`
- ⚠ *ventana_de_acierto_s*: 0.0-3.5 s desde el instante t_s del CSV
- ⚠ *protocolo*: corregido: gestos comparados por su instante de INICIO, pautas asignadas según el código de cada detector, estado de voz tomado del guion (VAD de oráculo) y detector de tragar saliva conectado al pipeline.
- ⚠ *exploratorio*: AUC por rasgo POST HOC (6 rasgos a la vez, puede haber casualidades); el AUC declarado de antemano es el de SPARC.
- ⚠ *limitacion*: Una sola persona (el autor), sin ajustar umbrales: no se puede afirmar que generalicen.
- **pautas_excluidas_por_error_del_autor** = 0, n = 24
- **empuje_fichas_aciertos** = 21
- **empuje_fichas_pautas** = 24
- **empuje_fichas_falsos_positivos** = 8
- **empuje_fichas_precision** = 0.7241
- **empuje_fichas_recall** = 0.875
- **empuje_fichas_f1** = 0.7925
- **empuje_fichas_f1_por_publicacion** = 0
- **fp_por_min_empuje_fichas_B1_reposo** = 0
- **auc_empuje_seguro_vs_titubeante** = 0.4921, n = 16
- **auc_exploratorio_duracion** = 0.764, n = 21
- **auc_exploratorio_vel_max** = 0.391, n = 21
- **auc_exploratorio_submov** = 0.723, n = 21
- **auc_exploratorio_sparc** = 0.364, n = 21
- **auc_exploratorio_pausa** = 0.591, n = 21
- **auc_exploratorio_retrocede** = 0.418, n = 21

## E6
- Carpeta: `results/E6/2026-12-02_221349_nogit`
- **AUC_solo_juego (referencia tonta)** = 0.6611 (IC 0.544–0.7738), n = 90
- **Brier_solo_juego (referencia tonta)** = 0.2214, n = 90
- **AUC_juego + cara** = 0.7066 (IC 0.5928–0.8085), n = 90
- **Brier_juego + cara** = 0.2195, n = 90
- **AUC_juego + manos_empuje** = 0.6155 (IC 0.4952–0.7312), n = 90
- **Brier_juego + manos_empuje** = 0.2388, n = 90
- **AUC_juego + cuello** = 0.7343 (IC 0.6244–0.8326), n = 90
- **Brier_juego + cuello** = 0.2158, n = 90
- **AUC_juego + voz_habla** = 0.6749 (IC 0.5556–0.7899), n = 90
- **Brier_juego + voz_habla** = 0.2271, n = 90
- **AUC_juego + embedding** = 0.6611 (IC 0.544–0.7738), n = 90
- **Brier_juego + embedding** = 0.2214, n = 90
- **AUC_todos sin embedding** = 0.6289 (IC 0.5115–0.7397), n = 90
- **Brier_todos sin embedding** = 0.2367, n = 90
- **AUC_todos con embedding** = 0.6289 (IC 0.5115–0.7397), n = 90
- **Brier_todos con embedding** = 0.2367, n = 90
- **AUC_azar** = 0.5
- **p_permutacion_modelo_completo** = 0.01598, n = 1000
- **aporte_biometrico_AUC_menos_referencia_tonta** = -0.03216

## E7
- Carpeta: `results/E7/2026-11-17_192938_nogit`
- **escenarios_total** = 10
- **escenarios_recuperados** = 10, n = 10
- **porcentaje_recuperados** = 100, n = 10
- **tiempo_maximo_hasta_aviso_s** = 1.1, n = 3
- **reinicios_necesarios** = 0
- ⚠ *alcance*: Inyección con eventos simulados sobre los componentes reales (nivel software, reloj simulado). Falta repetirla en directo con el hardware real (F5-F9).

## E8
- Carpeta: `results/E8/2026-12-03_004916_nogit`
- **tareas_completadas_sin_ayuda_pct** = 76.67 (IC 60–90), n = 30
- **criterio_exito_ge_80pct** = 0
- **SUS_media** = 71 (IC 69–73), n = 5
- **criterio_SUS_ge_68** = 1
- **seq_t1_media** = 5.4, n = 5
- **seq_t2_media** = 4.6, n = 5
- **seq_t3_media** = 5.8, n = 5
- **seq_t4_media** = 5.6, n = 5
- **seq_t5_media** = 3.2, n = 5
- **seq_t6_media** = 6, n = 5

## E9
- Carpeta: `results/E9/2026-11-18_022006_nogit`
- ⚠ *calentamiento*: Modelo calentado antes de medir; la ejecución previa sin calentar se conserva en results/E9/.
- **porcentaje_mostrado_es_del_llm** = 96.67, n = 60
- **porcentaje_del_llm_que_menciona_una_carta** = 100, n = 58
- **resumenes_totales** = 60
- **porcentaje_con_dato_inventado_antes_de_verificar** = 3.333, n = 60
- **porcentaje_rechazados** = 3.333, n = 60
- **timeouts_o_sin_respuesta** = 0, n = 60
- **latencia_p50_s** = 0.7215, n = 60
- **latencia_p95_s** = 0.7655, n = 60
- **datos_falsos_mostrados** = 0, n = 60
- **criterio_cero_datos_falsos_mostrados** = 1

## Ejecuciones fallidas o saltadas (trabajo no visible)

- `E1/2026-11-17_192934_nogit` → **skipped**: UBFC-rPPG no encontrado en C:\Users\Alejandro Varela\Documents\Proyecto_Final_Lunes\bluffjack-ai\data\datasets\UBFC-rPPG\DATASET_2 (hacen falta ≥ 4 sujetos). Descárgalo de la web oficial de UBFC-rPPG.
- `E2/2026-11-17_192228_nogit` → **failed**: Traceback (most recent call last):   File "C:\Users\Alejandro Varela\AppData\Local\Programs\Python\Python312\Lib\shutil.py", line 633, in _rmtree_unsafe     os.unlink(fullname) PermissionError: [WinEr
- `E3/2026-11-17_192936_nogit` → **skipped**: Faltan los audios sintéticos en C:\Users\Alejandro Varela\Documents\Proyecto_Final_Lunes\bluffjack-ai\data\synthetic_commands: ejecuta scripts/make_synthetic_commands.py (necesita voces de Piper).
- `E3c/2026-11-17_192937_nogit` → **skipped**: Hay 1 sesión(es), pero el análisis de hablante exige registros con 'labios' y 'similitud_voz' por orden; esos campos solo existen en sesiones en directo con el hardware completo (no en el modo repetic
- `E3c/2026-11-18_015851_nogit` → **skipped**: Hacen falta ≥ 20 órdenes de voz atribuidas con 2 asientos en data/sessions/ (hay 0). Juega sesiones EN DIRECTO con micrófono y cámara reales: el modo repetición no genera estas puntuaciones.
- `E4/2026-11-17_192938_nogit` → **skipped**: RAVDESS no encontrado en C:\Users\Alejandro Varela\Documents\Proyecto_Final_Lunes\bluffjack-ai\data\datasets\RAVDESS (hacen falta los 1440 audios de voz). Descarga Audio_Speech_Actors_01-24.zip de Zen
- `E4/2026-11-17_220400_nogit` → **failed**: Traceback (most recent call last):   File "C:\Users\Alejandro Varela\Documents\Proyecto_Final_Lunes\bluffjack-ai\experiments\runner.py", line 142, in ejecutar     funcion(ctx)   File "C:\Users\Alejand
- `E5/2026-11-17_192938_nogit` → **skipped**: Falta la grabación D2-mini (D2_P01_luzN.mp4 y D2_cues.csv en C:\Users\Alejandro Varela\Documents\Proyecto_Final_Lunes\bluffjack-ai\data\D2_mini). Se graba una vez (~25 min) siguiendo el audio de pauta
- `E5/2026-11-18_015853_nogit` → **skipped**: Falta la grabación D2-mini (D2_P01_luzN.mp4, D2_cues.csv y D2_blocks.csv en C:\Users\Alejandro Varela\Documents\Proyecto_Final_Lunes\bluffjack-ai\data\D2_mini). Se graba una vez (~25 min) siguiendo el
- `E6/2026-11-17_192938_nogit` → **skipped**: Hacen falta ≥ 40 eventos etiquetados de ≥ 2 jugadores y con las dos clases (hay 0). Juega más partidas con amigos (el showdown etiqueta cada mano).
- `E6/2026-11-18_015853_nogit` → **skipped**: Hacen falta ≥ 40 eventos etiquetados de ≥ 2 jugadores y con las dos clases (hay 0). Juega más partidas con amigos (el showdown etiqueta cada mano).
- `E8/2026-11-17_192938_nogit` → **skipped**: Faltan los CSV del estudio en C:\Users\Alejandro Varela\Documents\Proyecto_Final_Lunes\bluffjack-ai\docs\user_study\datos (observaciones.csv y cuestionarios.csv).
- `E8/2026-11-18_015850_nogit` → **skipped**: Los CSV del estudio están vacíos: todavía no hay sesiones con personas ajenas al grupo.
- `E9/2026-11-17_192938_nogit` → **skipped**: Ollama no responde en localhost:11434 (instálalo y ejecuta `ollama pull qwen2.5:3b`).
- `E9/2026-11-18_021956_nogit` → **failed**: Traceback (most recent call last):   File "C:\Users\Alejandro Varela\Documents\Proyecto_Final_Lunes\bluffjack-ai\experiments\runner.py", line 142, in ejecutar     funcion(ctx)   File "C:\Users\Alejand
