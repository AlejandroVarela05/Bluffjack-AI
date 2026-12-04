# 13 · Vosk con gramática cerrada + parser determinista; LLM descartado para las órdenes

**Estado:** Aplicada (código); medición pendiente

## Contexto
El vocabulario es cerrado, un LLM añadiría segundos de latencia y podría inventar acciones (unidad 5.1).

## Alternativas consideradas
Vosk con gramática · faster-whisper + parser · LLM para entender órdenes.

## Decisión
Vosk con gramática como motor principal (n-best con confianza), faster-whisper solo para habla de mesa; la decisión final la confirma E3.

## Evidencia / dónde está
`modalities/audio/asr_vosk.py`, `command_parser.py`; E3 compara con whisper tiny/base. **E3 pendiente de voces de Piper.**
