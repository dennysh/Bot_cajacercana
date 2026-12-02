"""Red mínima de prueba (sin internet ni Gemini), con números fáciles de verificar a mano.

    Nodo ──TR-01 (24 hilos, 3000 m)──┬─ MG-T1-01 @1000 m ── DI-101 ── MC-101-01 (principal, 1x4) @1100
                                      │                                MC-101-02 (secundaria, salida 2) @1200
                                      │                                MC-101-03 (secundaria, salida 3) @1300
                                      ├─ MG-T1-02 @2000 m ── DI-102 ── MC-102-01 (principal) @2100, MC-102-02 @2200
                                      │        └─ ramal RM-T1-01 (600 m) ── MG-T1-03 @2600 ── DI-103 ── MC-103-01 @2700
    Cada caja: 8 puertos = 3 activos + 1 suspendido + 4 libres.
"""

import sqlite3
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

LAT0, LON0 = -2.2800, -78.1200


def _linea(lat_ini_m: float, lat_fin_m: float, lon_off: float = 0.0, pasos: int = 10):
    """Línea hacia el sur desde el nodo: [[lon, lat], ...] (1 grado de latitud ≈ 111 320 m)."""
    return [[LON0 + lon_off, LAT0 - (lat_ini_m + (lat_fin_m - lat_ini_m) * i / pasos) / 111320] for i in range(pasos + 1)]


def construir_bd(ruta: Path) -> None:
    conn = sqlite3.connect(ruta)
    conn.executescript((RAIZ / "src" / "db" / "schema.sql").read_text(encoding="utf-8"))
    import json
    conn.execute("INSERT INTO olts VALUES ('OLT-T', 'OLT prueba', 'Prueba', ?, ?)", (LAT0, LON0))
    for puerto in (1, 2, 3):
        conn.execute("INSERT INTO pon_puertos (olt_id, slot, puerto) VALUES ('OLT-T', 1, ?)", (puerto,))
    # Cables
    conn.execute("INSERT INTO cables VALUES ('TR-01', 'troncal', 24, 3000, ?)", (json.dumps(_linea(0, 3000)),))
    conn.execute("INSERT INTO cables VALUES ('RM-T1-01', 'ramal', 6, 600, ?)", (json.dumps(_linea(2000, 2600, 0.001)),))
    conn.execute("INSERT INTO cables VALUES ('DI-101', 'distribucion', 12, 300, ?)", (json.dumps(_linea(1000, 1300)),))
    conn.execute("INSERT INTO cables VALUES ('DI-102', 'distribucion', 12, 200, ?)", (json.dumps(_linea(2000, 2200)),))
    conn.execute("INSERT INTO cables VALUES ('DI-103', 'distribucion', 12, 100, ?)", (json.dumps(_linea(2600, 2700, 0.001)),))
    # Mangas (dist_nodo_m = metros de cable desde el nodo)
    for mid, dist, ramal, origen in (("MG-T1-01", 1000, None, None), ("MG-T1-02", 2000, None, None),
                                     ("MG-T1-03", 2600, "RM-T1-01", "MG-T1-02")):
        conn.execute("INSERT INTO mangas (id, troncal_id, orden, lat, lon, dist_nodo_m, ramal_id, origen_manga_id) "
                     "VALUES (?, 'TR-01', 1, ?, ?, ?, ?, ?)", (mid, LAT0 - dist / 111320, LON0, dist, ramal, origen))
    # PON y su fibra
    fibras = [(1, 1, "Azul", "Azul", "MG-T1-01", "DI-101", None, None),
              (2, 2, "Azul", "Naranja", "MG-T1-02", "DI-102", None, None),
              (3, 3, "Azul", "Verde", "MG-T1-03", "DI-103", "RM-T1-01", 1)]
    for pon_id, hilo, tubo, color, manga, di, ramal, rh in fibras:
        conn.execute("INSERT INTO pon_fibra (pon_id, troncal_id, hilo, tubo_color, hilo_color, manga_id, distribucion_id, "
                     "ramal_id, ramal_hilo) VALUES (?, 'TR-01', ?, ?, ?, ?, ?, ?, ?)",
                     (pon_id, hilo, tubo, color, manga, di, ramal, rh))
    # Cajas: (id, pon_id, orden, dist, rol, padre, salida, tubo, color, lat_offset_m)
    cajas = [("MC-101-01", 1, 1, 1100, "principal", None, None, "Azul", "Azul"),
             ("MC-101-02", 1, 2, 1200, "secundaria", "MC-101-01", 2, "Azul", "Azul"),
             ("MC-101-03", 1, 3, 1300, "secundaria", "MC-101-01", 3, "Azul", "Naranja"),
             ("MC-102-01", 2, 1, 2100, "principal", None, None, "Azul", "Naranja"),
             ("MC-102-02", 2, 2, 2200, "secundaria", "MC-102-01", 2, "Azul", "Azul"),
             ("MC-103-01", 3, 1, 2700, "principal", None, None, "Azul", "Verde")]
    cli = 0
    for cid, pon_id, orden, dist, rol, padre, salida, tubo, color in cajas:
        lat = LAT0 - dist / 111320
        lon = LON0 + (0.001 if pon_id == 3 else 0.0)
        conn.execute("INSERT INTO cajas (id, nombre, tipo, lat, lon, direccion, estado, prioridad, capacidad) "
                     "VALUES (?, ?, 'NAP 8', ?, ?, 'Calle prueba', 'operativa', 1, 8)", (cid, f"NAP {cid}", lat, lon))
        conn.execute("INSERT INTO caja_red (caja_id, pon_id, num_puertos, orden_ruta, dist_tramo_m, dist_acum_m, rol, "
                     "padre_caja_id, splitter_salida, fibra_tubo, fibra_color) VALUES (?, ?, 8, ?, 100, ?, ?, ?, ?, ?, ?)",
                     (cid, pon_id, orden, dist, rol, padre, salida, tubo, color))
        if rol == "principal":
            conn.execute("INSERT INTO splitters VALUES (?, '1x4', 4, NULL)", (cid,))
        for p in range(1, 9):
            if p <= 4:
                cli += 1
                codigo = f"CLI-{cli:05d}"
                conn.execute("INSERT INTO clientes VALUES (?, ?, '1400000000', '0990000000', 'Dir', '100 Mbps')",
                             (codigo, f"Cliente Secreto {cli}"))
                estado = "suspendido" if p == 4 else "activo"
                conn.execute("INSERT INTO caja_puertos VALUES (?, ?, ?, ?, ?)", (cid, p, codigo, f"HWTC{cli:08d}", estado))
            else:
                conn.execute("INSERT INTO caja_puertos VALUES (?, ?, NULL, NULL, 'libre')", (cid, p))
    conn.commit()
    conn.close()


@pytest.fixture
def bd(tmp_path) -> str:
    ruta = tmp_path / "prueba.db"
    construir_bd(ruta)
    return str(ruta)


@pytest.fixture
def red(bd):
    from src.db.red import RedRepository
    return RedRepository(bd)


@pytest.fixture
def cortes(red):
    from src.services.cortes import CortesService
    return CortesService(red)
