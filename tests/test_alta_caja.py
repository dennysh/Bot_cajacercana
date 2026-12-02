"""Alta/actualización de cajas documentadas y restricción de cajas a menos de 80 m."""

import sqlite3
from types import SimpleNamespace

import pytest

from src.bot.alta_caja import DIST_MIN_CAJAS_M, AltaCaja, distancia_m

USUARIO = SimpleNamespace(id=777)
BASE = dict(slot=1, puerto=1, pon_id=1, puertos=8, direccion="Calle A y B", lat=-2.2900, lon=-78.1300, obs=None)


@pytest.fixture
def alta(bd):
    ac = AltaCaja.__new__(AltaCaja)      # sin leer settings ni .env
    def _db():
        c = sqlite3.connect(bd)
        c.row_factory = sqlite3.Row
        return c
    ac._db = _db
    return ac


def _fila(alta, sql, *params):
    with alta._db() as c:
        return c.execute(sql, params).fetchone()


# ---------- crear ----------

def test_alta_de_caja_principal_crea_splitter_puertos_y_auditoria(alta):
    cid = alta._guardar({**BASE, "rol": "principal", "splitter": "1x8", "tubo": "Azul", "hilo": "Rosa", "dist": 1500}, USUARIO)
    assert cid == "MC-101-04"                                   # siguiente orden del PON 1/1
    caja = _fila(alta, "SELECT * FROM caja_red WHERE caja_id=?", cid)
    assert (caja["rol"], caja["fibra_tubo"], caja["fibra_color"], caja["dist_acum_m"]) == ("principal", "Azul", "Rosa", 1500)
    assert _fila(alta, "SELECT relacion, num_salidas FROM splitters WHERE caja_id=?", cid)["num_salidas"] == 8
    assert _fila(alta, "SELECT COUNT(*) n FROM caja_puertos WHERE caja_id=? AND estado='libre'", cid)["n"] == 8
    assert _fila(alta, "SELECT accion FROM auditoria ORDER BY id DESC")["accion"] == "alta_caja"


def test_alta_de_secundaria_guarda_padre_salida_y_fibra(alta):
    cid = alta._guardar({**BASE, "rol": "secundaria", "padre": "MC-101-01", "salida": 4, "tubo": "Azul",
                         "hilo": "Verde", "dist": 1400}, USUARIO)
    caja = _fila(alta, "SELECT * FROM caja_red WHERE caja_id=?", cid)
    assert (caja["padre_caja_id"], caja["splitter_salida"], caja["fibra_color"]) == ("MC-101-01", 4, "Verde")
    assert _fila(alta, "SELECT COUNT(*) n FROM splitters WHERE caja_id=?", cid)["n"] == 0


# ---------- restricción de 80 m ----------

def test_distancia_haversine_es_razonable():
    assert distancia_m(-2.28, -78.12, -2.28, -78.12) == 0
    assert 110_000 < distancia_m(0, 0, 1, 0) < 112_500            # ~1 grado de latitud


def test_caja_a_menos_de_80_m_se_detecta(alta):
    lat = -2.28 - 1100 / 111320                                   # ubicación de MC-101-01
    cerca = alta.cajas_cercanas(lat + 40 / 111320, -78.12)       # 40 m al norte
    assert cerca and cerca[0]["id"] == "MC-101-01" and 35 < cerca[0]["dist_m"] < 45


def test_caja_a_mas_de_80_m_no_dispara_la_pregunta(alta):
    lat = -2.28 - 1100 / 111320
    assert not [c for c in alta.cajas_cercanas(lat + 150 / 111320, -78.12) if c["id"] == "MC-101-01"]


def test_el_limite_de_80_m_es_exclusivo_y_configurable(alta):
    assert DIST_MIN_CAJAS_M == 80
    lat = -2.28 - 1100 / 111320
    assert alta.cajas_cercanas(lat + 79 / 111320, -78.12, radio_m=80)
    assert not [c for c in alta.cajas_cercanas(lat + 81 / 111320, -78.12, radio_m=80) if c["id"] == "MC-101-01"]


