"""Alta de cajas con documentación completa: /nueva_caja (formulario guiado por Telegram).

El técnico que arma la caja la documenta ahí mismo: si es PRINCIPAL (cuelga de un puerto PON y lleva splitter) o
SECUNDARIA (cuelga de la salida de un splitter de otra caja), qué fibra le llega (buffer/tubo y color de hilo, según
TIA-598), la distancia desde el nodo (obligatoria, sirve para ubicar cortes con OTDR) y observaciones.

Solo roles admin y técnico. Cada alta queda registrada en la tabla `auditoria`.
"""

import logging
import math
import os
import re
import sqlite3
from datetime import datetime

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup, ReplyKeyboardRemove, Update
from telegram.ext import (CallbackQueryHandler, CommandHandler, ContextTypes, ConversationHandler, MessageHandler,
                          filters)

from .settings import get_settings

logger = logging.getLogger(__name__)

COLORES = ["Azul", "Naranja", "Verde", "Café", "Gris", "Blanco", "Rojo", "Negro",
           "Amarillo", "Violeta", "Rosa", "Aqua"]
ROL, PON, SPLITTER, PADRE, SALIDA, TUBO, HILO, DIST, UBIC, DUPLICADA, PUERTOS, DIR, OBS, CONFIRMAR = range(14)

# Si ya hay una caja a menos de esta distancia (GPS), el bot pregunta si es la misma antes de crear otra
DIST_MIN_CAJAS_M = float(os.getenv("CAJA_DIST_MIN_M", "80"))


def distancia_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (lat1, lon1, lat2, lon2))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(h))


def _teclado(opciones, columnas=3, prefijo=""):
    filas = [opciones[i:i + columnas] for i in range(0, len(opciones), columnas)]
    return InlineKeyboardMarkup([[InlineKeyboardButton(o, callback_data=f"{prefijo}{o}") for o in fila] for fila in filas])


