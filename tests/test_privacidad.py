"""Privacidad: nada con datos personales de clientes llega a la IA. Los códigos CLI-xxxxx solo viajan en el HTML local."""

import asyncio
import json
import re
from types import SimpleNamespace

from src.services import agent as agente

CODIGO = re.compile(r"CLI-\d{5}")
NOMBRE = "Cliente Secreto"


def _turno(red, es_admin=False):
    return agente._Turno(red, es_admin)


def test_las_herramientas_de_corte_no_mandan_codigos_ni_nombres_a_la_ia(red):
    t = _turno(red)
    salidas = [t.ejecutar("localizar_corte", {"slot": 1, "puerto_pon": 1, "distancia_m": 500}),
               t.ejecutar("corte_en_cable", {"cable_id": "TR-01", "distancia_m": 1500}),
               t.ejecutar("impacto_corte", {"elemento": "TR-01"})]
    for s in salidas:
        texto = json.dumps(s, ensure_ascii=False)
        assert not CODIGO.search(texto), "salió un código de cliente hacia la IA"
        assert NOMBRE not in texto
    assert len(t.archivos) == 3          # el detalle va en archivos HTML locales


def test_el_html_lleva_codigos_pero_nombres_solo_si_es_admin(red, cortes, tmp_path):
    detalle = cortes.localizar(1, 1, 500, holgura_pct=0)["detalle"]
    sin = cortes.generar_html(detalle, "tec.html").read_text(encoding="utf-8")
    assert CODIGO.search(sin) and NOMBRE not in sin
    nombres = {c["codigo"]: f"{NOMBRE} X" for f in detalle["fibras"] for c in f["clientes"]}
    con = cortes.generar_html(detalle, "adm.html", nombres).read_text(encoding="utf-8")
    assert NOMBRE in con


def test_html_escapa_el_texto_para_evitar_inyeccion(red, cortes):
    detalle = cortes.localizar(1, 1, 500, holgura_pct=0)["detalle"]
    codigo = detalle["fibras"][0]["clientes"][0]["codigo"]
    html = cortes.generar_html(detalle, "xss.html", {codigo: "<script>alert(1)</script>"}).read_text(encoding="utf-8")
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


def test_las_herramientas_de_consulta_no_exponen_datos_personales(red):
    t = _turno(red)
    for nombre, args in (("info_caja", {"caja_id": "MC-101-01"}), ("buscar_cliente", {"codigo": "CLI-00001"}),
                         ("info_pon", {"slot": 1, "puerto_pon": 1})):
        texto = json.dumps(t.ejecutar(nombre, args), ensure_ascii=False)
        assert NOMBRE not in texto and "1400000000" not in texto and "0990000000" not in texto


def test_herramienta_desconocida_no_rompe_el_agente(red):
    assert "error" in _turno(red).ejecutar("herramienta_que_no_existe", {})


def test_id_inexistente_devuelve_error_en_vez_de_inventar(red):
    t = _turno(red)
    assert "error" in t.ejecutar("info_caja", {"caja_id": "MC-999-99"})
    assert "error" in t.ejecutar("info_troncal", {"troncal_id": "TR-99"})
    assert "error" in t.ejecutar("buscar_cliente", {"codigo": "CLI-99999"})


# ---------- el bucle del agente con un Gemini simulado (sin red ni costo) ----------

class _FakeModels:
    def __init__(self, llamadas):
        self.llamadas = llamadas
        self.pedidos = []

    async def generate_content(self, model, contents, config):
        self.pedidos.append(contents)
        return self.llamadas.pop(0)


def _resp(calls=None, texto=None):
    cand = SimpleNamespace(content=SimpleNamespace(role="model", parts=[]))
    return SimpleNamespace(function_calls=calls or [], text=texto, candidates=[cand])


def test_el_agente_ejecuta_la_herramienta_y_devuelve_el_texto(red):
    llamada = SimpleNamespace(name="corte_en_cable", args={"cable_id": "TR-01", "distancia_m": 1500})
    falso = _FakeModels([_resp(calls=[llamada]), _resp(texto="2 PON afectados")])
    ag = agente.NetworkAgent.__new__(agente.NetworkAgent)
    ag.models, ag.red = ["fake"], red
    ag.config = None
    ag.client = SimpleNamespace(aio=SimpleNamespace(models=falso))
    r = asyncio.run(ag.responder("troncal 1 rota a 1500 m"))
    assert r.texto == "2 PON afectados"
    assert r.herramientas_usadas and r.herramientas_usadas[0].startswith("corte_en_cable")
    assert len(r.archivos) == 1
    # lo que Gemini recibió como resultado de la herramienta no trae códigos de cliente
    respuesta_herramienta = str(falso.pedidos[1][-1])
    assert not CODIGO.search(respuesta_herramienta)


def test_si_el_modelo_falla_se_prueba_el_siguiente(red):
    class _Roto:
        async def generate_content(self, model, contents, config):
            if model == "malo":
                raise RuntimeError("503")
            return _resp(texto="respuesta del respaldo")
    ag = agente.NetworkAgent.__new__(agente.NetworkAgent)
    ag.models, ag.red, ag.config = ["malo", "bueno"], red, None
    ag.client = SimpleNamespace(aio=SimpleNamespace(models=_Roto()))
    assert asyncio.run(ag.responder("hola")).texto == "respuesta del respaldo"


def test_si_fallan_todos_los_modelos_devuelve_none(red):
    class _Roto:
        async def generate_content(self, model, contents, config):
            raise RuntimeError("caído")
    ag = agente.NetworkAgent.__new__(agente.NetworkAgent)
    ag.models, ag.red, ag.config = ["a", "b"], red, None
    ag.client = SimpleNamespace(aio=SimpleNamespace(models=_Roto()))
    assert asyncio.run(ag.responder("hola")) is None