# ---------- actualizar la misma caja ----------

def _act(**kw):
    return {**BASE, "rol": "secundaria", "padre": "MC-101-01", "salida": 2, "tubo": "Azul", "hilo": "Azul",
            "dist": 1200, "actualizar": "MC-101-02", **kw}


def test_actualizar_conserva_los_clientes_y_cambia_la_documentacion(alta):
    antes = _fila(alta, "SELECT COUNT(*) n FROM caja_puertos WHERE caja_id='MC-101-02' AND cliente_codigo IS NOT NULL")["n"]
    cid = alta._guardar(_act(hilo="Rosa", dist=1210, obs="empalme reservado"), USUARIO)
    assert cid == "MC-101-02"
    caja = _fila(alta, "SELECT * FROM caja_red WHERE caja_id=?", cid)
    assert (caja["fibra_color"], caja["dist_acum_m"], caja["obs"]) == ("Rosa", 1210, "empalme reservado")
    despues = _fila(alta, "SELECT COUNT(*) n FROM caja_puertos WHERE caja_id='MC-101-02' AND cliente_codigo IS NOT NULL")["n"]
    assert antes == despues == 4
    assert _fila(alta, "SELECT accion FROM auditoria ORDER BY id DESC")["accion"] == "actualizar_caja"
    assert _fila(alta, "SELECT COUNT(*) n FROM cajas")["n"] == 6          # no se creó una caja nueva


def test_actualizar_a_mas_puertos_agrega_libres(alta):
    alta._guardar(_act(puertos=16), USUARIO)
    assert _fila(alta, "SELECT COUNT(*) n FROM caja_puertos WHERE caja_id='MC-101-02'")["n"] == 16


def test_no_se_pueden_quitar_puertos_ocupados(alta):
    with pytest.raises(ValueError, match="clientes"):
        alta._guardar(_act(puertos=2), USUARIO)           # los puertos 3 y 4 tienen clientes
    assert _fila(alta, "SELECT COUNT(*) n FROM caja_puertos WHERE caja_id='MC-101-02'")["n"] == 8


def test_una_principal_con_secundarias_no_puede_pasar_a_secundaria(alta):
    with pytest.raises(ValueError, match="secundarias"):
        alta._guardar({**BASE, "rol": "secundaria", "padre": "MC-102-01", "salida": 3, "tubo": "Azul", "hilo": "Azul",
                       "dist": 1100, "actualizar": "MC-101-01"}, USUARIO)


def test_no_se_puede_usar_una_salida_ya_ocupada(alta):
    with pytest.raises(ValueError, match="ya la usa"):
        alta._guardar(_act(salida=3), USUARIO)             # la salida 3 ya la usa MC-101-03


def test_una_caja_no_puede_colgar_de_si_misma(alta):
    with pytest.raises(ValueError, match="sí misma"):
        alta._guardar(_act(padre="MC-101-02"), USUARIO)


def test_no_se_puede_mover_una_caja_a_otro_pon(alta):
    with pytest.raises(ValueError, match="otro puerto PON"):
        alta._guardar(_act(pon_id=2, slot=1, puerto=2), USUARIO)


def test_reducir_el_splitter_por_debajo_de_una_salida_usada_falla(alta):
    # MC-101-03 usa la salida 3: un splitter 1x2 (2 salidas) no la tiene
    with pytest.raises(ValueError, match="salida"):
        alta._guardar({**BASE, "rol": "principal", "splitter": "1x2", "tubo": "Azul", "hilo": "Azul", "dist": 1100,
                       "actualizar": "MC-101-01"}, USUARIO)


def test_cambiar_el_splitter_a_uno_mayor_es_valido(alta):
    alta._guardar({**BASE, "rol": "principal", "splitter": "1x16", "tubo": "Azul", "hilo": "Azul", "dist": 1100,
                   "actualizar": "MC-101-01"}, USUARIO)
    assert _fila(alta, "SELECT num_salidas FROM splitters WHERE caja_id='MC-101-01'")["num_salidas"] == 16
