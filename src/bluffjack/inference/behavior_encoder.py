"""Aquí defino el encoder autosupervisado del comportamiento (sección 5.15 A), tanto la red como su uso en
inferencia. Defino dos redes pequeñas, una convolucional temporal y un transformer, que convierten una ventana
de 4 s (65 señales por 120 fotogramas) en un embedding de 16 números, y un envoltorio para usarlo sin
entrenar. También incluyo un codificador PCA, que es la versión lineal, como control honesto.

Lo hago así porque el problema de fondo es que habrá pocas etiquetas, unas 200 o 300 decisiones con su verdad
del showdown, pero muchísimos datos sin etiquetar, ya que cada minuto de partida son miles de fotogramas. Una
red entrenada con etiquetas memorizaría ruido, mientras que una red entrenada sin etiquetas puede aprender
cómo se mueve la gente. El entrenamiento es autosupervisado, con la misma idea que wav2vec (tema 5.1), de modo
que tapo el 30 % de los fotogramas de cada ventana, en bloques, y la red aprende a reconstruir lo que falta, y
para reconstruirlo tiene que entender la dinámica normal del comportamiento. Además, la definición de la red
vive aquí y training/train_encoder.py la importa, para no duplicarla. Por otro lado, si PyTorch o los pesos no
están disponibles, CodificadorComportamiento devuelve None y el bloque de embedding se marca como ausente, así
que el sistema sigue funcionando sin él.
"""

from __future__ import annotations

import logging
from pathlib import Path

import numpy as np

from bluffjack.inference.schema import N_SENALES

log = logging.getLogger(__name__)

N_FOTOGRAMAS = 120      # ventana de 4 s a 30 Hz
DIM_EMBEDDING = 16
CANALES = 64

try:  # PyTorch es opcional y, sin él, todo lo demás funciona
    import torch
    from torch import nn

    TORCH_OK = True
except ImportError:  # pragma: no cover
    TORCH_OK = False


if TORCH_OK:

    class EncoderConv(nn.Module):
        """Encoder convolucional temporal con 3 bloques de dilatación 1, 2 y 4, lo que da un campo receptivo
        amplio con pocos parámetros.
        """

        def __init__(self, n_senales: int = N_SENALES, canales: int = CANALES, dim: int = DIM_EMBEDDING) -> None:
            super().__init__()
            capas: list[nn.Module] = []
            entrada = n_senales
            for dilatacion in (1, 2, 4):
                # El padding igual a la dilatación por 2, con un núcleo de 5, mantiene la longitud temporal, y
                # eso hace falta para poder reconstruir.
                capas += [nn.Conv1d(entrada, canales, kernel_size=5, dilation=dilatacion, padding=2 * dilatacion),
                          nn.GELU()]
                entrada = canales
            self.bloques = nn.Sequential(*capas)
            self.a_embedding = nn.Linear(canales, dim)

        def forward(self, x: "torch.Tensor") -> tuple["torch.Tensor", "torch.Tensor"]:
            """Recibo x con la forma lote, señales y tiempo, y devuelvo el embedding (lote por 16) y el mapa
            de rasgos (lote, canales y tiempo).
            """
            mapa = self.bloques(x)
            return self.a_embedding(mapa.mean(dim=2)), mapa      # media global en el tiempo, que deja 16 números

    class EncoderTransformer(nn.Module):
        """Variante con un transformer pequeño, de 2 capas, dimensión 64 y 4 cabezas, para compararlas en E6.
        """

        def __init__(self, n_senales: int = N_SENALES, canales: int = CANALES, dim: int = DIM_EMBEDDING,
                     longitud: int = N_FOTOGRAMAS) -> None:
            super().__init__()
            self.proyeccion = nn.Linear(n_senales, canales)
            self.posicion = nn.Parameter(torch.zeros(1, longitud, canales))   # aprende la posición en el tiempo
            capa = nn.TransformerEncoderLayer(d_model=canales, nhead=4, dim_feedforward=2 * canales,
                                              batch_first=True, dropout=0.0)
            self.transformer = nn.TransformerEncoder(capa, num_layers=2)
            self.a_embedding = nn.Linear(canales, dim)

        def forward(self, x: "torch.Tensor") -> tuple["torch.Tensor", "torch.Tensor"]:
            h = self.proyeccion(x.transpose(1, 2)) + self.posicion[:, : x.shape[2]]
            h = self.transformer(h)                                 # forma lote, tiempo y canales
            return self.a_embedding(h.mean(dim=1)), h.transpose(1, 2)

    class Decodificador(nn.Module):
        """Decodificador simétrico que reconstruye las señales a partir del mapa de rasgos y del embedding."""

        def __init__(self, n_senales: int = N_SENALES, canales: int = CANALES, dim: int = DIM_EMBEDDING) -> None:
            super().__init__()
            self.desde_embedding = nn.Linear(dim, canales)      # el embedding se difunde a todos los instantes
            self.capas = nn.Sequential(
                nn.Conv1d(canales, canales, kernel_size=5, padding=2), nn.GELU(),
                nn.Conv1d(canales, n_senales, kernel_size=5, padding=2))

        def forward(self, mapa: "torch.Tensor", embedding: "torch.Tensor") -> "torch.Tensor":
            return self.capas(mapa + self.desde_embedding(embedding).unsqueeze(-1))

    class Autoencoder(nn.Module):
        """Junto el encoder y el decodificador, y es lo que se entrena tapando fotogramas."""

        def __init__(self, tipo: str = "conv") -> None:
            super().__init__()
            self.encoder = EncoderConv() if tipo == "conv" else EncoderTransformer()
            self.decodificador = Decodificador()
            self.tipo = tipo

        def forward(self, x: "torch.Tensor") -> tuple["torch.Tensor", "torch.Tensor"]:
            embedding, mapa = self.encoder(x)
            return self.decodificador(mapa, embedding), embedding

    def contar_parametros(modelo: "nn.Module") -> int:
        return sum(p.numel() for p in modelo.parameters())


