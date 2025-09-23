"""Script para cargar datos de ejemplo en la base de datos."""

import sqlite3
import logging
from typing import List
from .models import DatabaseManager, Caja

logger = logging.getLogger(__name__)

# Datos de ejemplo de cajas en Ecuador
CAJAS_EJEMPLO = [
    # Quito
    Caja(
        id="Q001",
        nombre="Caja Central Quito",
        tipo="Principal",
        lat=-0.1807,
        lon=-78.4678,
        direccion="Av. Amazonas y Colón, Quito",
        estado="operativa",
        prioridad=5,
        capacidad=500
    ),
    Caja(
        id="Q002",
        nombre="Caja Norte Quito",
        tipo="Secundaria",
        lat=-0.1207,
        lon=-78.4678,
        direccion="Av. 6 de Diciembre y Naciones Unidas, Quito",
        estado="operativa",
        prioridad=3,
        capacidad=300
    ),
    Caja(
        id="Q003",
        nombre="Caja Sur Quito",
        tipo="Secundaria",
        lat=-0.2407,
        lon=-78.4678,
        direccion="Av. Simón Bolívar y Panamericana Sur, Quito",
        estado="operativa",
        prioridad=3,
        capacidad=250
    ),
    
    # Cuenca
    Caja(
        id="C001",
        nombre="Caja Central Cuenca",
        tipo="Principal",
        lat=-2.9001,
        lon=-79.0059,
        direccion="Calle Larga y Gran Colombia, Cuenca",
        estado="operativa",
        prioridad=4,
        capacidad=400
    ),
    Caja(
        id="C002",
        nombre="Caja Norte Cuenca",
        tipo="Secundaria",
        lat=-2.8801,
        lon=-79.0059,
        direccion="Av. 12 de Abril y Av. Solano, Cuenca",
        estado="operativa",
        prioridad=2,
        capacidad=200
    ),
    
    # Morona Santiago
    Caja(
        id="M001",
        nombre="Caja Macas",
        tipo="Principal",
        lat=-2.3167,
        lon=-78.1167,
        direccion="Av. Amazonas y Soasti, Macas",
        estado="operativa",
        prioridad=3,
        capacidad=150
    ),
    
    # Caja en falla para testing
    Caja(
        id="Q999",
        nombre="Caja Prueba Fallida",
        tipo="Secundaria",
        lat=-0.2007,
        lon=-78.5000,
        direccion="Zona de Pruebas, Quito",
        estado="falla",
        prioridad=1,
        capacidad=100
    )
]


def seed_database(db_path: str) -> bool:
    """Carga los datos de ejemplo en la base de datos."""
    try:
        db_manager = DatabaseManager(db_path)
        
        with db_manager.get_connection() as conn:
            # Limpiar datos existentes
            conn.execute("DELETE FROM cajas")
            conn.execute("DELETE FROM consultas")
            
            # Insertar cajas de ejemplo
            for caja in CAJAS_EJEMPLO:
                conn.execute(
                    """INSERT INTO cajas 
                       (id, nombre, tipo, lat, lon, direccion, estado, prioridad, capacidad, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (caja.id, caja.nombre, caja.tipo, caja.lat, caja.lon,
                     caja.direccion, caja.estado, caja.prioridad, caja.capacidad,
                     caja.updated_at or "2025-01-01 00:00:00")
                )
            
            conn.commit()
            logger.info(f"Base de datos sembrada con {len(CAJAS_EJEMPLO)} cajas de ejemplo")
            return True
            
    except Exception as e:
        logger.error(f"Error al sembrar la base de datos: {e}")
        return False


def main():
    """Función principal para ejecutar el seeding."""
    import os
    from dotenv import load_dotenv
    
    # Cargar variables de entorno
    load_dotenv()
    
    # Configurar logging
    logging.basicConfig(level=logging.INFO)
    
    # Obtener ruta de la base de datos
    db_path = os.getenv('DB_PATH', './data/cajas.db')
    
    # Crear directorio si no existe
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    
    # Sembrar base de datos
    if seed_database(db_path):
        print("✅ Base de datos sembrada correctamente")
        print(f"📁 Ubicación: {db_path}")
        print(f"📊 Cajas cargadas: {len(CAJAS_EJEMPLO)}")
    else:
        print("❌ Error al sembrar la base de datos")
        exit(1)


if __name__ == "__main__":
    main()
