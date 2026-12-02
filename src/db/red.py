"""Consultas sobre la red FTTH (OLT -> Slot -> PON -> Caja -> Puerto -> Cliente).

Regla de privacidad: todas las funciones devuelven SOLO códigos (cliente, caja, ONU).
Los datos personales se leen únicamente con `get_cliente_privado`, que nunca se pasa a la IA.
"""

import csv
import json
import sqlite3
import tempfile
from pathlib import Path
from typing import Dict, List, Optional

# Consulta base: cada caja con su ubicación en la red y su ocupación
_CAJAS_SQL = """
SELECT c.id AS caja, c.direccion, c.lat, c.lon,
       p.olt_id AS olt, p.slot, p.puerto AS puerto_pon,
       f.troncal_id AS troncal, f.hilo, f.tubo_color, f.hilo_color,
       f.manga_id AS manga, f.distribucion_id AS distribucion,
       f.ramal_id AS ramal, f.ramal_hilo,
       r.rol, r.padre_caja_id AS padre, r.splitter_salida, r.fibra_tubo AS caja_tubo, r.fibra_color AS caja_color,
       s.relacion AS splitter,
       r.orden_ruta AS orden, r.num_puertos AS puertos,
       r.dist_tramo_m AS tramo_m, r.dist_acum_m AS cable_desde_nodo_m,
       SUM(cp.estado = 'activo') AS activos,
       SUM(cp.estado = 'suspendido') AS suspendidos,
       SUM(cp.estado = 'libre') AS libres,
       SUM(cp.estado = 'danado') AS danados
FROM cajas c
JOIN caja_red r ON r.caja_id = c.id
JOIN pon_puertos p ON p.id = r.pon_id
JOIN pon_fibra f ON f.pon_id = p.id
LEFT JOIN splitters s ON s.caja_id = c.id
LEFT JOIN caja_puertos cp ON cp.caja_id = c.id
{where}
GROUP BY c.id
ORDER BY p.slot, p.puerto, r.orden_ruta
"""


