"""Agente de red con Gemini (function calling).

Gemini decide qué herramienta usar, el bot la ejecuta contra la base de datos local
y Gemini redacta la respuesta con los datos reales.

Privacidad: las herramientas devuelven solo códigos (CLI-xxxxx, cajas, ONU).
Nombres, cédulas y teléfonos nunca salen de esta máquina.
"""

import asyncio
import json
import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from google import genai
from google.genai import types

from ..db.red import RedRepository
from .cortes import CortesService

logger = logging.getLogger(__name__)

MAX_PASOS = 5               # máximo de rondas herramienta -> Gemini por mensaje
MAX_CAJAS_EN_TEXTO = 12     # más que esto: se manda la hoja de ruta como archivo

SYSTEM_PROMPT = """Eres el asistente de red de un ISP de fibra óptica (GPON) en {city}, Ecuador.
Ayudas a técnicos por Telegram. La red es: OLT -> Slot -> Puerto PON -> Caja NAP -> Puerto de caja -> Cliente.
Los IDs de caja tienen el formato MC-SPP-OO (S=slot, PP=puerto PON, OO=orden en la ruta), ej. MC-103-04.
Planta externa: del nodo salen cables TRONCALES (TR-01..., de 24/48/96 hilos) por las calles hasta MANGAS de
empalme (MG-T2-03 = troncal 2, manga 3). Cada puerto PON usa UN hilo de una troncal (con color de tubo e hilo,
código TIA-598), que se deriva en una manga hacia un cable de DISTRIBUCIÓN (DI-103) que recorre sus cajas en orden.
Las zonas laterales se alimentan con RAMALES (RM-T2-01, de 6/12/24 hilos) que nacen en una manga de la troncal;
si un PON tiene "ramal", su hilo de troncal pasa por esa manga y continúa por el ramal (ramal_hilo).
Cada caja está documentada como PRINCIPAL (cuelga del PON, lleva un splitter 1x4/1x8/1x16 y le entra la fibra del
PON) o SECUNDARIA (cuelga de una salida del splitter de su caja principal, con su propio hilo: tubo y color). Esa
asignación de hilos la define el técnico al armar la caja y NO sigue una regla fija: usa siempre el campo
"documentacion" de las herramientas y nunca supongas qué hilo usa una caja.
Hay metros por tramo y acumulados desde el nodo; las distancias son por las calles (ruteo), no en línea recta.

Cortes de fibra (OTDR): el técnico mide desde el nodo y da la distancia del evento y el puerto PON medido. Usa
localizar_corte (necesita slot, puerto PON y distancia en metros). Si falta el puerto PON, PREGÚNTALO antes de
calcular: nunca lo adivines. Si en cambio dicen QUÉ CABLE está roto y a qué distancia ("troncal 1 a 4 km" = TR-01
a 4000 m), usa corte_en_cable: no necesita el PON y responde cuántos puertos PON, cajas y clientes quedan afectados. Si el técnico no dice desde dónde midió, asume que fue desde el nodo/OLT. Explica el
resultado en pocas líneas: tramo y cable donde cae, entre qué puntos, margen de error, cuántos hilos/PON y clientes
activos están afectados y la prioridad de empalme (primero los hilos con más clientes activos). Cuando hay un corte en un
cable, LISTA todos los PON posiblemente afectados con su ETIQUETADO, una línea por PON, en el orden de prioridad:
"PON 1/3 · TR-01 hilo 3 · tubo Azul · hilo Verde · 45 clientes activos" (usa el campo etiqueta tal cual), y debajo, en
una línea corta, los PON que NO se afectan por salir antes del corte (con su manga). NO escribas listas de
clientes: van en el archivo HTML adjunto, donde el técnico marca cuáles ya subieron tras la fusión. Si el resultado es
"fin_del_enlace" o "fuera_de_rango", dilo claramente y no lo presentes como corte. impacto_corte sirve para
"qué se afecta si falla X" sin traza.

Reglas:
- Usa SIEMPRE las herramientas para obtener datos. NUNCA inventes cajas, clientes, puertos ni cifras.
- Si una herramienta no encuentra nada, dilo claramente.
- Los clientes se identifican solo por código (CLI-00123). No tienes nombres, cédulas ni teléfonos:
  si los piden, indica que un administrador puede verlos con el comando /cliente CODIGO.
- Si el usuario quiere la caja más cercana a donde está, usa pedir_ubicacion.
- Responde en español, breve y en texto plano apto para Telegram (sin tablas Markdown, sin **).
  Usa listas simples con guiones y emojis con moderación.
- Si se generó un archivo o imagen, menciona que se envía adjunto. No escribas URLs: los botones los pone el bot.
- Solo ayudas con la red. Si preguntan otra cosa, redirige amablemente.
"""

