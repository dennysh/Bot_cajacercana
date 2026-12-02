"""Ubicar un corte de fibra a partir de una distancia OTDR y calcular qué hilos/clientes quedan afectados.

Idea: la OTDR mide metros de FIBRA desde el nodo (OLT/ODF). La red guarda, para cada manga y cada caja, la
distancia de cable acumulada desde el nodo (obligatoria) y, opcionalmente, la distancia medida con OTDR
(`dist_medida_m`, que manda cuando existe). Como la fibra es algo más larga que el cable, la distancia calculada
se multiplica por (1 + holgura%) para compararla con la traza.

Privacidad: el resultado que se manda a la IA (`resumen`) solo trae cantidades y hilos. Los códigos de cliente van
en `detalle`, que se usa localmente para armar el archivo de reparación.
"""

import json
import math
from datetime import datetime
from html import escape
from pathlib import Path
from typing import Dict, List, Optional

from ..db.red import RedRepository

HOLGURA_PCT = 2.0          # la fibra suele ser ~1-3 % más larga que el cable por las reservas y la torsión
TOLERANCIA_FIN_PCT = 5.0   # un evento cerca del final esperado del enlace no se considera corte


# ---------------------------------------------------------------- geometría

def _haversine_m(a, b) -> float:
    lon1, lat1, lon2, lat2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(h))


def punto_en_linea(geometria: List[List[float]], fraccion: float) -> Optional[tuple]:
    """(lat, lon) a la fracción (0..1) del largo de una polilínea [[lon, lat], ...]."""
    if not geometria:
        return None
    fraccion = max(0.0, min(1.0, fraccion))
    largos = [_haversine_m(a, b) for a, b in zip(geometria, geometria[1:])]
    objetivo = sum(largos) * fraccion
    acum = 0.0
    for (a, b), largo in zip(zip(geometria, geometria[1:]), largos):
        if acum + largo >= objetivo and largo > 0:
            t = (objetivo - acum) / largo
            return (a[1] + (b[1] - a[1]) * t, a[0] + (b[0] - a[0]) * t)
        acum += largo
    return (geometria[-1][1], geometria[-1][0])


# ---------------------------------------------------------------- servicio

