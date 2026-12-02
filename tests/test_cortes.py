"""Ubicación de cortes por distancia y cálculo de hilos/clientes afectados (valores calculados a mano)."""

import json

import pytest

from src.services.cortes import punto_en_linea


# ---------- localizar (traza OTDR de un PON) ----------

def test_corte_en_cable_de_distribucion_afecta_solo_cajas_aguas_abajo(cortes):
    # PON 1/1: MG @1000, cajas @1100 / @1200 / @1300. Un evento a 1150 m cae entre MC-101-01 y MC-101-02.
    r = cortes.localizar(1, 1, 1150, holgura_pct=0)["resumen"]
    assert r["resultado"] == "corte_ubicado"
    assert r["ubicacion"]["cable"] == "DI-101"
    assert r["ubicacion"]["entre"] == "MC-101-01 y MC-101-02"
    assert r["ubicacion"]["metros_desde_el_punto_anterior"] == 50
    assert r["cajas_afectadas"] == 2                    # MC-101-02 y MC-101-03
    assert r["clientes_activos_afectados"] == 6         # 3 activos por caja
    assert r["clientes_suspendidos_afectados"] == 2
    assert r["pon_afectados"] == 1


def test_corte_en_troncal_afecta_todos_los_pon_que_pasan_por_ahi(cortes):
    # A 500 m, antes de cualquier manga: se rompen los hilos de los 3 PON (el 3 viaja por el ramal desde MG-T1-02)
    r = cortes.localizar(1, 1, 500, holgura_pct=0)["resumen"]
    assert r["alcance"] == "troncal TR-01"
    assert r["pon_afectados"] == 3
    assert r["cajas_afectadas"] == 6
    assert r["clientes_activos_afectados"] == 18


def test_lista_de_empalme_va_ordenada_por_clientes_activos(cortes):
    r = cortes.localizar(1, 1, 500, holgura_pct=0)["resumen"]
    activos = [f["clientes_activos"] for f in r["lista_prioridad_empalme"]]
    assert activos == sorted(activos, reverse=True)
    assert r["lista_prioridad_empalme"][0]["clientes_activos"] == 9    # PON con 3 cajas
    assert "tubo Azul" in r["lista_prioridad_empalme"][0]["etiqueta"]


def test_la_holgura_desplaza_el_resultado(cortes):
    sin = cortes.localizar(1, 1, 1150, holgura_pct=0)["resumen"]["ubicacion"]["entre"]
    # con 10 % de holgura la fibra es 10 % más larga que el cable: 1150 m de fibra ≈ 1045 m de cable
    con = cortes.localizar(1, 1, 1150, holgura_pct=10)["resumen"]["ubicacion"]["entre"]
    assert sin != con
    assert con == "MG-T1-01 y MC-101-01"


def test_evento_en_el_final_del_enlace_no_es_un_corte(cortes):
    r = cortes.localizar(1, 1, 1300, holgura_pct=0)["resumen"]
    assert r["resultado"] == "fin_del_enlace"


def test_distancia_mayor_al_enlace_es_fuera_de_rango(cortes):
    r = cortes.localizar(1, 1, 5000, holgura_pct=0)["resumen"]
    assert r["resultado"] == "fuera_de_rango"


def test_pon_inexistente_devuelve_error_y_no_inventa(cortes):
    assert "error" in cortes.localizar(9, 9, 100)


def test_pon_con_ramal_ubica_el_tramo_del_ramal(cortes):
    # PON 1/3: troncal 0-2000, ramal 2000-2600, distribución 2600-2700. A 2300 m cae en RM-T1-01.
    r = cortes.localizar(1, 3, 2300, holgura_pct=0)["resumen"]
    assert r["ubicacion"]["cable"] == "RM-T1-01"
    assert r["alcance"] == "ramal RM-T1-01"
    assert r["pon_afectados"] == 1
    assert "RM-T1-01 hilo 1" in r["hilo_medido"]


