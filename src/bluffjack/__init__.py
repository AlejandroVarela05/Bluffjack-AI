"""BluffJack-AI es un crupier virtual multimodal para una partida de cartas de farol entre dos personas. Para
empezar, dejo aquí la versión del paquete y un pequeño resumen de cómo está organizado el código. Lo organicé
siguiendo el estándar W3C MMI que vimos en el tema 2.3, con un gestor de interacción que solo decide
(interaction), componentes de modalidad que solo perciben o emiten (modalities), un componente de datos con el
estado y los modelos (game e inference), un marco de ejecución común (runtime) y una vista web (web y
frontend).
"""

__version__ = "0.1.0"
