"""Handlers del bot Caja Cercana ISP."""

import logging
import time
from typing import Dict, Optional
from datetime import datetime

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup
from telegram.ext import ContextTypes
from telegram.error import TelegramError

from ..db.models import DatabaseManager, Consulta
from ..services.geo import CajaFinder, format_distance
from ..services.maps import MapsService
from ..bot.validators import InputValidator, LocationValidator, UserValidator, MessageValidator
from ..bot.settings import get_settings

logger = logging.getLogger(__name__)

# Cache para throttling por usuario
user_cooldowns: Dict[int, float] = {}


class BotHandlers:
    """Manejadores de comandos y mensajes del bot."""

    def __init__(self, db_manager: DatabaseManager):
        """Inicializa los handlers con el gestor de base de datos."""
        self.db_manager = db_manager
        self.settings = get_settings()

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
                "• /buscar <nombre> - Buscar caja específica\n\n"
                "**Cómo encontrar la caja más cercana:**\n"
                "1. Escribe 'caja más cercana'\n"
                "2. Toca 'Enviar mi ubicación' 📍\n"
                "3. Recibe la caja más cercana con:\n"
                "   - Nombre y distancia\n"
                "   - Dirección\n"
                "   - Enlaces a mapas\n"
                "   - Ubicación en el chat\n\n"
                "**Ejemplo de búsqueda:**\n"
                "`/buscar central`\n"
                "`/buscar Q001`\n\n"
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

            # Buscar cajas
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
            
            # Verificar si es solicitud de caja más cercana
            if InputValidator.is_location_message(text):
                await self._handle_location_request(update, context)
            else:
                await update.message.reply_text(
                    "🤔 No entiendo ese mensaje.\n"
                    "Usa /ayuda para ver los comandos disponibles."
                )

        except Exception as e:
            logger.error(f"Error manejando mensaje de texto: {e}")
            await update.message.reply_text("❌ Error al procesar el mensaje.")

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
