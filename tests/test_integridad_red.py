"""Reglas que SIEMPRE debe cumplir la red generada (data/cajas.db). Si el generador cambia y rompe una, se nota aquí."""

import json
import sqlite3
from pathlib import Path

import pytest

from src.db.seed_macas import PISTA_AEROPUERTO, dentro

BD = Path(__file__).resolve().parent.parent / "data" / "cajas.db"
pytestmark = pytest.mark.skipif(not BD.exists(), reason="no hay data/cajas.db")


@pytest.fixture(scope="module")
def c():
    conn = sqlite3.connect(BD)
    conn.row_factory = sqlite3.Row
    yield conn
    conn.close()


def _n(c, sql, *p):
    return c.execute(sql, p).fetchone()[0]


def test_cada_pon_en_uso_tiene_un_hilo_distinto_dentro_de_su_troncal(c):
    assert _n(c, "SELECT COUNT(*) FROM (SELECT troncal_id, hilo FROM pon_fibra GROUP BY 1, 2 HAVING COUNT(*) > 1)") == 0


def test_los_hilos_usados_caben_en_el_cable(c):
    mal = _n(c, "SELECT COUNT(*) FROM pon_fibra f JOIN cables t ON t.id = f.troncal_id WHERE f.hilo > t.hilos")
    assert mal == 0
    mal = _n(c, "SELECT COUNT(*) FROM pon_fibra f JOIN cables r ON r.id = f.ramal_id WHERE f.ramal_hilo > r.hilos")
    assert mal == 0


def test_un_hilo_de_ramal_no_se_repite(c):
    assert _n(c, "SELECT COUNT(*) FROM (SELECT ramal_id, ramal_hilo FROM pon_fibra WHERE ramal_id IS NOT NULL "
                 "GROUP BY 1, 2 HAVING COUNT(*) > 1)") == 0


def test_los_ramales_son_de_6_12_o_24_hilos(c):
    assert {r[0] for r in c.execute("SELECT DISTINCT hilos FROM cables WHERE tipo = 'ramal'")} <= {6, 12, 24}


def test_las_troncales_son_de_24_48_o_96_hilos(c):
    assert {r[0] for r in c.execute("SELECT DISTINCT hilos FROM cables WHERE tipo = 'troncal'")} <= {24, 48, 96}


def test_todo_cable_referenciado_existe_y_tiene_geometria(c):
    for sql in ("SELECT troncal_id FROM pon_fibra", "SELECT distribucion_id FROM pon_fibra",
                "SELECT ramal_id FROM pon_fibra WHERE ramal_id IS NOT NULL"):
        for (cid,) in c.execute(sql).fetchall():
            fila = c.execute("SELECT geometria FROM cables WHERE id = ?", (cid,)).fetchone()
            assert fila and len(json.loads(fila[0])) >= 2, f"cable {cid} sin geometría"


def test_la_distancia_al_nodo_es_obligatoria_y_positiva(c):
    assert _n(c, "SELECT COUNT(*) FROM caja_red WHERE dist_acum_m IS NULL OR dist_acum_m <= 0") == 0
    assert _n(c, "SELECT COUNT(*) FROM mangas WHERE dist_nodo_m IS NULL OR dist_nodo_m <= 0") == 0


def test_las_cajas_de_un_pon_estan_en_orden_de_distancia(c):
    for (pon,) in c.execute("SELECT DISTINCT pon_id FROM caja_red").fetchall():
        d = [r[0] for r in c.execute("SELECT dist_acum_m FROM caja_red WHERE pon_id = ? ORDER BY orden_ruta", (pon,))]
        assert d == sorted(d), f"PON {pon}: las cajas no están en orden de distancia"


def test_ninguna_caja_queda_mas_cerca_del_nodo_que_su_manga(c):
    mal = _n(c, """SELECT COUNT(*) FROM caja_red r JOIN pon_fibra f ON f.pon_id = r.pon_id
                   JOIN mangas m ON m.id = f.manga_id WHERE r.dist_acum_m < m.dist_nodo_m""")
    assert mal == 0


def test_cada_pon_tiene_exactamente_una_caja_principal_con_splitter(c):
    assert _n(c, "SELECT COUNT(*) FROM (SELECT pon_id FROM caja_red WHERE rol='principal' GROUP BY 1 HAVING COUNT(*) <> 1)") == 0
    assert _n(c, "SELECT COUNT(*) FROM caja_red r LEFT JOIN splitters s ON s.caja_id = r.caja_id "
                 "WHERE r.rol='principal' AND s.caja_id IS NULL") == 0


def test_las_secundarias_cuelgan_de_una_principal_valida_del_mismo_pon(c):
    assert _n(c, """SELECT COUNT(*) FROM caja_red r WHERE r.rol='secundaria' AND NOT EXISTS
                    (SELECT 1 FROM caja_red p WHERE p.caja_id = r.padre_caja_id AND p.rol='principal' AND p.pon_id = r.pon_id)""") == 0


def test_cada_salida_del_splitter_alimenta_una_sola_caja_y_existe(c):
    assert _n(c, "SELECT COUNT(*) FROM (SELECT padre_caja_id, splitter_salida FROM caja_red WHERE rol='secundaria' "
                 "GROUP BY 1, 2 HAVING COUNT(*) > 1)") == 0
    assert _n(c, "SELECT COUNT(*) FROM caja_red r JOIN splitters s ON s.caja_id = r.padre_caja_id "
                 "WHERE r.splitter_salida > s.num_salidas OR r.splitter_salida < 2") == 0


def test_toda_caja_documenta_su_fibra(c):
    assert _n(c, "SELECT COUNT(*) FROM caja_red WHERE fibra_tubo IS NULL OR fibra_color IS NULL") == 0


def test_dos_secundarias_del_mismo_splitter_no_comparten_hilo(c):
    assert _n(c, "SELECT COUNT(*) FROM (SELECT padre_caja_id, fibra_tubo, fibra_color FROM caja_red "
                 "WHERE rol='secundaria' GROUP BY 1, 2, 3 HAVING COUNT(*) > 1)") == 0


def test_las_cajas_estan_en_la_ciudad_y_no_en_la_pista_del_aeropuerto(c):
    for cid, lat, lon in c.execute("SELECT id, lat, lon FROM cajas").fetchall():
        assert not dentro((lat, lon), PISTA_AEROPUERTO), f"{cid} está sobre la pista"


def test_ningun_ramal_ni_troncal_es_un_rodeo_absurdo(c):
    # una troncal no debería pasar de 12 km ni un ramal de 6 km en una ciudad de ~6 km de largo
    assert _n(c, "SELECT COUNT(*) FROM cables WHERE tipo='troncal' AND longitud_m > 12000") == 0
    assert _n(c, "SELECT COUNT(*) FROM cables WHERE tipo='ramal' AND longitud_m > 6000") == 0


def test_los_puertos_de_cada_caja_coinciden_con_su_capacidad(c):
    mal = _n(c, """SELECT COUNT(*) FROM caja_red r WHERE r.num_puertos <>
                   (SELECT COUNT(*) FROM caja_puertos p WHERE p.caja_id = r.caja_id)""")
    assert mal == 0


def test_un_cliente_ocupa_un_solo_puerto(c):
    assert _n(c, "SELECT COUNT(*) FROM (SELECT cliente_codigo FROM caja_puertos WHERE cliente_codigo IS NOT NULL "
                 "GROUP BY 1 HAVING COUNT(*) > 1)") == 0