class CodificadorPCA:
    """Es la versión lineal, que uso como control honesto, y proyecta la ventana aplanada a 16 componentes con
    SVD.
    """

    def __init__(self, dim: int = DIM_EMBEDDING) -> None:
        self.dim = dim
        self.media: np.ndarray | None = None
        self.componentes: np.ndarray | None = None

    def ajustar(self, ventanas: np.ndarray) -> CodificadorPCA:
        X = ventanas.reshape(len(ventanas), -1)
        self.media = X.mean(axis=0)
        # Uso la SVD económica, en la que las filas de Vt son las direcciones de máxima varianza.
        _, _, vt = np.linalg.svd(X - self.media, full_matrices=False)
        self.componentes = vt[: self.dim]
        return self

    def codificar(self, ventanas: np.ndarray) -> np.ndarray:
        assert self.media is not None and self.componentes is not None, "ajusta el PCA antes de usarlo"
        X = ventanas.reshape(len(ventanas), -1) - self.media
        return X @ self.componentes.T

    def error_reconstruccion(self, ventanas: np.ndarray) -> float:
        """Calculo el error cuadrático medio de proyectar y reconstruir, para compararlo con el encoder en E6.
        """
        assert self.media is not None and self.componentes is not None
        X = ventanas.reshape(len(ventanas), -1) - self.media
        rec = (X @ self.componentes.T) @ self.componentes
        return float(np.mean((X - rec) ** 2))


class CodificadorComportamiento:
    """Envoltorio de inferencia que carga los pesos entrenados y devuelve embeddings de 16 números."""

    def __init__(self) -> None:
        self.modelo = None
        self.dispositivo = "cpu"

    @property
    def disponible(self) -> bool:
        return self.modelo is not None

    def cargar(self, ruta_pesos: Path, dispositivo: str = "cpu") -> bool:
        """Devuelvo False, sin lanzar ningún error, si falta PyTorch o el archivo, y entonces el bloque queda
        ausente.
        """
        if not TORCH_OK or not Path(ruta_pesos).exists():
            log.warning("Sin encoder de comportamiento (%s): el bloque embedding quedará ausente", ruta_pesos)
            return False
        guardado = torch.load(ruta_pesos, map_location=dispositivo, weights_only=True)
        modelo = Autoencoder(guardado.get("tipo", "conv"))
        modelo.load_state_dict(guardado["estado"])
        self.modelo = modelo.encoder.to(dispositivo).eval()
        self.dispositivo = dispositivo
        return True

    def codificar(self, ventanas: np.ndarray) -> np.ndarray | None:
        """Recibo las ventanas, con forma N por 65 por 120 y ya normalizadas con la línea base, y devuelvo un
        array de N por 16 o None.
        """
        if self.modelo is None:
            return None
        with torch.no_grad():
            x = torch.as_tensor(ventanas, dtype=torch.float32, device=self.dispositivo)
            emb, _ = self.modelo(x)
        return emb.cpu().numpy()