TOOLS = types.Tool(function_declarations=[
    types.FunctionDeclaration(
        name="resumen_red",
        description="Totales de la red: cajas, clientes activos/suspendidos, puertos libres y dañados, y ocupación por slot.",
        parameters={"type": "OBJECT", "properties": {}},
    ),
    types.FunctionDeclaration(
        name="hoja_de_ruta",
        description=("Lista las cajas ordenadas por slot, puerto PON y orden físico en la ruta, con su ocupación. "
                     "Sin filtros devuelve toda la red. Si son muchas cajas se genera un archivo CSV adjunto."),
        parameters={"type": "OBJECT", "properties": {
            "slot": {"type": "INTEGER", "description": "Número de slot/tarjeta de la OLT (opcional)"},
            "puerto_pon": {"type": "INTEGER", "description": "Número de puerto PON dentro del slot (opcional)"},
        }},
    ),
    types.FunctionDeclaration(
        name="info_caja",
        description="Detalle de una caja: ubicación en la red, dirección y el estado de cada uno de sus puertos con el código de cliente y ONU.",
        parameters={"type": "OBJECT", "properties": {
            "caja_id": {"type": "STRING", "description": "ID de la caja, ej. MC-103-04"},
        }, "required": ["caja_id"]},
    ),
    types.FunctionDeclaration(
        name="info_pon",
        description=("Un puerto PON: troncal y hilo que lo alimentan (con colores de tubo e hilo), manga donde se deriva, "
                     "cable de distribución y sus cajas en orden."),
        parameters={"type": "OBJECT", "properties": {
            "slot": {"type": "INTEGER", "description": "Slot de la OLT"},
            "puerto_pon": {"type": "INTEGER", "description": "Puerto PON dentro del slot"},
        }, "required": ["slot", "puerto_pon"]},
    ),
    types.FunctionDeclaration(
        name="info_troncal",
        description=("Un cable troncal (ej. TR-02): hilos totales, en uso y libres, mangas con su distancia al nodo "
                     "y qué PON usa cada hilo. Sin argumento lista todas las troncales."),
        parameters={"type": "OBJECT", "properties": {
            "troncal_id": {"type": "STRING", "description": "ID de la troncal, ej. TR-02 (opcional)"},
        }},
    ),
    types.FunctionDeclaration(
        name="info_manga",
        description="Una manga de empalme (ej. MG-T2-03): su troncal, distancia al nodo y los hilos derivados con sus PON.",
        parameters={"type": "OBJECT", "properties": {
            "manga_id": {"type": "STRING", "description": "ID de la manga, ej. MG-T2-03"},
        }, "required": ["manga_id"]},
    ),
    types.FunctionDeclaration(
        name="buscar_cliente",
        description="Dónde está conectado un cliente: OLT, slot, puerto PON, caja, puerto de la caja, ONU y estado.",
        parameters={"type": "OBJECT", "properties": {
            "codigo": {"type": "STRING", "description": "Código del cliente, ej. CLI-00123"},
        }, "required": ["codigo"]},
    ),
    types.FunctionDeclaration(
        name="cajas_con_puertos_libres",
        description="Cajas con más puertos libres, para instalar clientes nuevos.",
        parameters={"type": "OBJECT", "properties": {
            "minimo": {"type": "INTEGER", "description": "Mínimo de puertos libres (por defecto 1)"},
            "slot": {"type": "INTEGER", "description": "Filtrar por slot (opcional)"},
        }},
    ),
    types.FunctionDeclaration(
        name="buscar_cajas",
        description="Busca cajas por ID, nombre o calle/dirección (ej. 'Soasti', 'MC-2').",
        parameters={"type": "OBJECT", "properties": {
            "texto": {"type": "STRING", "description": "Texto a buscar"},
        }, "required": ["texto"]},
    ),
    types.FunctionDeclaration(
        name="mapa_rutas",
        description=("Mapa con el nodo, las cajas y el recorrido del cable de cada puerto PON. "
                     "Por defecto envía una IMAGEN que se ve en el teléfono; si es un solo puerto PON añade un "
                     "botón de Google Maps para navegar caja por caja. Usa formato 'kml' solo si piden KML o Google Earth."),
        parameters={"type": "OBJECT", "properties": {
            "slot": {"type": "INTEGER", "description": "Filtrar por slot (opcional)"},
            "puerto_pon": {"type": "INTEGER", "description": "Filtrar por puerto PON (opcional)"},
            "formato": {"type": "STRING", "enum": ["imagen", "kml"], "description": "imagen (por defecto) o kml"},
        }},
    ),
    types.FunctionDeclaration(
        name="localizar_corte",
        description=("Ubica un corte o evento de una traza OTDR: dada la distancia medida desde el nodo y el puerto PON "
                     "medido, dice en qué tramo cae, entre qué mangas/cajas, y qué hilos y clientes activos quedan "
                     "afectados (ordenados por prioridad de empalme). Genera un archivo HTML de reparación que el bot "
                     "envía adjunto. Solo devuelve cantidades, no lista clientes."),
        parameters={"type": "OBJECT", "properties": {
            "slot": {"type": "INTEGER", "description": "Slot de la OLT del PON medido"},
            "puerto_pon": {"type": "INTEGER", "description": "Puerto PON medido"},
            "distancia_m": {"type": "NUMBER", "description": "Distancia del evento en METROS desde el nodo (convierte km a m)"},
            "holgura_pct": {"type": "NUMBER", "description": "Opcional: % de fibra extra sobre el cable (por defecto 2)"},
        }, "required": ["slot", "puerto_pon", "distancia_m"]},
    ),
    types.FunctionDeclaration(
        name="corte_en_cable",
        description=("Un cable TRONCAL o RAMAL roto a cierta distancia del nodo (sin saber qué PON se midió): dice cuántos "
                     "puertos PON, cajas y clientes activos quedan afectados y cuáles no. Úsala cuando el usuario dé "
                     "el cable y la distancia, ej. 'roto el troncal 1 a 4 km' = TR-01 a 4000 m. Genera el archivo de "
                     "reparación adjunto."),
        parameters={"type": "OBJECT", "properties": {
            "cable_id": {"type": "STRING", "description": "ID del cable: TR-01..TR-04 (troncal) o RM-T2-01 (ramal)"},
            "distancia_m": {"type": "NUMBER", "description": "Distancia del corte en METROS desde el nodo (km x 1000)"},
            "holgura_pct": {"type": "NUMBER", "description": "Opcional: % de fibra extra sobre el cable (por defecto 2)"},
        }, "required": ["cable_id", "distancia_m"]},
    ),
    types.FunctionDeclaration(
        name="impacto_corte",
        description=("Qué se afecta si falla un elemento completo: una troncal (TR-02), un ramal (RM-T2-01), una manga "
                     "(MG-T2-03), una caja y las siguientes de su PON (MC-103-04) o un puerto PON (1/3). Devuelve hilos y "
                     "cantidad de clientes por prioridad y genera el archivo de reparación adjunto."),
        parameters={"type": "OBJECT", "properties": {
            "elemento": {"type": "STRING", "description": "ID del elemento, ej. TR-02, RM-T2-01, MG-T2-03, MC-103-04 o 1/3"},
        }, "required": ["elemento"]},
    ),
    types.FunctionDeclaration(
        name="pedir_ubicacion",
        description="Pide al usuario su ubicación GPS para encontrar la caja más cercana a donde está.",
        parameters={"type": "OBJECT", "properties": {}},
    ),
])