class CortesService:
    def __init__(self, red: RedRepository):
        self.red = red

    # ---- consultas auxiliares ----

    def _pon(self, slot: int, puerto: int) -> Optional[Dict]:
        rows = self.red._query("""
            SELECT p.id AS pon_id, p.slot, p.puerto AS puerto_pon, f.troncal_id AS troncal, f.hilo, f.tubo_color,
                   f.hilo_color, f.ramal_id AS ramal, f.ramal_hilo, f.manga_id AS manga, f.distribucion_id AS dist_id,
                   m.dist_nodo_m AS m_calc, m.dist_medida_m AS m_med, m.origen_manga_id AS origen,
                   o.dist_nodo_m AS o_calc, o.dist_medida_m AS o_med, d.longitud_m AS di_largo
            FROM pon_puertos p JOIN pon_fibra f ON f.pon_id = p.id JOIN mangas m ON m.id = f.manga_id
            LEFT JOIN mangas o ON o.id = m.origen_manga_id JOIN cables d ON d.id = f.distribucion_id
            WHERE p.slot = ? AND p.puerto = ?""", (slot, puerto))
        return rows[0] if rows else None

    def _cajas_pon(self, pon_id: int) -> List[Dict]:
        return self.red._query("""SELECT caja_id, orden_ruta AS orden, dist_acum_m AS calc, dist_medida_m AS med
                                  FROM caja_red WHERE pon_id = ? ORDER BY dist_acum_m""", (pon_id,))

    def _cable(self, cable_id: str) -> Optional[Dict]:
        rows = self.red._query("SELECT id, tipo, hilos, longitud_m, geometria FROM cables WHERE id = ?", (cable_id,))
        if not rows:
            return None
        rows[0]["geometria"] = json.loads(rows[0]["geometria"] or "[]")
        return rows[0]

    def _fibra_afectada(self, pon_id: int, desde_dist: float = 0.0) -> Optional[Dict]:
        """Hilo del PON con sus cajas y clientes (a partir de una caja)."""
        info = self.red._query("""
            SELECT p.id AS pon_id, p.slot, p.puerto AS puerto_pon, f.troncal_id AS troncal, f.hilo, f.tubo_color,
                   f.hilo_color, f.ramal_id AS ramal, f.ramal_hilo, f.manga_id AS manga
            FROM pon_puertos p JOIN pon_fibra f ON f.pon_id = p.id WHERE p.id = ?""", (pon_id,))
        if not info:
            return None
        fibra = info[0]
        clientes = self.red._query("""
            SELECT cp.cliente_codigo AS codigo, cp.estado, cp.onu_serial AS onu, cp.puerto AS puerto_caja,
                   r.caja_id AS caja, r.orden_ruta AS orden, r.rol, r.fibra_tubo AS caja_tubo, r.fibra_color AS caja_color,
                   r.padre_caja_id AS padre
            FROM caja_puertos cp JOIN caja_red r ON r.caja_id = cp.caja_id
            WHERE r.pon_id = ? AND r.dist_acum_m >= ? AND cp.estado IN ('activo', 'suspendido')
            ORDER BY r.dist_acum_m, cp.puerto""", (pon_id, desde_dist - 0.5))
        cajas = self.red._query("SELECT COUNT(*) AS n FROM caja_red WHERE pon_id = ? AND dist_acum_m >= ?",
                                (pon_id, desde_dist - 0.5))[0]["n"]
        fibra["cajas"] = cajas
        fibra["clientes"] = clientes
        fibra["activos"] = sum(1 for c in clientes if c["estado"] == "activo")
        fibra["suspendidos"] = sum(1 for c in clientes if c["estado"] == "suspendido")
        return fibra

    # ---- localizar un corte por distancia ----

    def localizar(self, slot: int, puerto_pon: int, distancia_m: float, holgura_pct: Optional[float] = None) -> Dict:
        h = HOLGURA_PCT if holgura_pct is None else float(holgura_pct)
        pon = self._pon(slot, puerto_pon)
        if not pon:
            return {"error": f"No existe el puerto PON {slot}/{puerto_pon}"}
        cajas = self._cajas_pon(pon["pon_id"])
        if not cajas:
            return {"error": f"El PON {slot}/{puerto_pon} no tiene cajas registradas"}

        def ef(calc, med):  # distancia "de fibra" que debería leer la OTDR
            return med if med is not None else calc * (1 + h / 100)

        # Tramos del recorrido: nodo -> (manga origen) -> manga -> caja 1 -> caja 2 ...
        tramos: List[Dict] = []
        if pon["ramal"]:
            tramos.append(dict(cable=pon["troncal"], tipo="troncal", desde="Nodo", hasta=pon["origen"], c0=0.0,
                               c1=pon["o_calc"], e0=0.0, e1=ef(pon["o_calc"], pon["o_med"]), base=0.0, orden=None))
            tramos.append(dict(cable=pon["ramal"], tipo="ramal", desde=pon["origen"], hasta=pon["manga"],
                               c0=pon["o_calc"], c1=pon["m_calc"], e0=ef(pon["o_calc"], pon["o_med"]),
                               e1=ef(pon["m_calc"], pon["m_med"]), base=pon["o_calc"], orden=None))
        else:
            tramos.append(dict(cable=pon["troncal"], tipo="troncal", desde="Nodo", hasta=pon["manga"], c0=0.0,
                               c1=pon["m_calc"], e0=0.0, e1=ef(pon["m_calc"], pon["m_med"]), base=0.0, orden=None))
        prev = dict(nombre=pon["manga"], calc=pon["m_calc"], eff=ef(pon["m_calc"], pon["m_med"]))
        for c in cajas:
            e1 = ef(c["calc"], c["med"])
            tramos.append(dict(cable=pon["dist_id"], tipo="distribucion", desde=prev["nombre"], hasta=c["caja_id"],
                               c0=prev["calc"], c1=c["calc"], e0=prev["eff"], e1=e1, base=pon["m_calc"],
                               orden=c["orden"]))
            prev = dict(nombre=c["caja_id"], calc=c["calc"], eff=e1)

        fin = tramos[-1]["e1"]
        margen = round(distancia_m * h / 100)
        base = {"puerto_pon": f"{slot}/{puerto_pon}", "distancia_traza_m": round(distancia_m),
                "holgura_aplicada_pct": h, "fin_esperado_del_enlace_m": round(fin),
                "hilo_medido": f"{pon['troncal']} hilo {pon['hilo']} ({pon['tubo_color']}/{pon['hilo_color']})"
                               + (f" → ramal {pon['ramal']} hilo {pon['ramal_hilo']}" if pon["ramal"] else "")}

        if distancia_m > fin * (1 + TOLERANCIA_FIN_PCT / 100):
            return {"resumen": {**base, "resultado": "fuera_de_rango",
                                "nota": "La distancia es mayor que el largo esperado del enlace: revisar si es otro PON, "
                                        "si faltan cajas registradas o si la medición incluye otros tramos."}}
        if distancia_m >= fin * (1 - TOLERANCIA_FIN_PCT / 100):
            return {"resumen": {**base, "resultado": "fin_del_enlace",
                                "nota": "El evento coincide con el final esperado del enlace (última caja): no indica un "
                                        "corte intermedio; es el final normal de la fibra."}}

        seg = next((t for t in tramos if t["e0"] <= distancia_m < t["e1"]), tramos[-1])
        largo_ef = max(seg["e1"] - seg["e0"], 1e-6)
        frac = (distancia_m - seg["e0"]) / largo_ef
        calc_pos = seg["c0"] + frac * (seg["c1"] - seg["c0"])

        # Posición en el mapa: fracción del cable completo
        cable = self._cable(seg["cable"])
        ubic = None
        if cable and cable["longitud_m"]:
            ubic = punto_en_linea(cable["geometria"], (calc_pos - seg["base"]) / cable["longitud_m"])

        # Fibras afectadas: un corte en un cable rompe TODOS los hilos que pasan por ahí
        if seg["tipo"] == "troncal":
            pons = self.red._query("""
                SELECT f.pon_id FROM pon_fibra f JOIN mangas m ON m.id = f.manga_id
                LEFT JOIN mangas o ON o.id = m.origen_manga_id
                WHERE f.troncal_id = ? AND COALESCE(o.dist_nodo_m, m.dist_nodo_m) >= ?""", (seg["cable"], calc_pos - 1))
            lista = [(r["pon_id"], 0.0) for r in pons]
            alcance = f"troncal {seg['cable']}"
        elif seg["tipo"] == "ramal":
            pons = self.red._query("""
                SELECT f.pon_id FROM pon_fibra f JOIN mangas m ON m.id = f.manga_id
                WHERE f.ramal_id = ? AND m.dist_nodo_m >= ?""", (seg["cable"], calc_pos - 1))
            lista = [(r["pon_id"], 0.0) for r in pons]
            alcance = f"ramal {seg['cable']}"
        else:
            lista = [(pon["pon_id"], seg["c1"])]
            alcance = f"cable de distribución {seg['cable']}"

        detalle = self._armar_detalle(lista)
        ubicacion = {"tipo_cable": seg["tipo"], "cable": seg["cable"], "entre": f"{seg['desde']} y {seg['hasta']}",
                     "metros_desde_el_punto_anterior": round(distancia_m - seg["e0"]),
                     "metros_hasta_el_siguiente": round(seg["e1"] - distancia_m),
                     "margen_de_error_m": margen}
        if ubic:
            ubicacion["lat"], ubicacion["lon"] = round(ubic[0], 6), round(ubic[1], 6)
        resumen = {**base, "resultado": "corte_ubicado", "ubicacion": ubicacion, "alcance": alcance,
                   **self._totales(detalle["fibras"]), "lista_prioridad_empalme": self._prioridad(detalle["fibras"]),
                   "nota": "Ubicación estimada por distancia de cable; el margen real depende de las reservas de cable."}
        return {"resumen": resumen, "detalle": {**detalle, "ubicacion": ubicacion, "titulo": f"Corte en {alcance}"}}

    def en_cable(self, cable_id: str, distancia_m: float, holgura_pct: Optional[float] = None) -> Dict:
        """Cable roto a X metros del nodo (sin saber qué PON se midió): qué PON, cajas y clientes quedan afectados."""
        h = HOLGURA_PCT if holgura_pct is None else float(holgura_pct)
        cable = self._cable(cable_id.strip().upper())
        if not cable or cable["tipo"] not in ("troncal", "ramal"):
            return {"error": f"No existe la troncal o ramal {cable_id}"}
        tipo = cable["tipo"]
        # Posición del corte en metros de cable desde el nodo (la fibra es ~h % más larga que el cable)
        calc_pos = distancia_m / (1 + h / 100)
        if tipo == "troncal":
            filas = self.red._query("""
                SELECT f.pon_id, COALESCE(o.dist_nodo_m, m.dist_nodo_m) AS salida FROM pon_fibra f
                JOIN mangas m ON m.id = f.manga_id LEFT JOIN mangas o ON o.id = m.origen_manga_id
                WHERE f.troncal_id = ?""", (cable["id"],))
            largo, inicio = cable["longitud_m"], 0.0
        else:
            filas = self.red._query("""
                SELECT f.pon_id, m.dist_nodo_m AS salida FROM pon_fibra f JOIN mangas m ON m.id = f.manga_id
                WHERE f.ramal_id = ?""", (cable["id"],))
            origen = self.red._query("""SELECT o.dist_nodo_m AS d FROM mangas m JOIN mangas o ON o.id = m.origen_manga_id
                                        WHERE m.ramal_id = ? LIMIT 1""", (cable["id"],))
            inicio = origen[0]["d"] if origen else 0.0
            largo = cable["longitud_m"]
        total_pon = len(filas)
        if not filas:
            return {"error": f"El cable {cable['id']} no tiene puertos PON asignados"}
        fin_cable = inicio + largo
        if calc_pos > fin_cable * (1 + TOLERANCIA_FIN_PCT / 100):
            return {"resumen": {"cable": cable["id"], "distancia_m": round(distancia_m), "resultado": "fuera_de_rango",
                                "largo_del_cable_desde_el_nodo_m": round(fin_cable),
                                "nota": f"{cable['id']} llega hasta ~{round(fin_cable)} m desde el nodo: esa distancia queda más allá."}}
        afectados = [(r["pon_id"], 0.0) for r in filas if r["salida"] >= calc_pos - 1]
        detalle = self._armar_detalle(afectados)
        ubic = punto_en_linea(cable["geometria"], (calc_pos - inicio) / largo) if largo else None
        ubicacion = {"tipo_cable": tipo, "cable": cable["id"], "entre": f"{cable['id']} a {round(distancia_m)} m del nodo",
                     "margen_de_error_m": round(distancia_m * h / 100)}
        if ubic:
            ubicacion["lat"], ubicacion["lon"] = round(ubic[0], 6), round(ubic[1], 6)
        puertos = [f"{f['slot']}/{f['puerto_pon']}" for f in detalle["fibras"]]
        ids_afectados = {pid for pid, _ in afectados}
        otros = [r["pon_id"] for r in filas if r["pon_id"] not in ids_afectados]
        no_afectados = []
        if otros:
            no_afectados = [{"pon": f"{r['slot']}/{r['puerto_pon']}",
                             "etiqueta": f"{r['troncal']} hilo {r['hilo']} · tubo {r['tubo_color']} · hilo {r['hilo_color']}",
                             "sale_en_manga": r["manga"]}
                            for r in self.red._query(
                                "SELECT p.slot, p.puerto AS puerto_pon, f.troncal_id AS troncal, f.hilo, f.tubo_color, "
                                "f.hilo_color, f.manga_id AS manga FROM pon_fibra f JOIN pon_puertos p ON p.id = f.pon_id "
                                f"WHERE f.pon_id IN ({','.join('?' * len(otros))}) ORDER BY f.hilo", tuple(otros))]
        resumen = {"cable": cable["id"], "hilos_del_cable": cable["hilos"], "distancia_m": round(distancia_m),
                   "resultado": "corte_ubicado", "ubicacion": ubicacion,
                   "puertos_pon_afectados": len(puertos), "puertos_pon_totales_del_cable": total_pon,
                   "puertos_pon_sin_afectar": total_pon - len(puertos), "lista_puertos_pon": puertos,
                   "pon_no_afectados_salen_antes_del_corte": no_afectados,
                   **self._totales(detalle["fibras"]), "lista_prioridad_empalme": self._prioridad(detalle["fibras"]),
                   "nota": "Un corte en el cable rompe todos los hilos que pasan por ese punto; los PON que salen "
                           "antes (mangas anteriores al corte) no se afectan."}
        return {"resumen": resumen, "detalle": {**detalle, "ubicacion": ubicacion,
                                                "titulo": f"Corte en {cable['id']} a {round(distancia_m)} m del nodo"}}

    # ---- impacto de un elemento ----

    def impacto(self, elemento: str) -> Dict:
        el = elemento.strip().upper()
        if el.startswith("TR-"):
            filas = self.red._query("SELECT pon_id FROM pon_fibra WHERE UPPER(troncal_id) = ?", (el,))
            lista = [(r["pon_id"], 0.0) for r in filas]
            titulo = f"Falla total de la troncal {el}"
        elif el.startswith("RM-"):
            filas = self.red._query("SELECT pon_id FROM pon_fibra WHERE UPPER(ramal_id) = ?", (el,))
            lista = [(r["pon_id"], 0.0) for r in filas]
            titulo = f"Falla total del ramal {el}"
        elif el.startswith("MG-"):
            filas = self.red._query("SELECT pon_id FROM pon_fibra WHERE UPPER(manga_id) = ?", (el,))
            lista = [(r["pon_id"], 0.0) for r in filas]
            titulo = f"Falla en la manga {el}"
        elif el.startswith("MC-"):
            filas = self.red._query("""SELECT r.pon_id, r.dist_acum_m AS orden FROM caja_red r
                                       WHERE UPPER(r.caja_id) = ?""", (el,))
            lista = [(r["pon_id"], r["orden"]) for r in filas]
            titulo = f"Corte antes de la caja {el} (afecta a esa caja y a las siguientes de su PON)"
        else:
            import re
            m = re.fullmatch(r"(?:PON\s*)?(\d+)\s*[/-]\s*(\d+)", el)
            if not m:
                return {"error": f"No reconozco el elemento '{elemento}'. Usa TR-02, RM-T2-01, MG-T2-03, MC-103-04 o un PON como 1/3."}
            pon = self._pon(int(m.group(1)), int(m.group(2)))
            lista = [(pon["pon_id"], 0.0)] if pon else []
            titulo = f"Falla del puerto PON {m.group(1)}/{m.group(2)}"
        if not lista:
            return {"error": f"No encontré el elemento {elemento}"}
        detalle = self._armar_detalle(lista)
        resumen = {"elemento": el, "resultado": "impacto_calculado", **self._totales(detalle["fibras"]),
                   "lista_prioridad_empalme": self._prioridad(detalle["fibras"])}
        return {"resumen": resumen, "detalle": {**detalle, "ubicacion": None, "titulo": titulo}}

    # ---- armado de resultados ----

    def _armar_detalle(self, lista: List[tuple]) -> Dict:
        fibras = [f for f in (self._fibra_afectada(pid, desde) for pid, desde in lista) if f]
        # Prioridad: primero los hilos con más clientes activos (los que más pierden)
        fibras.sort(key=lambda f: (-f["activos"], -f["suspendidos"], f["slot"], f["puerto_pon"]))
        return {"fibras": fibras}

    @staticmethod
    def _totales(fibras: List[Dict]) -> Dict:
        return {"pon_afectados": len(fibras), "cajas_afectadas": sum(f["cajas"] for f in fibras),
                "clientes_activos_afectados": sum(f["activos"] for f in fibras),
                "clientes_suspendidos_afectados": sum(f["suspendidos"] for f in fibras),
                "hilos_sin_clientes_activos": sum(1 for f in fibras if f["activos"] == 0)}

    @staticmethod
    def _prioridad(fibras: List[Dict], limite: int = 40) -> List[Dict]:
        out = [{"prioridad": i, "pon": f"{f['slot']}/{f['puerto_pon']}",
                "etiqueta": f"{f['troncal']} hilo {f['hilo']} · tubo {f['tubo_color']} · hilo {f['hilo_color']}"
                            + (f" → {f['ramal']} hilo {f['ramal_hilo']}" if f["ramal"] else ""),
                "manga_de_derivacion": f["manga"],
                "clientes_activos": f["activos"], "cajas": f["cajas"]}
               for i, f in enumerate(fibras[:limite], 1)]
        if len(fibras) > limite:
            out.append({"mas_hilos": len(fibras) - limite})
        return out

    # ---- archivo de reparación (HTML para abrir en el teléfono) ----

    def generar_html(self, detalle: Dict, nombre: str, nombres: Optional[Dict[str, str]] = None) -> Path:
        """Lista de reparación con casillas para marcar qué clientes ya subieron. Se guarda el avance en el
        teléfono (localStorage) y no necesita internet ni servidor."""
        import tempfile
        nombres = nombres or {}
        fid = datetime.now().strftime("%Y%m%d%H%M%S")
        ub = detalle.get("ubicacion")
        mapa = ""
        if ub and ub.get("lat") is not None:
            url = f"https://www.google.com/maps?q={ub['lat']},{ub['lon']}"
            mapa = (f'<p><a class="btn" href="{url}">📍 Abrir ubicación estimada del corte</a><br>'
                    f'<small>{escape(ub["cable"])} entre {escape(ub["entre"])} · ±{ub["margen_de_error_m"]} m</small></p>')
        def rol_caja(c):
            if c.get("rol") == "secundaria":
                return f'secundaria · {escape(str(c.get("caja_tubo")))}/{escape(str(c.get("caja_color")))} desde {escape(str(c.get("padre")))}'
            return "principal"

        bloques = []
        for i, f in enumerate(detalle["fibras"], 1):
            filas = []
            for c in f["clientes"]:
                cid = f'{f["slot"]}-{f["puerto_pon"]}-{c["codigo"]}'
                nom = f' · {escape(nombres[c["codigo"]])}' if c["codigo"] in nombres else ""
                susp = ' <span class="susp">suspendido</span>' if c["estado"] == "suspendido" else ""
                filas.append(
                    f'<label class="cli"><input type="checkbox" data-id="{cid}" data-act="{int(c["estado"] == "activo")}">'
                    f'<span><b>{escape(c["codigo"])}</b>{nom}{susp}<br><small>{escape(c["caja"])} ({rol_caja(c)}) · puerto {c["puerto_caja"]}'
                    f' · ONU {escape(c["onu"] or "-")}</small></span></label>')
            fibra = (f'{escape(f["troncal"])} hilo {f["hilo"]} ({escape(f["tubo_color"])}/{escape(f["hilo_color"])})'
                     + (f' → {escape(f["ramal"])} hilo {f["ramal_hilo"]}' if f["ramal"] else ""))
            vacio = "" if filas else '<p class="vacio">Sin clientes activos en este hilo: no es prioridad.</p>'
            bloques.append(
                f'<section><h2>{i}. PON {f["slot"]}/{f["puerto_pon"]} <small>{fibra}</small></h2>'
                f'<p class="meta">{f["activos"]} activos · {f["suspendidos"]} suspendidos · {f["cajas"]} cajas</p>'
                f'{vacio}{"".join(filas)}</section>')
        total = sum(f["activos"] for f in detalle["fibras"])
        doc = f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Reparación · {escape(detalle["titulo"])}</title>
