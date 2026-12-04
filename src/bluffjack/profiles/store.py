"""Aquí tengo el almacén de perfiles en SQLite local (secciones 7.11 y 18.7). Guardo y cargo, por nombre, lo
que el sistema ha aprendido de cada jugador, que es su nivel declarado y observado, la línea base de cada
señal, los pesos personales del modelo de farol y sus estadísticas de juego.

Lo hago así por varios motivos. Identifico al jugador por el nombre que dice o escribe al sentarse y nunca por
su cara, con lo que evito hacer reconocimiento facial, que sería identificación biométrica con más exigencias
legales. Solo se guarda algo si el jugador marcó "recuérdame", y sin esa casilla el jugador es temporal, vive
en memoria y no se escribe nada al terminar, que es privacidad por diseño (sección 11). Así mismo, el jugador
puede ver y borrar su perfil, ya que borrar elimina al jugador y todas sus filas. Por otro lado, SQLite viene
incluido en Python, de modo que no añade dependencias, y es un único archivo local, data/profiles.db, que Git
ignora. Por último, un perfil existente permite el arranque en caliente, en el que sus pesos guardados son el
punto de partida del modelo y la calibración dura 15 s en lugar de 30, aunque se recalibra igual porque el
pulso cambia de un día a otro.
"""

from __future__ import annotations

import json
import sqlite3
import time
import unicodedata
from pathlib import Path
from typing import Any