@dataclass
class AgentReply:
    """Respuesta del agente + acciones que el bot debe ejecutar."""
    texto: str
    pedir_ubicacion: bool = False
    archivos: List[Path] = field(default_factory=list)
    enlaces: List[tuple] = field(default_factory=list)
    herramientas_usadas: List[str] = field(default_factory=list)


class _Turno:
    """Herramientas ligadas a un mensaje concreto (acumulan archivos/acciones)."""

    def __init__(self, red: RedRepository, es_admin: bool = False):
        self.red = red
        self.cortes = CortesService(red)
        self.es_admin = es_admin
        self.pedir_ubicacion = False
        self.archivos: List[Path] = []
        self.enlaces: List[tuple] = []  # (texto del botón, url)

    def ejecutar(self, nombre: str, args: Dict[str, Any]) -> Any:
        fn: Optional[Callable] = getattr(self, f"t_{nombre}", None)
        if fn is None:
            return {"error": f"herramienta desconocida: {nombre}"}
        try:
            return fn(**args)
        except Exception as e:
            logger.exception(f"Error en herramienta {nombre}")
            return {"error": str(e)}

    # --- herramientas ---

    def t_resumen_red(self):
        return self.red.resumen_red()

    def t_hoja_de_ruta(self, slot=None, puerto_pon=None):
        slot = int(slot) if slot is not None else None
        puerto_pon = int(puerto_pon) if puerto_pon is not None else None
        cajas = self.red.hoja_de_ruta(slot, puerto_pon)
        if not cajas:
            return {"cajas": 0, "mensaje": "No hay cajas con esos filtros"}
        if len(cajas) <= MAX_CAJAS_EN_TEXTO:
            return {"cajas": len(cajas), "lista": [_resumen_caja(c) for c in cajas]}
        sufijo = (f"_slot{slot}" if slot is not None else "") + (f"_pon{puerto_pon}" if puerto_pon is not None else "")
        archivo = self.red.exportar_hoja_ruta_csv(cajas, f"hoja_ruta{sufijo}_{datetime.now():%Y%m%d_%H%M%S}.csv")
        self.archivos.append(archivo)
        por_pon: Dict[str, Dict] = {}
        for c in cajas:
            k = f"slot {c['slot']} / PON {c['puerto_pon']}"
            d = por_pon.setdefault(k, {"cajas": 0, "clientes": 0, "libres": 0})
            d["cajas"] += 1
            d["clientes"] += (c["activos"] or 0) + (c["suspendidos"] or 0)
            d["libres"] += c["libres"] or 0
        return {"cajas": len(cajas), "archivo_adjunto": archivo.name,
                "nota": "La lista completa va en el archivo CSV adjunto (se envía automáticamente).",
                "resumen_por_puerto_pon": por_pon if len(por_pon) <= 16 else f"{len(por_pon)} puertos PON (ver archivo)"}

    def t_info_caja(self, caja_id):
        caja = self.red.info_caja(caja_id)
        if not caja:
            return {"error": f"No existe la caja {caja_id}"}
        out = _resumen_caja(caja)
        out["puertos_detalle"] = caja["detalle_puertos"]
        return out

    def t_info_pon(self, slot, puerto_pon):
        pon = self.red.info_pon(int(slot), int(puerto_pon))
        if not pon:
            return {"error": f"No existe el puerto PON {slot}/{puerto_pon}"}
        cajas = pon.pop("cajas")
        pon.pop("pon_id", None)
        pon["cajas"] = [_resumen_caja(c) for c in cajas]
        return pon

    def t_info_troncal(self, troncal_id=None):
        if not troncal_id:
            return {"troncales": self.red.lista_troncales()}
        t = self.red.info_troncal(troncal_id)
        if not t:
            return {"error": f"No existe la troncal {troncal_id}"}
        for m in t["mangas"]:  # coordenadas no hacen falta para responder
            m.pop("lat", None)
            m.pop("lon", None)
        return t

    def t_info_manga(self, manga_id):
        m = self.red.info_manga(manga_id)
        if not m:
            return {"error": f"No existe la manga {manga_id}"}
        m.pop("lat", None)
        m.pop("lon", None)
        return m

    def t_buscar_cliente(self, codigo):
        r = self.red.buscar_cliente(codigo)
        return r or {"error": f"No existe el cliente {codigo}"}

    def t_cajas_con_puertos_libres(self, minimo=1, slot=None):
        cajas = self.red.cajas_con_libres(int(minimo or 1), int(slot) if slot is not None else None)
        return {"cajas": [_resumen_caja(c) for c in cajas]}

    def t_buscar_cajas(self, texto):
        cajas = self.red.buscar_cajas(texto)
        return {"cajas": [_resumen_caja(c) for c in cajas]} if cajas else {"mensaje": f"Sin resultados para '{texto}'"}

    def t_mapa_rutas(self, slot=None, puerto_pon=None, formato="imagen"):
        slot = int(slot) if slot is not None else None
        puerto_pon = int(puerto_pon) if puerto_pon is not None else None
        cajas = self.red.hoja_de_ruta(slot, puerto_pon)
        if not cajas:
            return {"error": "No hay cajas con esos filtros"}
        sufijo = (f"_slot{slot}" if slot is not None else "") + (f"_pon{puerto_pon}" if puerto_pon is not None else "")
        base = f"rutas{sufijo}_{datetime.now():%Y%m%d_%H%M%S}"
        if formato == "kml":
            archivo = self.red.exportar_rutas_kml(cajas, base + ".kml")
        else:
            archivo = self.red.exportar_rutas_png(cajas, base + ".png")
        self.archivos.append(archivo)
        # Un solo PON: botón para navegar la ruta en Google Maps
        if len({(c["slot"], c["puerto_pon"]) for c in cajas}) == 1:
            url = self.red.enlace_google_maps_ruta(cajas)
            if url:
                c0 = cajas[0]
                self.enlaces.append((f"🧭 Navegar ruta PON {c0['slot']}/{c0['puerto_pon']} en Google Maps", url))
        pons = {(c["slot"], c["puerto_pon"]) for c in cajas}
        largos = {}
        for c in cajas:
            k = (c["slot"], c["puerto_pon"])
            largos[k] = max(largos.get(k, 0), c["cable_desde_nodo_m"] or 0)
        cables = self.red.longitud_cables(cajas)
        return {"archivo_adjunto": archivo.name, "cajas": len(cajas), "puertos_pon": len(pons),
                "troncales": sorted({c["troncal"] for c in cajas}), "mangas": len({c["manga"] for c in cajas}),
                "troncal_km": round(cables["troncal_m"] / 1000, 2),
                "ramal_km": round(cables["ramal_m"] / 1000, 2),
                "distribucion_km": round(cables["distribucion_m"] / 1000, 2),
                "pon_mas_largo_m": round(max(largos.values())),
                "boton_google_maps": bool(self.enlaces),
                "nota": "Distancias por las calles (ruteo OSM); el tendido real por postes puede variar. "
                        + ("Abrir el KML en Google Earth (PC) o Google My Maps." if formato == "kml"
                           else "El mapa se envía como imagen. Para navegar caja por caja, pedir el mapa de un solo puerto PON.")}

    def _archivo_reparacion(self, res: Dict, etiqueta: str) -> Dict:
        """Devuelve el resumen para la IA y adjunta el HTML con los clientes (que la IA nunca ve)."""
        if "error" in res:
            return res
        detalle = res.get("detalle")
        if detalle and detalle["fibras"]:
            nombres = {}
            if self.es_admin:  # nombres añadidos localmente, solo para administradores
                codigos = sorted({c["codigo"] for f in detalle["fibras"] for c in f["clientes"]})
                nombres = {k: v["nombre"] for k, v in self.red.get_clientes_privados(codigos).items()}
            archivo = self.cortes.generar_html(detalle, f"reparacion_{etiqueta}_{datetime.now():%Y%m%d_%H%M%S}.html", nombres)
            self.archivos.append(archivo)
            res["resumen"]["archivo_adjunto"] = archivo.name
            ub = detalle.get("ubicacion")
            if ub and ub.get("lat") is not None:
                self.enlaces.append(("📍 Ubicación estimada del corte",
                                     f"https://www.google.com/maps?q={ub['lat']},{ub['lon']}"))
        return res["resumen"]

    def t_localizar_corte(self, slot, puerto_pon, distancia_m, holgura_pct=None):
        res = self.cortes.localizar(int(slot), int(puerto_pon), float(distancia_m), holgura_pct)
        return self._archivo_reparacion(res, f"pon{int(slot)}-{int(puerto_pon)}")

    def t_corte_en_cable(self, cable_id, distancia_m, holgura_pct=None):
        res = self.cortes.en_cable(str(cable_id), float(distancia_m), holgura_pct)
        return self._archivo_reparacion(res, str(cable_id).replace(" ", ""))

    def t_impacto_corte(self, elemento):
        res = self.cortes.impacto(str(elemento))
        return self._archivo_reparacion(res, str(elemento).replace("/", "-").replace(" ", ""))

    def t_pedir_ubicacion(self):
        self.pedir_ubicacion = True
        return {"ok": True, "nota": "El bot mostrará el botón para enviar la ubicación."}