<style>
body{{font-family:system-ui,sans-serif;margin:0;background:#f4f5f7;color:#1c1e21}}
header{{position:sticky;top:0;background:#0b5ed7;color:#fff;padding:12px 14px;z-index:5}}
header h1{{font-size:16px;margin:0 0 6px}} .barra{{height:8px;background:#ffffff55;border-radius:4px;overflow:hidden}}
.barra div{{height:100%;width:0;background:#7CFC9A;transition:width .3s}} #prog{{font-size:13px;margin-top:4px}}
main{{padding:10px 12px 40px}} section{{background:#fff;border-radius:10px;padding:10px 12px;margin:10px 0;box-shadow:0 1px 3px #0002}}
h2{{font-size:15px;margin:0}} h2 small{{display:block;font-weight:400;color:#555;margin-top:2px}} .meta{{color:#555;font-size:13px}}
.cli{{display:flex;gap:10px;align-items:flex-start;padding:8px 0;border-top:1px solid #eee}}
.cli input{{width:24px;height:24px;margin-top:2px;flex:none}} .cli:has(input:checked){{opacity:.5;text-decoration:line-through}}
.susp{{background:#ffe08a;border-radius:4px;padding:0 5px;font-size:12px}} .vacio{{color:#888;font-size:13px}}
.btn{{display:inline-block;background:#0b5ed7;color:#fff;text-decoration:none;border-radius:8px;padding:8px 12px}}
</style></head><body>
<header><h1>{escape(detalle["titulo"])}</h1>
<div class="barra"><div id="b"></div></div><div id="prog"></div></header>
<main>{mapa}
<p>Marca cada cliente cuando su enlace vuelva a subir después de la fusión. Los hilos están ordenados por
clientes activos (los de arriba primero). El avance se guarda en este teléfono.</p>
{"".join(bloques)}</main>
<script>
const K='reparacion-{fid}', est=JSON.parse(localStorage.getItem(K)||'{{}}');
const cb=[...document.querySelectorAll('input[data-id]')];
function pintar(){{const act=cb.filter(c=>c.dataset.act==='1'),ok=act.filter(c=>c.checked).length;
document.getElementById('prog').textContent='Activos restablecidos: '+ok+' de {total}';
document.getElementById('b').style.width=({total}?100*ok/{total}:0)+'%';}}
cb.forEach(c=>{{c.checked=!!est[c.dataset.id];c.onchange=()=>{{est[c.dataset.id]=c.checked;
localStorage.setItem(K,JSON.stringify(est));pintar();}}}});pintar();
</script></body></html>"""
        ruta = Path(tempfile.gettempdir()) / nombre
        ruta.write_text(doc, encoding="utf-8")
        return ruta
