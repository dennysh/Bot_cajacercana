"""Modelos de base de datos y operaciones CRUD para Caja Cercana ISP."""

import sqlite3
import logging
from typing import List, Optional, Tuple
from dataclasses import dataclass
from datetime import datetime

logger = logging.getLogger(__name__)


@dataclass
class Caja:
    """Modelo de datos para una caja ISP."""
    id: str
    nombre: str
    tipo: str
    lat: float
    lon: float
    direccion: Optional[str] = None
    estado: str = "operativa"
    prioridad: int = 1
    capacidad: int = 100
    updated_at: str = ""

    def to_dict(self) -> dict:
        """Convierte la caja a diccionario."""
        return {
            'id': self.id,
            'nombre': self.nombre,
            'tipo': self.tipo,
            'lat': self.lat,
            'lon': self.lon,
            'direccion': self.direccion,
            'estado': self.estado,
            'prioridad': self.prioridad,
            'capacidad': self.capacidad,
            'updated_at': self.updated_at
        }


@dataclass
class Consulta:
    """Modelo de datos para una consulta realizada."""
    id: Optional[int] = None
    telegram_user_id: str = ""
    user_lat: float = 0.0
    user_lon: float = 0.0
    caja_id: str = ""
    distancia_m: float = 0.0
    ts: str = ""

    def to_dict(self) -> dict:
        """Convierte la consulta a diccionario."""
        return {
            'id': self.id,
            'telegram_user_id': self.telegram_user_id,
            'user_lat': self.user_lat,
            'user_lon': self.user_lon,
            'caja_id': self.caja_id,
            'distancia_m': self.distancia_m,
            'ts': self.ts
        }


class DatabaseManager:
    """Gestor de base de datos para operaciones CRUD."""

    def __init__(self, db_path: str):
        """Inicializa el gestor de base de datos."""
        self.db_path = db_path
        self.init_database()

    def init_database(self) -> None:
        """Inicializa la base de datos con el esquema."""
        try:
            with sqlite3.connect(self.db_path) as conn:
                with open('src/db/schema.sql', 'r', encoding='utf-8') as f:
                    conn.executescript(f.read())
                self._migrar(conn)
                conn.commit()
            logger.info("Base de datos inicializada correctamente")
        except Exception as e:
            logger.error(f"Error al inicializar la base de datos: {e}")
            raise

    @staticmethod
    def _migrar(conn: sqlite3.Connection) -> None:
        """Agrega columnas nuevas a bases de datos ya existentes (CREATE IF NOT EXISTS no las añade)."""
        nuevas = {
            "caja_red": [("dist_medida_m", "REAL"), ("obs", "TEXT"), ("rol", "TEXT NOT NULL DEFAULT 'principal'"),
                         ("padre_caja_id", "TEXT"), ("splitter_salida", "INTEGER"),
                         ("fibra_tubo", "TEXT"), ("fibra_color", "TEXT")],
            "mangas": [("dist_medida_m", "REAL"), ("obs", "TEXT")],
        }
        for tabla, columnas in nuevas.items():
            existentes = {r[1] for r in conn.execute(f"PRAGMA table_info({tabla})")}
            if not existentes:  # la tabla no existe (base del bot original)
                continue
            for nombre, tipo in columnas:
                if nombre not in existentes:
                    conn.execute(f"ALTER TABLE {tabla} ADD COLUMN {nombre} {tipo}")

    def get_connection(self) -> sqlite3.Connection:
        """Obtiene una conexión a la base de datos."""
        return sqlite3.connect(self.db_path)

    def get_cajas_operativas(self) -> List[Caja]:
        """Obtiene todas las cajas operativas."""
        try:
            with self.get_connection() as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.execute(
                    "SELECT * FROM cajas WHERE estado = 'operativa' ORDER BY prioridad DESC"
                )
                return [Caja(**dict(row)) for row in cursor.fetchall()]
        except Exception as e:
            logger.error(f"Error al obtener cajas operativas: {e}")
            return []

    def get_caja_by_id(self, caja_id: str) -> Optional[Caja]:
        """Obtiene una caja por su ID."""
        try:
            with self.get_connection() as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.execute(
                    "SELECT * FROM cajas WHERE id = ?", (caja_id,)
                )
                row = cursor.fetchone()
                return Caja(**dict(row)) if row else None
        except Exception as e:
            logger.error(f"Error al obtener caja por ID {caja_id}: {e}")
            return None

    def search_cajas_by_name(self, search_term: str) -> List[Caja]:
        """Busca cajas por nombre o ID parcial."""
        try:
            with self.get_connection() as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.execute(
                    "SELECT * FROM cajas WHERE (id LIKE ? OR nombre LIKE ?) AND estado = 'operativa'",
                    (f"%{search_term}%", f"%{search_term}%")
                )
                return [Caja(**dict(row)) for row in cursor.fetchall()]
        except Exception as e:
            logger.error(f"Error al buscar cajas por nombre {search_term}: {e}")
            return []

    def insert_consulta(self, consulta: Consulta) -> bool:
        """Inserta una nueva consulta en la base de datos."""
        try:
            with self.get_connection() as conn:
                conn.execute(
                    """INSERT INTO consultas 
                       (telegram_user_id, user_lat, user_lon, caja_id, distancia_m, ts)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (consulta.telegram_user_id, consulta.user_lat, consulta.user_lon,
                     consulta.caja_id, consulta.distancia_m, consulta.ts)
                )
                conn.commit()
                return True
        except Exception as e:
            logger.error(f"Error al insertar consulta: {e}")
            return False

    def get_cajas_count(self) -> int:
        """Obtiene el número total de cajas operativas."""
        try:
            with self.get_connection() as conn:
                cursor = conn.execute(
                    "SELECT COUNT(*) FROM cajas WHERE estado = 'operativa'"
                )
                return cursor.fetchone()[0]
        except Exception as e:
            logger.error(f"Error al contar cajas: {e}")
            return 0

    def health_check(self) -> dict:
        """Verifica el estado de la base de datos."""
        try:
            with self.get_connection() as conn:
                cursor = conn.execute("SELECT COUNT(*) FROM cajas")
                total_cajas = cursor.fetchone()[0]
                
                cursor = conn.execute("SELECT COUNT(*) FROM cajas WHERE estado = 'operativa'")
                cajas_operativas = cursor.fetchone()[0]
                
                return {
                    'status': 'healthy',
                    'total_cajas': total_cajas,
                    'cajas_operativas': cajas_operativas,
                    'db_path': self.db_path
                }
        except Exception as e:
            logger.error(f"Error en health check: {e}")
            return {
                'status': 'error',
                'error': str(e),
                'db_path': self.db_path
            }