def _resumen_caja(c: Dict) -> Dict:
    if c.get("rol") == "secundaria":
        doc = (f"SECUNDARIA: cuelga de {c['padre']} (salida {c['splitter_salida']} del splitter), "
               f"fibra tubo {c['caja_tubo']} / hilo {c['caja_color']}")
    else:
        doc = (f"PRINCIPAL: splitter {c.get('splitter') or 'sin splitter'}, entra la fibra del PON "
               f"(tubo {c.get('caja_tubo')} / hilo {c.get('caja_color')})")
    return {"caja": c["caja"], "documentacion": doc, "ruta": f"{c['olt']} slot {c['slot']} PON {c['puerto_pon']} orden {c['orden']}",
            "fibra": f"{c['troncal']} hilo {c['hilo']} ({c['tubo_color']}/{c['hilo_color']}) → {c['manga']}",
            "direccion": c["direccion"], "tramo_m": c.get("tramo_m"),
            "cable_desde_nodo_m": c.get("cable_desde_nodo_m"), "puertos": c["puertos"], "activos": c["activos"],
            "suspendidos": c["suspendidos"], "libres": c["libres"], "danados": c["danados"]}


class NetworkAgent:
    """Agente con herramientas sobre la red. Prueba los modelos en orden si uno falla."""

    def __init__(self, api_key: str, models: List[str], red: RedRepository, city: str = "Macas"):
        self.client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=15_000))
        self.models = list(dict.fromkeys(models))
        self.red = red
        self.config = types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT.format(city=city),
            tools=[TOOLS],
            temperature=0.2,
            max_output_tokens=1500,
        )

    async def leer_traza(self, imagen: bytes, mime: str = "image/jpeg") -> Optional[Dict]:
        """Lee una foto de una traza OTDR con visión de Gemini y devuelve los datos como JSON (o None si falla).
        La foto no contiene datos de clientes. Los valores pueden tener errores: el técnico debe confirmarlos."""
        prompt = (
            "Eres un asistente que lee fotos o capturas de trazas OTDR de fibra óptica. Devuelve SOLO un JSON con: "
            '"legible" (true/false), "distancia_evento_m" (número en METROS del evento principal o marcador A/B; '
            'convierte km a m; null si no se ve), "tipo_evento" (uno de: corte, fin_de_fibra, reflexion, perdida, '
            'empalme, desconocido), "perdida_db" (número o null), "longitud_total_m" (largo total del enlace en metros '
            'o null), "longitud_onda_nm" (1310/1550 o null), "notas" (una frase corta con lo que ves, incluye si hay '
            "varios eventos y sus distancias). No inventes datos que no se vean.")
        cfg = types.GenerateContentConfig(response_mime_type="application/json", temperature=0.0, max_output_tokens=600)
        parte = types.Part.from_bytes(data=imagen, mime_type=mime)
        for model in self.models:
            try:
                resp = await self.client.aio.models.generate_content(
                    model=model, contents=[types.Content(role="user", parts=[parte, types.Part.from_text(text=prompt)])],
                    config=cfg)
                datos = json.loads(resp.text)
                return datos if isinstance(datos, dict) else None
            except Exception as e:
                logger.warning(f"Lectura de traza con {model} falló: {str(e)[:150]}")
        return None

    async def responder(self, texto: str, es_admin: bool = False) -> Optional[AgentReply]:
        for model in self.models:
            try:
                reply = await self._run(model, texto, es_admin)
                if model != self.models[0]:
                    logger.info(f"Respondió el modelo de respaldo {model}")
                return reply
            except Exception as e:
                logger.warning(f"Gemini {model} falló, probando respaldo: {str(e)[:150]}")
        logger.error(f"Todos los modelos de Gemini fallaron: {self.models}")
        return None

    async def _run(self, model: str, texto: str, es_admin: bool = False) -> AgentReply:
        turno = _Turno(self.red, es_admin)
        usadas: List[str] = []
        contents: List[types.Content] = [types.Content(role="user", parts=[types.Part.from_text(text=texto)])]

        for _ in range(MAX_PASOS):
            resp = await self.client.aio.models.generate_content(model=model, contents=contents, config=self.config)
            calls = resp.function_calls or []
            if not calls:
                return AgentReply(texto=(resp.text or "").strip() or "No tengo una respuesta para eso.",
                                  pedir_ubicacion=turno.pedir_ubicacion, archivos=turno.archivos,
                                  enlaces=turno.enlaces, herramientas_usadas=usadas)

            # Guardar la petición de Gemini (incluye sus firmas de razonamiento) y responder cada llamada
            contents.append(resp.candidates[0].content)
            parts = []
            for call in calls:
                args = dict(call.args or {})
                usadas.append(f"{call.name}({json.dumps(args, ensure_ascii=False)})")
                # En un hilo aparte: generar mapas/archivos no debe congelar el bot para otros usuarios
                resultado = await asyncio.to_thread(turno.ejecutar, call.name, args)
                parts.append(types.Part.from_function_response(name=call.name, response={"resultado": resultado}))
            contents.append(types.Content(role="user", parts=parts))

        return AgentReply(texto="La consulta requirió demasiados pasos. Intenta ser más específico.",
                          pedir_ubicacion=turno.pedir_ubicacion, archivos=turno.archivos,
                          enlaces=turno.enlaces, herramientas_usadas=usadas)
