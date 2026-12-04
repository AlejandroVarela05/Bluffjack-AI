"""Aquí están los componentes de modalidad, que en W3C MMI se llaman Modality Components. Cada uno percibe o
emite, y obedece el ciclo Prepare, Start, Cancel y Status de runtime/lifecycle.py. Ninguno toma decisiones de
juego, ya que solo publican eventos en el bus.
"""
