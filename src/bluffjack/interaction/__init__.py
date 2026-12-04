"""Aquí tengo el gestor de interacción, que en W3C MMI se llama Interaction Manager y es donde vive lo que
decide. Contiene la máquina de estados del juego, la fusión de órdenes, las políticas de degradación y el plan
de fisión, que determina qué dice el narrador y cuándo. Por otro lado, los componentes de modalities solo
perciben o emiten, y nunca toman decisiones de juego.
"""
