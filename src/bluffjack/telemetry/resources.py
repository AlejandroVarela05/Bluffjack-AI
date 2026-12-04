"""Aquí mido el uso de recursos, que son la RAM del proceso, la CPU del sistema y la memoria de vídeo (panel
F2 y experimento E2). La función muestrear devuelve un diccionario con la memoria RAM usada por el proceso, la
memoria del sistema, el uso de CPU y, si hay una GPU NVIDIA, la memoria de vídeo ocupada.

Lo hago así porque mi portátil tiene 8 GB de RAM y 6 GB de VRAM, así que la memoria es el cuello de botella
del proyecto, y medirla me permite justificar los tres perfiles (full, light y cpu) con números reales y no
con estimaciones. Intento usar psutil y, si no está instalado, recurro a ctypes en Windows y a nvidia-smi para
la GPU, de modo que la medición nunca impida arrancar.
"""

from __future__ import annotations

import ctypes
import logging
import os
import shutil
import subprocess
import sys

log = logging.getLogger(__name__)


def _ram_proceso_mb() -> float | None:
    try:
        import psutil

        return psutil.Process(os.getpid()).memory_info().rss / 1e6
    except ImportError:
        pass
    if sys.platform == "win32":
        class _Contadores(ctypes.Structure):
            _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
        c = _Contadores()
        c.cb = ctypes.sizeof(c)
        proceso = ctypes.windll.kernel32.GetCurrentProcess()  # type: ignore[attr-defined]
        if ctypes.windll.psapi.GetProcessMemoryInfo(proceso, ctypes.byref(c), c.cb):  # type: ignore[attr-defined]
            return c.WorkingSetSize / 1e6
    return None


def _vram_mb() -> float | None:
    """Devuelvo la memoria de vídeo usada según nvidia-smi, o None si no hay GPU NVIDIA."""
    if shutil.which("nvidia-smi") is None:
        return None
    try:
        salida = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                                capture_output=True, text=True, timeout=2, check=True).stdout
        return float(salida.strip().splitlines()[0])
    except (subprocess.SubprocessError, ValueError, IndexError):
        return None


def muestrear() -> dict[str, float | None]:
    """Tomo una muestra de recursos, y los campos que no se pueden medir valen None en lugar de fallar."""
    cpu = None
    try:
        import psutil

        cpu = psutil.cpu_percent(interval=None)
    except ImportError:
        pass
    return {"ram_proceso_mb": _ram_proceso_mb(), "cpu_pct": cpu, "vram_mb": _vram_mb()}