def test_distancia_medida_con_otdr_manda_sobre_la_calculada(bd, cortes):
    import sqlite3
    with sqlite3.connect(bd) as c:  # la caja 2 se midió en 1260 m (no 1200)
        c.execute("UPDATE caja_red SET dist_medida_m = 1260 WHERE caja_id = 'MC-101-02'")
    r = cortes.localizar(1, 1, 1230, holgura_pct=0)["resumen"]
    assert r["ubicacion"]["entre"] == "MC-101-01 y MC-101-02"     # con 1200 habría caído entre la 02 y la 03


# ---------- en_cable (cable roto a X metros, sin saber el PON) ----------

def test_troncal_rota_a_1500_m_deja_sin_afectar_los_pon_que_salen_antes(cortes):
    r = cortes.en_cable("TR-01", 1500, holgura_pct=0)["resumen"]
    assert r["puertos_pon_afectados"] == 2
    assert sorted(r["lista_puertos_pon"]) == ["1/2", "1/3"]
    assert [x["pon"] for x in r["pon_no_afectados_salen_antes_del_corte"]] == ["1/1"]
    assert r["clientes_activos_afectados"] == 9       # PON 1/2 (2 cajas) + PON 1/3 (1 caja)


def test_ramal_roto_afecta_solo_a_sus_pon(cortes):
    r = cortes.en_cable("RM-T1-01", 2300, holgura_pct=0)["resumen"]
    assert r["puertos_pon_afectados"] == 1 and r["lista_puertos_pon"] == ["1/3"]


def test_cable_inexistente_y_distancia_fuera_de_rango(cortes):
    assert "error" in cortes.en_cable("TR-99", 100)
    assert cortes.en_cable("TR-01", 9000, holgura_pct=0)["resumen"]["resultado"] == "fuera_de_rango"


def test_el_id_del_cable_no_distingue_mayusculas(cortes):
    assert cortes.en_cable("tr-01", 500, holgura_pct=0)["resumen"]["puertos_pon_afectados"] == 3


# ---------- impacto de un elemento ----------

@pytest.mark.parametrize("elemento, pon, cajas", [
    ("TR-01", 3, 6), ("RM-T1-01", 1, 1), ("MG-T1-02", 1, 2), ("1/1", 1, 3), ("PON 1/2", 1, 2),
])
def test_impacto_de_elementos(cortes, elemento, pon, cajas):
    r = cortes.impacto(elemento)["resumen"]
    assert r["pon_afectados"] == pon and r["cajas_afectadas"] == cajas


def test_impacto_de_una_caja_incluye_las_siguientes_de_su_pon(cortes):
    assert cortes.impacto("MC-101-02")["resumen"]["cajas_afectadas"] == 2     # ella y MC-101-03
    assert cortes.impacto("MC-101-03")["resumen"]["cajas_afectadas"] == 1


def test_impacto_de_elemento_desconocido_da_error(cortes):
    assert "error" in cortes.impacto("XYZ")
    assert "error" in cortes.impacto("TR-77")


# ---------- geometría ----------

def test_punto_en_linea_interpola_y_limita():
    linea = [[0.0, 0.0], [0.0, 1.0]]
    assert punto_en_linea(linea, 0.5) == pytest.approx((0.5, 0.0), abs=1e-6)
    assert punto_en_linea(linea, 5) == pytest.approx((1.0, 0.0), abs=1e-6)     # se limita a 1
    assert punto_en_linea([], 0.5) is None


def test_el_corte_en_troncal_trae_coordenadas_cerca_del_cable(cortes):
    u = cortes.localizar(1, 1, 500, holgura_pct=0)["resumen"]["ubicacion"]
    assert abs(u["lat"] - (-2.28 - 500 / 111320)) < 0.0005
    assert abs(u["lon"] - (-78.12)) < 0.0005