def normalizar_alias(alias: str) -> str:
    """Paso el alias a minúsculas y sin tildes, para que "Álex" y "alex" sean la misma persona al buscar."""
    t = unicodedata.normalize("NFD", alias.strip().lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


class PerfilStore:
    """Accedo a profiles.db usando una conexión por llamada, para que sea seguro entre hilos."""

    def __init__(self, ruta: Path | str) -> None:
        self.ruta = Path(ruta)
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        self.crear_tablas()

    def _con(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.ruta)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        return con

    # A partir de aquí va el esquema.
    def crear_tablas(self) -> None:
        """Creo las cuatro tablas de la sección 18.7, que son players, stats, model y baseline."""
        with self._con() as con:
            con.executescript("""
                CREATE TABLE IF NOT EXISTS players (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    alias TEXT NOT NULL,
                    alias_norm TEXT NOT NULL UNIQUE,
                    nivel_declarado TEXT NOT NULL,
                    recuerdame INTEGER NOT NULL DEFAULT 1,
                    creado REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS stats (
                    id INTEGER PRIMARY KEY REFERENCES players(id) ON DELETE CASCADE,
                    manos INTEGER NOT NULL DEFAULT 0,
                    pct_faroles REAL NOT NULL DEFAULT 0,
                    agresividad REAL NOT NULL DEFAULT 0,
                    latencia_media REAL NOT NULL DEFAULT 0,
                    habitos_habla TEXT NOT NULL DEFAULT '{}',
                    aciertos_sistema INTEGER NOT NULL DEFAULT 0,
                    n_evaluados INTEGER NOT NULL DEFAULT 0,
                    actualizado REAL NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS model (
                    id INTEGER PRIMARY KEY REFERENCES players(id) ON DELETE CASCADE,
                    pesos TEXT NOT NULL,
                    n_eventos INTEGER NOT NULL DEFAULT 0,
                    nivel_observado TEXT,
                    actualizado REAL NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS baseline (
                    id INTEGER NOT NULL REFERENCES players(id) ON DELETE CASCADE,
                    rasgo TEXT NOT NULL,
                    mediana REAL NOT NULL,
                    mad REAL NOT NULL,
                    actualizado REAL NOT NULL,
                    PRIMARY KEY (id, rasgo));
            """)

    # A partir de aquí van los jugadores.
    def _id(self, con: sqlite3.Connection, alias: str) -> int | None:
        fila = con.execute("SELECT id FROM players WHERE alias_norm = ?", (normalizar_alias(alias),)).fetchone()
        return int(fila["id"]) if fila else None

    def existe(self, alias: str) -> bool:
        with self._con() as con:
            return self._id(con, alias) is not None

    def obtener_o_crear(self, alias: str, nivel: str, recordar: bool) -> dict[str, Any] | None:
        """Devuelvo el perfil, ya sea existente o nuevo, y si recordar es False y no existe, no escribo nada y
        devuelvo None.
        """
        with self._con() as con:
            pid = self._id(con, alias)
            if pid is None:
                if not recordar:
                    return None
                cur = con.execute(
                    "INSERT INTO players (alias, alias_norm, nivel_declarado, recuerdame, creado) VALUES (?,?,?,?,?)",
                    (alias.strip(), normalizar_alias(alias), nivel, 1, time.time()))
                pid = int(cur.lastrowid)
                con.execute("INSERT INTO stats (id) VALUES (?)", (pid,))
        return self.perfil(alias)

    def perfil(self, alias: str) -> dict[str, Any] | None:
        """Devuelvo todo lo guardado de un jugador en un diccionario, o None si no existe."""
        with self._con() as con:
            pid = self._id(con, alias)
            if pid is None:
                return None
            jugador = dict(con.execute("SELECT * FROM players WHERE id=?", (pid,)).fetchone())
            stats = dict(con.execute("SELECT * FROM stats WHERE id=?", (pid,)).fetchone())
            stats["habitos_habla"] = json.loads(stats["habitos_habla"])
            fila_modelo = con.execute("SELECT * FROM model WHERE id=?", (pid,)).fetchone()
            base = {r["rasgo"]: {"mediana": r["mediana"], "mad": r["mad"]}
                    for r in con.execute("SELECT * FROM baseline WHERE id=?", (pid,))}
        modelo = None
        if fila_modelo:
            modelo = {"beta": json.loads(fila_modelo["pesos"]), "n_eventos": fila_modelo["n_eventos"],
                      "nivel_observado": fila_modelo["nivel_observado"]}
        return {"jugador": jugador, "stats": stats, "modelo": modelo, "linea_base": base}

    def cargar_modelo(self, alias: str) -> dict[str, Any] | None:
        p = self.perfil(alias)
        return p["modelo"] if p else None

    def cargar_linea_base(self, alias: str) -> dict[str, Any]:
        p = self.perfil(alias)
        return p["linea_base"] if p else {}

    # A partir de aquí va la escritura, que solo ocurre si existe el perfil.
    def guardar_modelo(self, alias: str, pesos: list[float], n_eventos: int, nivel_observado: str | None) -> None:
        with self._con() as con:
            pid = self._id(con, alias)
            if pid is None:
                return          # el perfil no existe, es un jugador temporal, así que no guardo nada
            con.execute(
                "INSERT INTO model (id, pesos, n_eventos, nivel_observado, actualizado) VALUES (?,?,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET pesos=excluded.pesos, n_eventos=excluded.n_eventos, "
                "nivel_observado=excluded.nivel_observado, actualizado=excluded.actualizado",
                (pid, json.dumps(pesos), n_eventos, nivel_observado, time.time()))

    def guardar_linea_base(self, alias: str, base: dict[str, dict[str, float]]) -> None:
        with self._con() as con:
            pid = self._id(con, alias)
            if pid is None:
                return
            for rasgo, v in base.items():
                con.execute(
                    "INSERT INTO baseline (id, rasgo, mediana, mad, actualizado) VALUES (?,?,?,?,?) "
                    "ON CONFLICT(id, rasgo) DO UPDATE SET mediana=excluded.mediana, mad=excluded.mad, "
                    "actualizado=excluded.actualizado",
                    (pid, rasgo, v["mediana"], v["mad"], time.time()))

    def guardar_stats(self, alias: str, s: dict[str, Any]) -> None:
        with self._con() as con:
            pid = self._id(con, alias)
            if pid is None:
                return
            con.execute(
                "UPDATE stats SET manos=?, pct_faroles=?, agresividad=?, latencia_media=?, habitos_habla=?, "
                "aciertos_sistema=?, n_evaluados=?, actualizado=? WHERE id=?",
                (s["manos"], s["pct_faroles"], s["agresividad"], s["latencia_media"],
                 json.dumps(s.get("habitos_habla", {})), s.get("aciertos_sistema", 0), s.get("n_evaluados", 0),
                 time.time(), pid))

    def todos_stats(self) -> list[dict[str, Any]]:
        """Devuelvo las estadísticas de todos los perfiles, para normalizar el radar frente al resto."""
        with self._con() as con:
            filas = con.execute("SELECT p.alias, s.* FROM stats s JOIN players p ON p.id = s.id").fetchall()
        resultado = []
        for f in filas:
            d = dict(f)
            d["habitos_habla"] = json.loads(d["habitos_habla"])
            resultado.append(d)
        return resultado

    # A partir de aquí va el borrado.
    def borrar(self, alias: str) -> bool:
        """Elimino al jugador y todas sus filas, y las tablas hijas caen en cascada, y devuelvo si existía."""
        with self._con() as con:
            pid = self._id(con, alias)
            if pid is None:
                return False
            con.execute("DELETE FROM players WHERE id = ?", (pid,))
            return True

    def borrar_todo(self) -> None:
        with self._con() as con:
            con.execute("DELETE FROM players")
