# 17 · Perfil por nombre y no por cara

**Estado:** Aplicada

## Contexto
Reconocer a la persona por su cara sería identificación biométrica con más exigencias legales.

## Alternativas consideradas
Reconocimiento facial · nombre dicho o escrito con «recuérdame».

## Decisión
El perfil se carga por el nombre y solo se guarda con «recuérdame»; se puede ver y borrar.

## Evidencia / dónde está
`profiles/store.py` + tests (sin «recuérdame» no se guarda nada).
