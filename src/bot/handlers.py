"""Handlers del bot Caja Cercana ISP."""

import json
import logging
import re
import time
from typing import Dict, Optional
from datetime import datetime

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup
from telegram.ext import ContextTypes
from telegram.error import TelegramError

from ..db.models import DatabaseManager, Consulta
from ..services.geo import CajaFinder, format_distance
from ..services.maps import MapsService
from ..services.agent import NetworkAgent
from ..db.red import RedRepository
from ..bot.validators import InputValidator, LocationValidator, UserValidator, MessageValidator
from ..bot.settings import get_settings

logger = logging.getLogger(__name__)

# Cache para throttling por usuario
user_cooldowns: Dict[int, float] = {}

OTDR_MEMORIA_S = 30 * 60   # cuánto tiempo recuerda el bot la última traza de un técnico

CODIGO_CLIENTE_RE =re.compile(r"\bCLI-\d{5}\b", re.IGNORECASE)
TELEGRAM_MAX_CHARS = 4000


class BotHandlers:
    """Manejadores de comandos y mensajes del bot."""

    def __init__(self, db_manager: DatabaseManager):
        """Inicializa los handlers con el gestor de base de datos."""
        self.db_manager = db_manager
        self.settings = get_settings()

        self.red = RedRepository(self.settings.db_path)

        # IA opcional: si no hay API key, el bot funciona con la lógica clásica
        self.agent: Optional[NetworkAgent] = None
        if self.settings.gemini_api_key:
            self.agent = NetworkAgent(
                api_key=self.settings.gemini_api_key,
                models=[self.settings.gemini_model] + self.settings.gemini_fallback_models,
                red=self.red,
                city=self.settings.city_default,
            )
            logger.info(f"Agente IA activado con modelos {self.agent.models}")
        else:
            logger.warning("GEMINI_API_KEY no configurada: IA desactivada")

    def _check_user_cooldown(self, user_id: int) -> bool:
        """Verifica si el usuario está en cooldown."""
        current_time = time.time()
        last_request = user_cooldowns.get(user_id, 0)
        
        if current_time - last_request < self.settings.cooldown_seconds:
            return False
        
        user_cooldowns[user_id] = current_time
        return True

    def _is_user_allowed(self, user_id: int) -> bool:
        """Verifica si el usuario está permitido."""
        return self.settings.is_user_allowed(str(user_id))

    def _agregar_nombres(self, texto: str) -> str:
        """Solo admins: añade el nombre del cliente junto a cada código. Se hace localmente, después de la IA."""
        codigos = sorted({c.upper() for c in CODIGO_CLIENTE_RE.findall(texto)})
        clientes = self.red.get_clientes_privados(codigos)
        if not clientes:
            return texto
        ya = set()

        def reemplazar(m: re.Match) -> str:
            cod = m.group(0).upper()
            if cod in clientes and cod not in ya:
                ya.add(cod)
                return f"{cod} ({clientes[cod]['nombre']})"
            return m.group(0)

        return CODIGO_CLIENTE_RE.sub(reemplazar, texto)

    @staticmethod
    async def _enviar_texto_largo(update: Update, texto: str) -> None:
        """Telegram limita a 4096 caracteres por mensaje: se parte por líneas."""
        bloque = ""
        for linea in texto.splitlines(keepends=True):
            if len(bloque) + len(linea) > TELEGRAM_MAX_CHARS:
                await update.message.reply_text(bloque)
                bloque = ""
            bloque += linea
        if bloque.strip():
            await update.message.reply_text(bloque)

    async def cliente_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """/cliente CLI-00123 — solo admins. Datos personales leídos localmente, sin pasar por la IA."""
        try:
            user_id, _ = UserValidator.get_user_info(update)
            if self.settings.get_rol(str(user_id)) != "admin":
                await update.message.reply_text("❌ Solo los administradores pueden ver datos de clientes.")
                return
            if not context.args:
                await update.message.reply_text("Uso: /cliente CLI-00123")
                return
            codigo = context.args[0].strip().upper()
            datos = self.red.get_clientes_privados([codigo]).get(codigo)
            conexion = self.red.buscar_cliente(codigo)
            if not datos:
                await update.message.reply_text(f"❌ No existe el cliente {codigo}")
                return
            msg = (f"👤 {codigo}\n"
                   f"Nombre: {datos['nombre']}\n"
                   f"Cédula: {datos['cedula']}\n"
                   f"Teléfono: {datos['telefono']}\n"
                   f"Dirección: {datos['direccion']}\n"
                   f"Plan: {datos['plan']}\n")
            if conexion:
                msg += (f"\n🔌 {conexion['olt']} · slot {conexion['slot']} · PON {conexion['puerto_pon']}\n"
                        f"Caja {conexion['caja']} · puerto {conexion['puerto_caja']}\n"
                        f"ONU {conexion['onu_serial']} · {conexion['estado']}")
            logger.info(f"/cliente {codigo} consultado por admin {user_id}")
            await update.message.reply_text(msg)
        except Exception as e:
            logger.error(f"Error en /cliente: {e}")
            await update.message.reply_text("❌ Error al consultar el cliente.")

    async def start_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Manejador del comando /start."""
        try:
            user_id, username = UserValidator.get_user_info(update)
            
            if not self._is_user_allowed(user_id):
                await update.message.reply_text(
                    "❌ No tienes permisos para usar este bot."
                )
                return

            welcome_message = (
                f"¡Hola {username}! 👋\n\n"
                "🤖 **Caja Cercana ISP** - Encuentra la caja más cercana\n\n"
                "**¿Cómo usar el bot?**\n"
                "• Escribe 'caja más cercana' y comparte tu ubicación\n"
                "• Usa /buscar <nombre> para buscar una caja específica\n"
                "• Usa /ayuda para más información\n\n"
                "¡Comienza enviando tu ubicación! 📍"
            )

            # Crear teclado con botón de ubicación
            keyboard = [
                [KeyboardButton("📍 Enviar mi ubicación", request_location=True)],
                [KeyboardButton("🔍 Buscar caja")]
            ]
            reply_markup = ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

            await update.message.reply_text(
                welcome_message,
                parse_mode='Markdown',
                reply_markup=reply_markup
            )

        except Exception as e:
            logger.error(f"Error en comando start: {e}")
            await update.message.reply_text("❌ Error al procesar el comando.")

    async def ayuda_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Manejador del comando /ayuda."""
        try:
            help_message = (
                "🤖 **Caja Cercana ISP - Ayuda**\n\n"
                "**Comandos disponibles:**\n"
                "• /start - Mensaje de bienvenida\n"
                "• /ayuda - Esta ayuda\n"
                "• /buscar <nombre> - Buscar caja específica\n"
                "• /cliente <código> - Datos del cliente (solo admin)\n\n"
                "**Pregúntame en lenguaje natural:**\n"
                "• hoja de ruta del slot 1 puerto 3\n"
                "• mapa de las rutas del slot 2\n"
                "• dónde está conectado el CLI-00050\n"
                "• qué cajas tienen 10 puertos libres\n"
                "• qué hilo alimenta el PON 1/3\n"
                "• hilos libres de la troncal TR-02\n"
                "• qué se deriva en la manga MG-T2-03\n"
                "• cómo está la red\n"
                "• tengo roto el troncal 1 a 4 km, ¿qué PON se afectan?\n"
                "• corte a 1850 m en el PON 1/3 (o envía la foto de la traza OTDR)\n"
                "• de qué hilo y splitter cuelga la caja MC-103-03\n\n"
                "**Registrar una caja nueva:** /nueva_caja (principal o secundaria, con su hilo y distancia)\n\n"
                "**Cómo encontrar la caja más cercana:**\n"
                "1. Escribe 'caja más cercana'\n"
                "2. Toca 'Enviar mi ubicación' 📍\n"
                "3. Recibe la caja más cercana con:\n"
                "   - Nombre y distancia\n"
                "   - Dirección\n"
                "   - Enlaces a mapas\n"
                "   - Ubicación en el chat\n\n"
                "**Ejemplo de búsqueda:**\n"
                "`/buscar Soasti`\n"
                "`/buscar MC-103`\n\n"
                "¡Prueba enviando tu ubicación! 🚀"
            )

            await update.message.reply_text(help_message, parse_mode='Markdown')

        except Exception as e:
            logger.error(f"Error en comando ayuda: {e}")
            await update.message.reply_text("❌ Error al mostrar la ayuda.")

    async def buscar_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Manejador del comando /buscar."""
        try:
            user_id, username = UserValidator.get_user_info(update)
            
            if not self._is_user_allowed(user_id):
                await update.message.reply_text("❌ No tienes permisos para usar este bot.")
                return

            if not self._check_user_cooldown(user_id):
                await update.message.reply_text(
                    f"⏳ Espera {self.settings.cooldown_seconds} segundos entre consultas."
                )
                return

            # Extraer término de búsqueda
            search_term = InputValidator.extract_search_term(update.message.text)

            if not search_term:
                await update.message.reply_text(
                    "❌ Debes especificar un término de búsqueda.\n"
                    "Ejemplo: `/buscar central` o `/buscar Q001`",
                    parse_mode='Markdown'
                )
                return

            await self._send_search_results(update, search_term)

        except Exception as e:
            logger.error(f"Error en comando buscar: {e}")
            await update.message.reply_text("❌ Error al buscar cajas.")

    async def _send_search_results(self, update: Update, search_term: str) -> None:
        """Busca cajas por nombre/ID y envía los resultados (usado por /buscar y por la IA)."""
        try:
            cajas = self.db_manager.search_cajas_by_name(search_term)
            
            if not cajas:
                await update.message.reply_text(
                    f"❌ No se encontraron cajas con el término '{search_term}'.\n"
                    "Intenta con otro nombre o ID."
                )
                return

            # Mostrar resultados
            if len(cajas) == 1:
                caja = cajas[0]
                message = f"📍 **{caja.nombre}**\n"
                message += f"🆔 ID: {caja.id}\n"
                message += f"🏢 Tipo: {caja.tipo}\n"
                if caja.direccion:
                    message += f"🏠 Dirección: {caja.direccion}\n"
                message += f"⚡ Prioridad: {caja.prioridad}\n"
                message += f"👥 Capacidad: {caja.capacidad}\n"
                
                # Enlaces de mapas
                gmaps_link = MapsService.build_gmaps_link(caja.lat, caja.lon, caja.nombre)
                osm_link = MapsService.build_osm_link(caja.lat, caja.lon)
                
                keyboard = [
                    [InlineKeyboardButton("🗺️ Google Maps", url=gmaps_link)],
                    [InlineKeyboardButton("🌍 OpenStreetMap", url=osm_link)]
                ]
                reply_markup = InlineKeyboardMarkup(keyboard)
                
                await update.message.reply_text(
                    message,
                    parse_mode='Markdown',
                    reply_markup=reply_markup
                )
                
                # Enviar ubicación
                await update.message.reply_location(
                    latitude=caja.lat,
                    longitude=caja.lon
                )
            else:
                message = f"🔍 **Encontradas {len(cajas)} cajas:**\n\n"
                for i, caja in enumerate(cajas[:5], 1):  # Máximo 5 resultados
                    message += f"{i}. **{caja.nombre}** (ID: {caja.id})\n"
                    if caja.direccion:
                        message += f"   🏠 {caja.direccion}\n"
                    message += "\n"
                
                await update.message.reply_text(message, parse_mode='Markdown')

        except Exception as e:
            logger.error(f"Error en comando buscar: {e}")
            await update.message.reply_text("❌ Error al buscar cajas.")

    async def handle_text_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Manejador de mensajes de texto."""
        try:
            user_id, username = UserValidator.get_user_info(update)
            
            if not self._is_user_allowed(user_id):
                await update.message.reply_text("❌ No tienes permisos para usar este bot.")
                return

            if not MessageValidator.is_valid_message(update):
                return

            text = MessageValidator.clean_message_text(update.message.text)

            # Atajo sin IA: frases conocidas de "caja más cercana"
            if InputValidator.is_location_message(text):
                await self._handle_location_request(update, context)
                return

            if not self.agent:
                await update.message.reply_text(
                    "🤔 No entiendo ese mensaje.\n"
                    "Usa /ayuda para ver los comandos disponibles."
                )
                return

            # Limitar llamadas a la IA por usuario
            if not self._check_user_cooldown(user_id):
                await update.message.reply_text(
                    f"⏳ Espera {self.settings.cooldown_seconds} segundos entre consultas."
                )
                return

            # Si el técnico mandó hace poco una traza OTDR, la IA la recuerda (p. ej. al responder "PON 1/3")
            otdr = context.user_data.get("otdr")
            if otdr and time.time() - otdr["ts"] < OTDR_MEMORIA_S:
                text = f"[Contexto: última traza OTDR de este técnico: {self._otdr_texto(otdr)}] {text}"

            await self._responder_con_agente(update, context, text, user_id)

        except Exception as e:
            logger.error(f"Error manejando mensaje de texto: {e}")
            await update.message.reply_text("❌ Error al procesar el mensaje.")

    @staticmethod
    def _otdr_texto(otdr: Dict) -> str:
        campos = {k: otdr.get(k) for k in ("distancia_evento_m", "tipo_evento", "perdida_db", "longitud_total_m",
                                          "longitud_onda_nm", "notas") if otdr.get(k) is not None}
        return json.dumps(campos, ensure_ascii=False)

    async def _responder_con_agente(self, update: Update, context: ContextTypes.DEFAULT_TYPE,
                                    text: str, user_id: int) -> None:
        """Envía el texto al agente y entrega su respuesta, archivos y botones."""
        await update.message.chat.send_action("typing")
        rol = self.settings.get_rol(str(user_id))
        reply = await self.agent.responder(text, es_admin=(rol == "admin"))

        if reply is None:
            await update.message.reply_text(
                "🤔 El asistente no está disponible ahora mismo, intenta en un momento.\n"
                "Usa /ayuda para ver los comandos disponibles."
            )
            return

        logger.info(f"IA: usuario={user_id} rol={rol} herramientas={reply.herramientas_usadas}")

        texto = self._agregar_nombres(reply.texto) if rol == "admin" else reply.texto
        await self._enviar_texto_largo(update, texto)

        for archivo in reply.archivos:
            try:
                with open(archivo, "rb") as f:
                    if archivo.suffix.lower() == ".png":
                        # Como foto: se ve directo en el chat del teléfono
                        await update.message.reply_photo(photo=f, caption="🗺️ Mapa de rutas (toca para ampliar)")
                    elif archivo.suffix.lower() == ".html":
                        await update.message.reply_document(
                            document=f, filename=archivo.name,
                            caption="🛠️ Lista de reparación: ábrela en el navegador y marca los clientes que ya subieron.")
                    else:
                        await update.message.reply_document(document=f, filename=archivo.name)
            finally:
                archivo.unlink(missing_ok=True)

        if reply.enlaces:
            botones = InlineKeyboardMarkup([[InlineKeyboardButton(t, url=u)] for t, u in reply.enlaces])
            await update.message.reply_text("Abrir en el teléfono:", reply_markup=botones)

        if reply.pedir_ubicacion:
            await self._handle_location_request(update, context)

    async def handle_photo(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Foto (o imagen enviada como archivo) de una traza OTDR: se lee con visión y se ubica el corte."""
        try:
            user_id, _ = UserValidator.get_user_info(update)
            if not self._is_user_allowed(user_id):
                await update.message.reply_text("❌ No tienes permisos para usar este bot.")
                return
            if not self.agent:
                await update.message.reply_text("🤔 La lectura de trazas necesita la IA activada (GEMINI_API_KEY).")
                return
            if not self._check_user_cooldown(user_id):
                await update.message.reply_text(f"⏳ Espera {self.settings.cooldown_seconds} segundos entre consultas.")
                return

            msg = update.message
            if msg.photo:
                archivo, mime = await msg.photo[-1].get_file(), "image/jpeg"
            else:
                archivo, mime = await msg.document.get_file(), msg.document.mime_type or "image/jpeg"
            imagen = bytes(await archivo.download_as_bytearray())

            await msg.chat.send_action("typing")
            datos = await self.agent.leer_traza(imagen, mime)
            if not datos or not datos.get("legible") or datos.get("distancia_evento_m") is None:
                await msg.reply_text(
                    "📷 No pude leer la distancia del evento en esa imagen.\n"
                    "Escríbela tú, por ejemplo: «corte a 1850 m en el PON 1/3».")
                return

            datos["ts"] = time.time()
            context.user_data["otdr"] = datos
            pie = (msg.caption or "").strip()
            texto = (f"El técnico envió la foto de una traza OTDR. Datos leídos de la imagen (pueden tener errores, "
                     f"confírmalos brevemente): {self._otdr_texto(datos)}. "
                     + (f"Texto del técnico: {pie}. " if pie else "")
                     + "Ubica el corte con localizar_corte; si no sabes el puerto PON medido, pregúntalo.")
            await self._responder_con_agente(update, context, texto, user_id)

        except Exception as e:
            logger.error(f"Error manejando foto: {e}")
            await update.message.reply_text("❌ Error al procesar la imagen.")

    async def _handle_location_request(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Maneja solicitudes de caja más cercana."""
        try:
            # Crear teclado para solicitar ubicación
            keyboard = [
                [KeyboardButton("📍 Enviar mi ubicación", request_location=True)]
            ]
            reply_markup = ReplyKeyboardMarkup(keyboard, resize_keyboard=True, one_time_keyboard=True)
            
            await update.message.reply_text(
                "📍 Para encontrar la caja más cercana, necesito tu ubicación.\n\n"
                "Toca el botón 'Enviar mi ubicación' para continuar.",
                reply_markup=reply_markup
            )

        except Exception as e:
            logger.error(f"Error manejando solicitud de ubicación: {e}")
            await update.message.reply_text("❌ Error al procesar la solicitud.")

    async def handle_location(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Manejador de ubicaciones enviadas por el usuario."""
        try:
            user_id, username = UserValidator.get_user_info(update)
            
            if not self._is_user_allowed(user_id):
                await update.message.reply_text("❌ No tienes permisos para usar este bot.")
                return

            if not self._check_user_cooldown(user_id):
                await update.message.reply_text(
                    f"⏳ Espera {self.settings.cooldown_seconds} segundos entre consultas."
                )
                return

            location = update.message.location
            
            # Validar ubicación
            is_valid, error_msg = LocationValidator.validate_telegram_location(location)
            if not is_valid:
                await update.message.reply_text(f"❌ {error_msg}")
                return

            user_lat = location.latitude
            user_lon = location.longitude

            # Obtener cajas operativas
            cajas = self.db_manager.get_cajas_operativas()
            if not cajas:
                await update.message.reply_text("❌ No hay cajas operativas disponibles.")
                return

            # Buscar caja más cercana
            finder = CajaFinder(cajas, self.settings.radius_m)
            closest_caja, distance = finder.find_closest_caja(user_lat, user_lon)
            
            if not closest_caja:
                await update.message.reply_text("❌ No se pudo encontrar una caja cercana.")
                return

            # Verificar si está dentro del radio
            cajas_within_radius = finder.find_cajas_within_radius(user_lat, user_lon)
            
            if not cajas_within_radius:
                # Mostrar las 3 más cercanas fuera del radio
                top_cajas = finder.find_top_cajas(user_lat, user_lon, 3)
                
                message = f"❌ No hay cajas dentro de {self.settings.radius_m/1000:.1f}km.\n\n"
                message += "📍 **Cajas más cercanas:**\n"
                
                for caja, dist in top_cajas:
                    message += f"• {caja.nombre} - {format_distance(dist)}\n"
                
                await update.message.reply_text(message, parse_mode='Markdown')
                return

            # Registrar consulta
            consulta = Consulta(
                telegram_user_id=str(user_id),
                user_lat=user_lat,
                user_lon=user_lon,
                caja_id=closest_caja.id,
                distancia_m=distance,
                ts=datetime.now().isoformat()
            )
            self.db_manager.insert_consulta(consulta)

            # Formatear respuesta
            message = MapsService.format_location_message(
                caja_name=closest_caja.nombre,
                distance_m=distance,
                address=closest_caja.direccion,
                caja_lat=closest_caja.lat,
                caja_lon=closest_caja.lon,
                user_lat=user_lat,
                user_lon=user_lon
            )

            # Crear botones de mapas
            gmaps_link = MapsService.build_gmaps_link(closest_caja.lat, closest_caja.lon, closest_caja.nombre)
            directions_link = MapsService.build_gmaps_directions_link(
                user_lat, user_lon, closest_caja.lat, closest_caja.lon
            )
            
            keyboard = [
                [InlineKeyboardButton("🗺️ Abrir en Google Maps", url=gmaps_link)],
                [InlineKeyboardButton("🚗 Cómo llegar", url=directions_link)]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)

            await update.message.reply_text(
                message,
                parse_mode='Markdown',
                reply_markup=reply_markup
            )

            # Enviar ubicación de la caja
            await update.message.reply_location(
                latitude=closest_caja.lat,
                longitude=closest_caja.lon
            )

        except Exception as e:
            logger.error(f"Error manejando ubicación: {e}")
            await update.message.reply_text("❌ Error al procesar la ubicación.")

    async def error_handler(self, update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Manejador global de errores."""
        logger.error(f"Error no manejado: {context.error}")
        
        if isinstance(update, Update) and update.effective_message:
            try:
                await update.effective_message.reply_text(
                    "❌ Ocurrió un error inesperado. Por favor, intenta de nuevo más tarde."
                )
            except TelegramError:
                logger.error("No se pudo enviar mensaje de error al usuario")
