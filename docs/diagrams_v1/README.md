# Diagramas v1 (idea original)

Reconstrucción de los diagramas de la **idea original**, antes de la revisión crítica del 16-17/11/2026. Se conservan tal cual para poder **explicar los cambios v1 → v2**
(ver `../design_changes.md`).

> Estos archivos son una **reconstrucción** a partir de la descripción de la idea original. El profesor dio su visto bueno a que se elaboraran así (según indicó el autor); si se conservan los originales enseñados en clase, pueden guardarse junto a estos.

## Arquitectura v1 (monolítica)

```mermaid
flowchart LR
    CAM[Cámara 1080p 60 fps por wifi] --> PIPE[Pipeline único: caras, pose 33 puntos, unidades de acción]
    MIC[Micrófono] --> ASR[wav2vec2 de ehcalabres + ASR libre]
    PIPE --> SCORE["Porcentajes: % Miente, % Exageración, % Nerviosismo"]
    ASR --> SCORE
    SCORE --> UI[Interfaz de escritorio PySide6]
    HUMANO["Un humano dice «Podéis mirar las cartas»"] --> UI
```

## Flujo v1

```mermaid
flowchart LR
    A[Repartir] --> B[Decir «podéis mirar»] --> C[Apuestas] --> D[Mostrar cartas] --> E[Ganador]
```

Sin ramas de error, sin consentimiento, sin auditoría contra la verdad, sin modo degradado.