class RedRepository:
    """Lecturas de la red. Solo lectura: el bot no modifica la red."""

    def __init__(self, db_path: str):
        self.db_path = db_path

    def _query(self, sql: str, params: tuple = ()) -> List[Dict]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            return [dict(r) for r in conn.execute(sql, params).fetchall()]

    # ---------- Consultas que puede usar la IA (solo códigos) ----------

    def resumen_red(self) -> Dict:
        totales = self._query("""
            SELECT COUNT(DISTINCT caja_id) AS cajas, COUNT(*) AS puertos_caja,
                   SUM(estado='activo') AS activos, SUM(estado='suspendido') AS suspendidos,
                   SUM(estado='libre') AS libres, SUM(estado='danado') AS danados
            FROM caja_puertos""")[0]
        por_slot = self._query("""
            SELECT p.olt_id AS olt, p.slot, COUNT(DISTINCT p.id) AS puertos_pon,
                   COUNT(DISTINCT r.caja_id) AS cajas,
                   SUM(cp.estado='activo') AS activos, SUM(cp.estado='suspendido') AS suspendidos,
                   SUM(cp.estado='libre') AS libres, SUM(cp.estado='danado') AS danados
            FROM pon_puertos p
            LEFT JOIN caja_red r ON r.pon_id = p.id
            LEFT JOIN caja_puertos cp ON cp.caja_id = r.caja_id
            GROUP BY p.olt_id, p.slot ORDER BY p.olt_id, p.slot""")
        return {"totales": totales, "por_slot": por_slot}

    def hoja_de_ruta(self, slot: Optional[int] = None, puerto_pon: Optional[int] = None) -> List[Dict]:
        conds, params = [], []
        if slot is not None:
            conds.append("p.slot = ?")
            params.append(slot)
        if puerto_pon is not None:
            conds.append("p.puerto = ?")
            params.append(puerto_pon)
        where = ("WHERE " + " AND ".join(conds)) if conds else ""
        return self._query(_CAJAS_SQL.format(where=where), tuple(params))

    def info_caja(self, caja_id: str) -> Optional[Dict]:
        cajas = self._query(_CAJAS_SQL.format(where="WHERE UPPER(c.id) = UPPER(?)"), (caja_id.strip(),))
        if not cajas:
            return None
        caja = cajas[0]
        caja["detalle_puertos"] = self._query(
            "SELECT puerto, estado, cliente_codigo, onu_serial FROM caja_puertos "
            "WHERE caja_id = ? ORDER BY puerto", (caja["caja"],))
        return caja

    def buscar_cliente(self, codigo: str) -> Optional[Dict]:
        rows = self._query("""
            SELECT cp.cliente_codigo, cp.estado, cp.onu_serial, cp.puerto AS puerto_caja,
                   c.id AS caja, c.direccion AS direccion_caja, c.lat, c.lon,
                   p.olt_id AS olt, p.slot, p.puerto AS puerto_pon, r.orden_ruta AS orden,
                   f.troncal_id AS troncal, f.hilo, f.tubo_color, f.hilo_color, f.manga_id AS manga,
                   r.dist_acum_m AS cable_desde_nodo_m
            FROM caja_puertos cp
            JOIN cajas c ON c.id = cp.caja_id
            JOIN caja_red r ON r.caja_id = c.id
            JOIN pon_puertos p ON p.id = r.pon_id
            JOIN pon_fibra f ON f.pon_id = p.id
            WHERE UPPER(cp.cliente_codigo) = UPPER(?)""", (codigo.strip(),))
        return rows[0] if rows else None

    def info_pon(self, slot: int, puerto_pon: int) -> Optional[Dict]:
        """Un puerto PON: hilo y colores en la troncal, manga de derivación, cable de distribución y sus cajas."""
        rows = self._query("""
            SELECT p.id AS pon_id, p.olt_id AS olt, p.slot, p.puerto AS puerto_pon,
                   f.troncal_id AS troncal, t.hilos AS hilos_troncal, f.hilo, f.tubo_color, f.hilo_color,
                   f.manga_id AS manga, m.dist_nodo_m AS manga_a_nodo_m,
                   f.ramal_id AS ramal, f.ramal_hilo, m.origen_manga_id AS ramal_nace_en_manga,
                   f.distribucion_id AS distribucion, d.longitud_m AS distribucion_m
            FROM pon_puertos p
            JOIN pon_fibra f ON f.pon_id = p.id
            JOIN cables t ON t.id = f.troncal_id
            JOIN mangas m ON m.id = f.manga_id
            JOIN cables d ON d.id = f.distribucion_id
            WHERE p.slot = ? AND p.puerto = ?""", (slot, puerto_pon))
        if not rows:
            return None
        pon = rows[0]
        pon["cajas"] = self.hoja_de_ruta(slot, puerto_pon)
        return pon

    def info_troncal(self, troncal_id: str) -> Optional[Dict]:
        cab = self._query("SELECT id, hilos, longitud_m FROM cables WHERE tipo='troncal' AND UPPER(id)=UPPER(?)",
                          (troncal_id.strip(),))
        if not cab:
            return None
        t = cab[0]
        t["mangas"] = self._query("SELECT id, orden, dist_nodo_m, lat, lon, ramal_id AS ramal FROM mangas "
                                  "WHERE troncal_id = ? ORDER BY orden", (t["id"],))
        t["ramales"] = self._query("""SELECT c.id, c.hilos, c.longitud_m,
                                             (SELECT origen_manga_id FROM mangas m WHERE m.ramal_id = c.id LIMIT 1) AS nace_en_manga,
                                             (SELECT COUNT(*) FROM pon_fibra f WHERE f.ramal_id = c.id) AS hilos_en_uso
                                      FROM cables c WHERE c.tipo = 'ramal' AND c.id LIKE ? ORDER BY c.id""",
                                   ("RM-T" + t["id"][3:].lstrip("0") + "-%",))
        t["hilos_en_uso"] = self._query("""
            SELECT f.hilo, f.tubo_color, f.hilo_color, p.slot, p.puerto AS puerto_pon, f.manga_id AS manga
            FROM pon_fibra f JOIN pon_puertos p ON p.id = f.pon_id
            WHERE f.troncal_id = ? ORDER BY f.hilo""", (t["id"],))
        t["hilos_libres"] = t["hilos"] - len(t["hilos_en_uso"])
        return t

    def info_manga(self, manga_id: str) -> Optional[Dict]:
        rows = self._query("""SELECT m.id, m.troncal_id AS troncal, m.ramal_id AS ramal,
                                     m.origen_manga_id AS ramal_nace_en_manga, m.orden, m.dist_nodo_m, m.lat, m.lon
                              FROM mangas m WHERE UPPER(m.id) = UPPER(?)""", (manga_id.strip(),))
        if not rows:
            return None
        m = rows[0]
        m["hilos_derivados"] = self._query("""
            SELECT f.hilo, f.tubo_color, f.hilo_color, p.slot, p.puerto AS puerto_pon, f.distribucion_id AS distribucion
            FROM pon_fibra f JOIN pon_puertos p ON p.id = f.pon_id
            WHERE f.manga_id = ? ORDER BY f.hilo""", (m["id"],))
        return m

    def lista_troncales(self) -> List[Dict]:
        return self._query("""
            SELECT c.id, c.hilos, c.longitud_m,
                   (SELECT COUNT(*) FROM mangas m WHERE m.troncal_id = c.id) AS mangas,
                   (SELECT COUNT(*) FROM pon_fibra f WHERE f.troncal_id = c.id) AS hilos_en_uso
            FROM cables c WHERE c.tipo = 'troncal' ORDER BY c.id""")

    def longitud_cables(self, cajas: List[Dict]) -> Dict:
        """Metros de troncal y de distribución involucrados (cada cable se cuenta una sola vez)."""
        out = {"troncal_m": 0.0, "ramal_m": 0.0, "distribucion_m": 0.0}
        ids = sorted({c["troncal"] for c in cajas} | {c["distribucion"] for c in cajas}
                     | {c["ramal"] for c in cajas if c.get("ramal")})
        marks = ",".join("?" * len(ids))
        clave = {"troncal": "troncal_m", "ramal": "ramal_m", "distribucion": "distribucion_m"}
        for r in self._query(f"SELECT tipo, longitud_m FROM cables WHERE id IN ({marks})", tuple(ids)):
            out[clave[r["tipo"]]] += r["longitud_m"] or 0
        return {k: round(v) for k, v in out.items()}

    def _geometrias(self, cajas: List[Dict]) -> Dict:
        """Geometría (calles) de las troncales y distribuciones involucradas, y las mangas."""
        troncales = sorted({c["troncal"] for c in cajas})
        distribuciones = sorted({c["distribucion"] for c in cajas})
        ramales = sorted({c["ramal"] for c in cajas if c.get("ramal")})
        cables = {}
        for ids in (troncales, ramales, distribuciones):
            if not ids:
                continue
            marks = ",".join("?" * len(ids))
            for r in self._query(f"SELECT id, tipo, geometria FROM cables WHERE id IN ({marks})", tuple(ids)):
                cables[r["id"]] = {"tipo": r["tipo"], "geometria": json.loads(r["geometria"])}
        mangas = {m["id"]: m for m in self._query("SELECT * FROM mangas")}
        usadas = sorted({c["manga"] for c in cajas})
        return {"troncales": troncales, "ramales": ramales, "cables": cables, "mangas": [mangas[i] for i in usadas if i in mangas]}

    def cajas_con_libres(self, minimo: int = 1, slot: Optional[int] = None, limite: int = 15) -> List[Dict]:
        where = "WHERE p.slot = ?" if slot is not None else ""
        params = (slot,) if slot is not None else ()
        cajas = [c for c in self._query(_CAJAS_SQL.format(where=where), params) if (c["libres"] or 0) >= minimo]
        cajas.sort(key=lambda c: -(c["libres"] or 0))
        return cajas[:limite]

    def buscar_cajas(self, texto: str, limite: int = 10) -> List[Dict]:
        like = f"%{texto.strip()}%"
        rows = self._query(_CAJAS_SQL.format(
            where="WHERE c.id LIKE ? OR c.nombre LIKE ? OR c.direccion LIKE ?"), (like, like, like))
        return rows[:limite]

    # ---------- Datos personales: SOLO uso local, nunca a la IA ----------

    def get_clientes_privados(self, codigos: List[str]) -> Dict[str, Dict]:
        if not codigos:
            return {}
        marks = ",".join("?" * len(codigos))
        rows = self._query(f"SELECT * FROM clientes WHERE codigo IN ({marks})", tuple(codigos))
        return {r["codigo"]: r for r in rows}

    # ---------- Exportar ----------

    @staticmethod
    def exportar_hoja_ruta_csv(cajas: List[Dict], nombre: str) -> Path:
        """Escribe la hoja de ruta en CSV (abre directo en Excel) y devuelve la ruta del archivo."""
        path = Path(tempfile.gettempdir()) / nombre
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["OLT", "Slot", "Puerto PON", "Troncal", "Hilo", "Color tubo", "Color hilo", "Manga",
                        "Orden", "Caja", "Dirección", "Tramo (m)", "Cable desde nodo (m)", "Puertos",
                        "Activos", "Suspendidos", "Libres", "Dañados", "Google Maps"])
            for c in cajas:
                w.writerow([c["olt"], c["slot"], c["puerto_pon"], c["troncal"], c["hilo"], c["tubo_color"],
                            c["hilo_color"], c["manga"], c["orden"], c["caja"], c["direccion"],
                            c["tramo_m"], c["cable_desde_nodo_m"], c["puertos"], c["activos"],
                            c["suspendidos"], c["libres"], c["danados"],
                            f"https://maps.google.com/?q={c['lat']},{c['lon']}"])
        return path

    def get_olt(self, olt_id: Optional[str] = None) -> Optional[Dict]:
        rows = self._query("SELECT * FROM olts WHERE id = ?", (olt_id,)) if olt_id else self._query("SELECT * FROM olts LIMIT 1")
        return rows[0] if rows else None

    def exportar_rutas_png(self, cajas: List[Dict], nombre: str) -> Path:
        """Imagen PNG del mapa (se ve en el teléfono): nodo, cajas y cable de cada PON sobre OpenStreetMap."""
        from staticmap import CircleMarker, Line, StaticMap

        class StaticMapCache(StaticMap):
            """Guarda las teselas de OSM en disco: la 1ª vez descarga, después es instantáneo."""
            CACHE = Path("data/tile_cache")

            def get(self, url, **kwargs):
                archivo = self.CACHE / url.split("://", 1)[1].replace("/", "_")
                if archivo.exists():
                    return 200, archivo.read_bytes()
                status, content = super().get(url, **kwargs)
                if status == 200:
                    self.CACHE.mkdir(parents=True, exist_ok=True)
                    archivo.write_bytes(content)
                return status, content

        paleta = ["#e6194b", "#3cb44b", "#4363d8", "#f58231", "#911eb4", "#42d4f4", "#f032e6", "#bfef45",
                  "#469990", "#9a6324", "#800000", "#808000", "#000075", "#a9a9a9", "#ffe119", "#000000"]
        olts = {o["id"]: o for o in self._query("SELECT * FROM olts")}
        rutas: Dict[tuple, List[Dict]] = {}
        for c in cajas:
            rutas.setdefault((c["olt"], c["slot"], c["puerto_pon"]), []).append(c)
        un_slot = len({k[1] for k in rutas}) == 1

        m = StaticMapCache(1280, 1280, padding_x=40, padding_y=40,
                      url_template="https://tile.openstreetmap.org/{z}/{x}/{y}.png",
                      headers={"User-Agent": "CajaCercanaBot/1.0 (bot de pruebas)"}, tile_request_timeout=10)
        geo = self._geometrias(cajas)
        # 1) Troncales (gruesas, oscuras), por debajo de todo
        for tid in geo["troncales"]:
            pts = [tuple(p) for p in geo["cables"][tid]["geometria"]]
            m.add_line(Line(pts, "white", 9))
            m.add_line(Line(pts, "#1f1f1f", 6))
        for rid in geo["ramales"]:  # ramales (derivaciones): más finos, gris
            pts = [tuple(p) for p in geo["cables"][rid]["geometria"]]
            m.add_line(Line(pts, "white", 7))
            m.add_line(Line(pts, "#6b6b6b", 4))
        # 2) Cables de distribución de cada PON, siguiendo las calles
        for i, ((olt, slot, pon), lista) in enumerate(sorted(rutas.items())):
            # Con un solo slot: un color por PON. Con varios: un color por slot.
            color = paleta[(pon - 1) % len(paleta)] if un_slot else paleta[(slot - 1) * 4 % len(paleta)]
            lista = sorted(lista, key=lambda c: c["orden"])
            pts = [tuple(p) for p in geo["cables"][lista[0]["distribucion"]]["geometria"]]
            m.add_line(Line(pts, color, 4))
            for c in lista:
                m.add_marker(CircleMarker((c["lon"], c["lat"]), "white", 9))
                m.add_marker(CircleMarker((c["lon"], c["lat"]), color, 6))
        # 3) Mangas de empalme (naranja con borde negro)
        for mg in geo["mangas"]:
            m.add_marker(CircleMarker((mg["lon"], mg["lat"]), "black", 16))
            m.add_marker(CircleMarker((mg["lon"], mg["lat"]), "#ff8c00", 11))
        for o in olts.values():
            if o["id"] in {k[0] for k in rutas}:
                m.add_marker(CircleMarker((o["lon"], o["lat"]), "black", 22))
                m.add_marker(CircleMarker((o["lon"], o["lat"]), "yellow", 14))

        path = Path(tempfile.gettempdir()) / nombre
        m.render().save(path)
        return path

    def enlace_google_maps_ruta(self, cajas: List[Dict]) -> Optional[str]:
        """Ruta navegable en Google Maps: nodo -> manga -> caja 1 -> caja 2 ... (máx. 10 puntos, funciona en la app)."""
        if not cajas:
            return None
        cajas = sorted(cajas, key=lambda c: c["orden"])
        o = self.get_olt(cajas[0]["olt"])
        manga = self._query("SELECT lat, lon FROM mangas WHERE id = ?", (cajas[0]["manga"],))
        puntos = (([f'{o["lat"]},{o["lon"]}'] if o else [])
                  + ([f'{manga[0]["lat"]},{manga[0]["lon"]}'] if manga else [])
                  + [f'{c["lat"]},{c["lon"]}' for c in cajas])
        if len(puntos) > 10:
            return None
        return "https://www.google.com/maps/dir/" + "/".join(puntos)

    def exportar_rutas_kml(self, cajas: List[Dict], nombre: str) -> Path:
        """KML con el nodo, las cajas y el recorrido del cable de cada puerto PON (Google Earth / My Maps)."""
        from xml.sax.saxutils import escape

        # Color por slot (formato KML aabbggrr)
        colores = ["ff0000ff", "ff00a5ff", "ff00c800", "ffff0000", "ffff00ff", "ffffff00", "ff0080ff", "ff808080"]
        olts = {o["id"]: o for o in self._query("SELECT * FROM olts")}

        rutas: Dict[tuple, List[Dict]] = {}
        for c in cajas:
            rutas.setdefault((c["olt"], c["slot"], c["puerto_pon"]), []).append(c)

        out = ['<?xml version="1.0" encoding="UTF-8"?>',
               '<kml xmlns="http://www.opengis.net/kml/2.2"><Document>',
               f"<name>{escape(nombre)}</name>"]
        for i, color in enumerate(colores, 1):
            out.append(f'<Style id="slot{i}"><LineStyle><color>{color}</color><width>3</width></LineStyle>'
                       f'<IconStyle><color>{color}</color><scale>0.7</scale></IconStyle></Style>')
        out.append('<Style id="nodo"><IconStyle><scale>1.4</scale><Icon><href>'
                   'http://maps.google.com/mapfiles/kml/shapes/star.png</href></Icon></IconStyle></Style>')

        for olt in {k[0] for k in rutas}:
            o = olts.get(olt)
            if o:
                out.append(f'<Placemark><name>{escape(o["nombre"])}</name><styleUrl>#nodo</styleUrl>'
                           f'<Point><coordinates>{o["lon"]},{o["lat"]},0</coordinates></Point></Placemark>')

        geo = self._geometrias(cajas)
        out.append('<Style id="troncal"><LineStyle><color>ff1f1f1f</color><width>6</width></LineStyle></Style>')
        out.append('<Style id="manga"><IconStyle><color>ff008cff</color><scale>1.1</scale><Icon><href>'
                   'http://maps.google.com/mapfiles/kml/shapes/square.png</href></Icon></IconStyle></Style>')
        out.append("<Folder><name>Troncales y mangas</name>")
        for tid in geo["troncales"]:
            coords = " ".join(f"{p[0]},{p[1]},0" for p in geo["cables"][tid]["geometria"])
            out.append(f'<Placemark><name>{tid}</name><styleUrl>#troncal</styleUrl><LineString><tessellate>1</tessellate>'
                       f'<coordinates>{coords}</coordinates></LineString></Placemark>')
        for rid in geo["ramales"]:
            coords = " ".join(f"{p[0]},{p[1]},0" for p in geo["cables"][rid]["geometria"])
            out.append(f'<Placemark><name>{rid} (ramal)</name><styleUrl>#troncal</styleUrl><LineString><tessellate>1</tessellate>'
                       f'<coordinates>{coords}</coordinates></LineString></Placemark>')
        for mg in geo["mangas"]:
            via = f' · ramal {mg["ramal_id"]}' if mg.get("ramal_id") else ""
            out.append(f'<Placemark><name>{escape(mg["id"])}</name><styleUrl>#manga</styleUrl>'
                       f'<description>{escape(mg["troncal_id"])}{via} · {mg["dist_nodo_m"]:.0f} m desde el nodo</description>'
                       f'<Point><coordinates>{mg["lon"]},{mg["lat"]},0</coordinates></Point></Placemark>')
        out.append("</Folder>")

        for slot in sorted({k[1] for k in rutas}):
            estilo = f"#slot{(slot - 1) % len(colores) + 1}"
            out.append(f"<Folder><name>Slot {slot}</name>")
            for (olt, s, pon), lista in sorted(rutas.items()):
                if s != slot:
                    continue
                lista = sorted(lista, key=lambda c: c["orden"])
                coords = " ".join(f"{p[0]},{p[1]},0" for p in geo["cables"][lista[0]["distribucion"]]["geometria"])
                largo = lista[-1]["cable_desde_nodo_m"] or 0
                c0 = lista[0]
                out.append(f"<Folder><name>PON {slot}/{pon} ({len(lista)} cajas, {largo/1000:.2f} km)</name>")
                out.append(f'<Placemark><name>Distribución PON {slot}/{pon}</name><styleUrl>{estilo}</styleUrl>'
                           f'<description>{c0["troncal"]} hilo {c0["hilo"]} ({c0["tubo_color"]}/{c0["hilo_color"]}) '
                           f'→ {c0["manga"]} · {largo:.0f} m desde el nodo</description>'
                           f'<LineString><tessellate>1</tessellate><coordinates>{coords}</coordinates>'
                           f'</LineString></Placemark>')
                for c in lista:
                    desc = (f'{c["direccion"]}\nOrden {c["orden"]} | tramo {c["tramo_m"]:.0f} m | '
                            f'{c["cable_desde_nodo_m"]:.0f} m desde nodo\n'
                            f'Puertos {c["puertos"]}: {c["activos"]} activos, {c["suspendidos"]} susp., '
                            f'{c["libres"]} libres, {c["danados"]} dañados')
                    out.append(f'<Placemark><name>{escape(c["caja"])}</name><styleUrl>{estilo}</styleUrl>'
                               f'<description>{escape(desc)}</description>'
                               f'<Point><coordinates>{c["lon"]},{c["lat"]},0</coordinates></Point></Placemark>')
                out.append("</Folder>")
            out.append("</Folder>")
        out.append("</Document></kml>")

        path = Path(tempfile.gettempdir()) / nombre
        path.write_text("\n".join(out), encoding="utf-8")
        return path