class AltaCaja:
    def __init__(self):
        self.settings = get_settings()

    def _db(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.settings.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def cajas_cercanas(self, lat: float, lon: float, radio_m: float = None) -> list:
        """Cajas ya registradas a menos de `radio_m` metros (por GPS), de la más cercana a la más lejana."""
        radio = DIST_MIN_CAJAS_M if radio_m is None else radio_m
        with self._db() as c:
            filas = c.execute("""SELECT c.id, c.lat, c.lon, c.direccion, r.pon_id, r.rol
                                 FROM cajas c LEFT JOIN caja_red r ON r.caja_id = c.id""").fetchall()
        out = [dict(f, dist_m=distancia_m(lat, lon, f["lat"], f["lon"])) for f in filas]
        return sorted((f for f in out if f["dist_m"] < radio), key=lambda f: f["dist_m"])

    # ---- entrada ----

    async def inicio(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        if not self.settings.is_user_allowed(str(update.effective_user.id)):
            await update.message.reply_text("❌ No tienes permisos para registrar cajas.")
            return ConversationHandler.END
        context.user_data["alta"] = {}
        await update.message.reply_text(
            "🛠️ Alta de caja. Puedes cancelar con /cancelar.\n\n"
            "¿La caja es PRINCIPAL (cuelga de un puerto PON y lleva splitter) o SECUNDARIA (cuelga de la salida "
            "de un splitter de otra caja)?",
            reply_markup=_teclado(["principal", "secundaria"], 2, "rol:"))
        return ROL

    async def rol(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        q = update.callback_query
        await q.answer()
        rol = q.data.split(":", 1)[1]
        context.user_data["alta"]["rol"] = rol
        if rol == "principal":
            await q.message.reply_text("¿De qué puerto PON de la OLT cuelga? Escríbelo como slot/puerto, ej. 1/3")
            return PON
        await q.message.reply_text("¿De qué caja PRINCIPAL cuelga? Escribe su ID, ej. MC-103-01")
        return PADRE

    # ---- principal ----

    async def pon(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        m = re.fullmatch(r"\s*(\d+)\s*[/-]\s*(\d+)\s*", update.message.text)
        if not m:
            await update.message.reply_text("Formato no válido. Escribe slot/puerto, ej. 1/3")
            return PON
        with self._db() as c:
            r = c.execute("SELECT id FROM pon_puertos WHERE slot=? AND puerto=?", (int(m.group(1)), int(m.group(2)))).fetchone()
        if not r:
            await update.message.reply_text(f"No existe el puerto PON {m.group(1)}/{m.group(2)}. Prueba otro.")
            return PON
        a = context.user_data["alta"]
        a.update(pon_id=r["id"], slot=int(m.group(1)), puerto=int(m.group(2)))
        await update.message.reply_text("¿Qué splitter lleva la caja?", reply_markup=_teclado(["1x4", "1x8", "1x16"], 3, "spl:"))
        return SPLITTER

    async def splitter(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        q = update.callback_query
        await q.answer()
        context.user_data["alta"]["splitter"] = q.data.split(":", 1)[1]
        await q.message.reply_text("Buffer (tubo) de la fibra que ENTRA a la caja:", reply_markup=_teclado(COLORES, 3, "tubo:"))
        return TUBO

    # ---- secundaria ----

    async def padre(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        cid = update.message.text.strip().upper()
        with self._db() as c:
            p = c.execute("""SELECT r.caja_id, r.pon_id, r.dist_acum_m, s.relacion, s.num_salidas, pp.slot, pp.puerto
                             FROM caja_red r JOIN pon_puertos pp ON pp.id = r.pon_id
                             LEFT JOIN splitters s ON s.caja_id = r.caja_id
                             WHERE r.caja_id = ? AND r.rol = 'principal'""", (cid,)).fetchone()
            if not p or not p["relacion"]:
                await update.message.reply_text(f"{cid} no es una caja principal con splitter registrada. Revisa el ID.")
                return PADRE
            usadas = [r["splitter_salida"] for r in c.execute(
                "SELECT splitter_salida FROM caja_red WHERE padre_caja_id = ?", (cid,))]
        libres = [n for n in range(2, p["num_salidas"] + 1) if n not in usadas]  # la salida 1 es de la propia caja
        if not libres:
            await update.message.reply_text(f"El splitter {p['relacion']} de {cid} no tiene salidas libres.")
            return PADRE
        a = context.user_data["alta"]
        a.update(padre=cid, pon_id=p["pon_id"], slot=p["slot"], puerto=p["puerto"], padre_dist=p["dist_acum_m"])
        await update.message.reply_text(
            f"Splitter {p['relacion']} de {cid}. Salidas libres: {', '.join(map(str, libres))}.\n"
            "¿A qué salida del splitter se conecta la nueva caja?")
        return SALIDA

    async def salida(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        a = context.user_data["alta"]
        try:
            n = int(update.message.text.strip())
        except ValueError:
            await update.message.reply_text("Escribe solo el número de la salida.")
            return SALIDA
        with self._db() as c:
            s = c.execute("SELECT num_salidas FROM splitters WHERE caja_id = ?", (a["padre"],)).fetchone()
            usada = c.execute("SELECT 1 FROM caja_red WHERE padre_caja_id = ? AND splitter_salida = ?", (a["padre"], n)).fetchone()
        if n < 2 or n > s["num_salidas"] or usada:
            await update.message.reply_text("Esa salida no existe, es la de la propia caja (1) o ya está usada. Elige otra.")
            return SALIDA
        a["salida"] = n
        await update.message.reply_text("Buffer (tubo) de la fibra que llega a la nueva caja:", reply_markup=_teclado(COLORES, 3, "tubo:"))
        return TUBO

    # ---- fibra, distancia y datos de la caja ----

    async def tubo(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        q = update.callback_query
        await q.answer()
        context.user_data["alta"]["tubo"] = q.data.split(":", 1)[1]
        await q.message.reply_text("Color del HILO dentro de ese tubo:", reply_markup=_teclado(COLORES, 3, "hilo:"))
        return HILO

    async def hilo(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        q = update.callback_query
        await q.answer()
        a = context.user_data["alta"]
        a["hilo"] = q.data.split(":", 1)[1]
        if a["rol"] == "secundaria":
            with self._db() as c:
                dup = c.execute("""SELECT caja_id FROM caja_red WHERE padre_caja_id = ? AND fibra_tubo = ? AND fibra_color = ?""",
                                (a["padre"], a["tubo"], a["hilo"])).fetchone()
            if dup:
                await q.message.reply_text(f"⚠️ Esa fibra ya la usa {dup['caja_id']}. Si es correcto, continúa; si no, /cancelar.")
        await q.message.reply_text("Distancia en METROS desde el nodo hasta esta caja, por el cable (obligatoria; "
                                   "si la mediste con OTDR, usa esa). Ej. 1850")
        return DIST

    async def dist(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        a = context.user_data["alta"]
        try:
            d = float(update.message.text.strip().replace(",", ".").lower().replace("m", ""))
        except ValueError:
            await update.message.reply_text("Escribe solo el número de metros, ej. 1850")
            return DIST
        if d <= 0 or d > 50000:
            await update.message.reply_text("Esa distancia no parece válida (entre 1 y 50000 m).")
            return DIST
        if a["rol"] == "secundaria" and d < a["padre_dist"]:
            await update.message.reply_text(
                f"⚠️ La caja padre está a {a['padre_dist']:.0f} m del nodo y esta caja a {d:.0f} m, "
                "es decir, más cerca que su padre. Si es correcto, continúa.")
        a["dist"] = d
        boton = KeyboardButton("📍 Enviar ubicación de la caja", request_location=True)
        await update.message.reply_text("Envía la ubicación GPS de la caja (botón de abajo o el clip 📎 → Ubicación).",
                                        reply_markup=ReplyKeyboardMarkup([[boton]], resize_keyboard=True, one_time_keyboard=True))
        return UBIC

    async def ubic(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        loc = update.message.location
        a = context.user_data["alta"]
        a["lat"], a["lon"] = loc.latitude, loc.longitude
        cerca = self.cajas_cercanas(loc.latitude, loc.longitude)
        if cerca:
            lineas = [f"• {f['id']} a {f['dist_m']:.0f} m ({f['direccion'] or 'sin dirección'})" for f in cerca[:4]]
            botones = [InlineKeyboardButton(f"♻️ Actualizar {f['id']}", callback_data=f"dup:upd:{f['id']}")
                       for f in cerca[:3] if f["pon_id"] == a["pon_id"]]
            botones += [InlineKeyboardButton("➕ Es otra caja, crear nueva", callback_data="dup:new"),
                        InlineKeyboardButton("✖️ Cancelar", callback_data="dup:no")]
            await update.message.reply_text(
                f"⚠️ Ya hay cajas a menos de {DIST_MIN_CAJAS_M:.0f} m de esa ubicación:\n" + "\n".join(lineas) +
                "\n\n¿Es la MISMA caja (actualizo sus datos) o es una caja distinta?"
                + ("" if botones[0].callback_data.startswith("dup:upd") else
                   "\n(Las que están en otro puerto PON no se pueden actualizar desde aquí.)"),
                reply_markup=InlineKeyboardMarkup([[b] for b in botones]))
            return DUPLICADA
        await update.message.reply_text("¿Cuántos puertos tiene la caja?", reply_markup=ReplyKeyboardRemove())
        await update.message.reply_text("Elige:", reply_markup=_teclado(["8", "16"], 2, "pt:"))
        return PUERTOS

    async def duplicada(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        q = update.callback_query
        await q.answer()
        a = context.user_data["alta"]
        if q.data == "dup:no":
            context.user_data.pop("alta", None)
            await q.message.reply_text("Alta cancelada. No se guardó nada.", reply_markup=ReplyKeyboardRemove())
            return ConversationHandler.END
        if q.data.startswith("dup:upd:"):
            a["actualizar"] = q.data.split(":", 2)[2]
            await q.message.reply_text(f"Se ACTUALIZARÁ la caja {a['actualizar']} con los datos que acabas de dar.",
                                       reply_markup=ReplyKeyboardRemove())
        await q.message.reply_text("¿Cuántos puertos tiene la caja?", reply_markup=_teclado(["8", "16"], 2, "pt:"))
        return PUERTOS

    async def puertos(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        q = update.callback_query
        await q.answer()
        context.user_data["alta"]["puertos"] = int(q.data.split(":", 1)[1])
        await q.message.reply_text("Dirección o referencia (calle y calle, poste, etc.):")
        return DIR

    async def direccion(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        context.user_data["alta"]["direccion"] = update.message.text.strip()[:200]
        await update.message.reply_text("Observaciones (reservas de cable, empalmes, etc.). Escribe - si no hay:")
        return OBS

    async def obs(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        t = update.message.text.strip()
        a = context.user_data["alta"]
        a["obs"] = None if t == "-" else t[:300]
        if a["rol"] == "principal":
            res = f"PRINCIPAL del PON {a['slot']}/{a['puerto']}, splitter {a['splitter']}"
        else:
            res = f"SECUNDARIA de {a['padre']} (salida {a['salida']} del splitter, PON {a['slot']}/{a['puerto']})"
        accion = f"ACTUALIZAR la caja {a['actualizar']}" if a.get("actualizar") else "CREAR una caja nueva"
        await update.message.reply_text(
            f"Revisa (se va a {accion}):\n"
            f"• {res}\n• Fibra que entra: tubo {a['tubo']} / hilo {a['hilo']}\n"
            f"• Distancia al nodo: {a['dist']:.0f} m\n• Ubicación: {a['lat']:.5f}, {a['lon']:.5f}\n"
            f"• Puertos: {a['puertos']}\n• Dirección: {a['direccion']}\n• Obs: {a['obs'] or '-'}",
            reply_markup=_teclado(["Guardar", "Cancelar"], 2, "ok:"))
        return CONFIRMAR

    async def confirmar(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        q = update.callback_query
        await q.answer()
        if q.data != "ok:Guardar":
            context.user_data.pop("alta", None)
            await q.message.reply_text("Alta cancelada. No se guardó nada.")
            return ConversationHandler.END
        a = context.user_data.pop("alta")
        try:
            caja_id = self._guardar(a, update.effective_user)
        except Exception as e:
            logger.exception("Error guardando la caja")
            await q.message.reply_text(f"❌ No se pudo guardar: {e}")
            return ConversationHandler.END
        verbo = "actualizada" if a.get("actualizar") else "registrada"
        await q.message.reply_text(f"✅ Caja {caja_id} {verbo} y documentada. Ya aparece en consultas, mapas y cortes.")
        return ConversationHandler.END

    def _guardar(self, a: dict, user) -> str:
        if a.get("actualizar"):
            return self._actualizar(a, user)
        with self._db() as c:
            n = c.execute("SELECT COALESCE(MAX(orden_ruta), 0) + 1 FROM caja_red WHERE pon_id = ?", (a["pon_id"],)).fetchone()[0]
            caja_id = f"MC-{a['slot']}{a['puerto']:02d}-{n:02d}"
            prev = c.execute("SELECT COALESCE(MAX(dist_acum_m), 0) FROM caja_red WHERE pon_id = ? AND dist_acum_m < ?",
                             (a["pon_id"], a["dist"])).fetchone()[0]
            c.execute("INSERT INTO cajas (id, nombre, tipo, lat, lon, direccion, estado, prioridad, capacidad) "
                      "VALUES (?, ?, ?, ?, ?, ?, 'operativa', 3, ?)",
                      (caja_id, f"NAP {a['direccion'][:40]}", f"NAP {a['puertos']}", a["lat"], a["lon"], a["direccion"], a["puertos"]))
            c.execute("INSERT INTO caja_red (caja_id, pon_id, num_puertos, orden_ruta, dist_tramo_m, dist_acum_m, obs, rol, "
                      "padre_caja_id, splitter_salida, fibra_tubo, fibra_color) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                      (caja_id, a["pon_id"], a["puertos"], n, round(max(a["dist"] - prev, 0), 1), round(a["dist"], 1), a["obs"],
                       a["rol"], a.get("padre"), a.get("salida"), a["tubo"], a["hilo"]))
            if a["rol"] == "principal":
                salidas = int(a["splitter"].split("x")[1])
                c.execute("INSERT INTO splitters (caja_id, relacion, num_salidas, obs) VALUES (?, ?, ?, ?)",
                          (caja_id, a["splitter"], salidas, "salida 1 = puertos de esta caja; salidas 2.. = cajas secundarias"))
            for p in range(1, a["puertos"] + 1):
                c.execute("INSERT INTO caja_puertos VALUES (?, ?, NULL, NULL, 'libre')", (caja_id, p))
            c.execute("INSERT INTO auditoria (ts, usuario, accion, detalle) VALUES (?, ?, 'alta_caja', ?)",
                      (datetime.now().isoformat(timespec="seconds"), str(user.id),
                       f"{caja_id} rol={a['rol']} fibra={a['tubo']}/{a['hilo']} dist={a['dist']:.0f}"))
        return caja_id

    def _actualizar(self, a: dict, user) -> str:
        """Actualiza una caja existente (misma caja detectada por cercanía) conservando sus clientes."""
        cid = a["actualizar"]
        with self._db() as c:
            ant = c.execute("SELECT * FROM caja_red WHERE caja_id = ?", (cid,)).fetchone()
            if not ant:
                raise ValueError(f"La caja {cid} ya no existe")
            if ant["pon_id"] != a["pon_id"]:
                raise ValueError(f"{cid} pertenece a otro puerto PON; no se puede mover desde el bot")
            if a["rol"] == "secundaria" and a.get("padre") == cid:
                raise ValueError("Una caja no puede colgar de sí misma")
            hijas = [r["caja_id"] for r in c.execute("SELECT caja_id FROM caja_red WHERE padre_caja_id = ?", (cid,))]
            if a["rol"] == "secundaria" and hijas:
                raise ValueError(f"{cid} tiene cajas secundarias ({', '.join(hijas)}); no puede pasar a secundaria")
            if a["rol"] == "secundaria":  # la salida y la fibra no pueden estar tomadas por otra caja
                choque = c.execute("SELECT caja_id FROM caja_red WHERE padre_caja_id = ? AND splitter_salida = ? AND caja_id <> ?",
                                   (a["padre"], a["salida"], cid)).fetchone()
                if choque:
                    raise ValueError(f"La salida {a['salida']} ya la usa {choque['caja_id']}")
            if a["rol"] == "principal":
                nuevas = int(a["splitter"].split("x")[1])
                mayor = c.execute("SELECT COALESCE(MAX(splitter_salida), 0) FROM caja_red WHERE padre_caja_id = ?", (cid,)).fetchone()[0]
                if mayor > nuevas:
                    raise ValueError(f"El splitter {a['splitter']} no tiene la salida {mayor}, que ya usa una caja secundaria")
            actuales = c.execute("SELECT puerto, estado FROM caja_puertos WHERE caja_id = ?", (cid,)).fetchall()
            n_act = len(actuales)
            if a["puertos"] < n_act:
                ocupados = [r["puerto"] for r in actuales if r["puerto"] > a["puertos"] and r["estado"] != "libre"]
                if ocupados:
                    raise ValueError(f"No se pueden quitar los puertos {ocupados}: tienen clientes o están dañados")
                c.execute("DELETE FROM caja_puertos WHERE caja_id = ? AND puerto > ?", (cid, a["puertos"]))
            for p in range(n_act + 1, a["puertos"] + 1):
                c.execute("INSERT INTO caja_puertos VALUES (?, ?, NULL, NULL, 'libre')", (cid, p))
            prev = c.execute("SELECT COALESCE(MAX(dist_acum_m), 0) FROM caja_red WHERE pon_id = ? AND dist_acum_m < ? AND caja_id <> ?",
                             (a["pon_id"], a["dist"], cid)).fetchone()[0]
            c.execute("UPDATE cajas SET lat=?, lon=?, direccion=?, tipo=?, capacidad=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                      (a["lat"], a["lon"], a["direccion"], f"NAP {a['puertos']}", a["puertos"], cid))
            c.execute("UPDATE caja_red SET num_puertos=?, dist_tramo_m=?, dist_acum_m=?, obs=?, rol=?, padre_caja_id=?, "
                      "splitter_salida=?, fibra_tubo=?, fibra_color=? WHERE caja_id=?",
                      (a["puertos"], round(max(a["dist"] - prev, 0), 1), round(a["dist"], 1), a["obs"], a["rol"],
                       a.get("padre"), a.get("salida"), a["tubo"], a["hilo"], cid))
            if a["rol"] == "principal":
                c.execute("INSERT OR REPLACE INTO splitters (caja_id, relacion, num_salidas, obs) VALUES (?, ?, ?, ?)",
                          (cid, a["splitter"], int(a["splitter"].split("x")[1]),
                           "salida 1 = puertos de esta caja; salidas 2.. = cajas secundarias"))
            else:
                c.execute("DELETE FROM splitters WHERE caja_id = ?", (cid,))
            c.execute("INSERT INTO auditoria (ts, usuario, accion, detalle) VALUES (?, ?, 'actualizar_caja', ?)",
                      (datetime.now().isoformat(timespec="seconds"), str(user.id),
                       f"{cid} antes: rol={ant['rol']} fibra={ant['fibra_tubo']}/{ant['fibra_color']} dist={ant['dist_acum_m']} | "
                       f"ahora: rol={a['rol']} fibra={a['tubo']}/{a['hilo']} dist={a['dist']:.0f}"))
        return cid

    async def cancelar(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        context.user_data.pop("alta", None)
        await update.message.reply_text("Alta cancelada. No se guardó nada.", reply_markup=ReplyKeyboardRemove())
        return ConversationHandler.END

    def handler(self) -> ConversationHandler:
        texto = filters.TEXT & ~filters.COMMAND
        return ConversationHandler(
            entry_points=[CommandHandler("nueva_caja", self.inicio)],
            states={
                ROL: [CallbackQueryHandler(self.rol, pattern=r"^rol:")],
                PON: [MessageHandler(texto, self.pon)],
                SPLITTER: [CallbackQueryHandler(self.splitter, pattern=r"^spl:")],
                PADRE: [MessageHandler(texto, self.padre)],
                SALIDA: [MessageHandler(texto, self.salida)],
                TUBO: [CallbackQueryHandler(self.tubo, pattern=r"^tubo:")],
                HILO: [CallbackQueryHandler(self.hilo, pattern=r"^hilo:")],
                DIST: [MessageHandler(texto, self.dist)],
                UBIC: [MessageHandler(filters.LOCATION, self.ubic)],
                DUPLICADA: [CallbackQueryHandler(self.duplicada, pattern=r"^dup:")],
                PUERTOS: [CallbackQueryHandler(self.puertos, pattern=r"^pt:")],
                DIR: [MessageHandler(texto, self.direccion)],
                OBS: [MessageHandler(texto, self.obs)],
                CONFIRMAR: [CallbackQueryHandler(self.confirmar, pattern=r"^ok:")],
            },
            fallbacks=[CommandHandler("cancelar", self.cancelar)],
            conversation_timeout=900,
        )
