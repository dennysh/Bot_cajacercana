"""Bot principal de Caja Cercana ISP."""

import logging
import os
import sys
from pathlib import Path

from telegram.ext import Application, CommandHandler, MessageHandler, filters
from telegram.error import TelegramError

# Agregar el directorio raíz al path para imports
sys.path.append(str(Path(__file__).parent.parent.parent))

from src.db.models import DatabaseManager
from src.bot.handlers import BotHandlers
from src.bot.alta_caja import AltaCaja
from src.bot.settings import get_settings

# Configurar logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# httpx registra cada URL de la API de Telegram, y esa URL lleva el TOKEN del bot: nunca debe llegar a los logs
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


class CajaCercanaBot:
    """Bot principal de Caja Cercana ISP."""

    def __init__(self):
        """Inicializa el bot."""
        self.settings = get_settings()
        self.db_manager = DatabaseManager(self.settings.db_path)
        self.handlers = BotHandlers(self.db_manager)
        self.application = None

    def setup_handlers(self) -> None:
        """Configura los manejadores del bot."""
        try:
            # Comandos
            self.application.add_handler(CommandHandler("start", self.handlers.start_command))
            self.application.add_handler(CommandHandler("ayuda", self.handlers.ayuda_command))
            self.application.add_handler(CommandHandler("buscar", self.handlers.buscar_command))
            self.application.add_handler(CommandHandler("cliente", self.handlers.cliente_command))
            
            # Alta de cajas documentadas (formulario guiado; va antes que los mensajes de texto)
            self.application.add_handler(AltaCaja().handler())

            # Mensajes de texto
            self.application.add_handler(MessageHandler(
                filters.TEXT & ~filters.COMMAND, 
                self.handlers.handle_text_message
            ))
            
            # Ubicaciones
            self.application.add_handler(MessageHandler(
                filters.LOCATION, 
                self.handlers.handle_location
            ))
            
            # Fotos (trazas OTDR), también si se envían como archivo de imagen
            self.application.add_handler(MessageHandler(
                filters.PHOTO | filters.Document.IMAGE,
                self.handlers.handle_photo
            ))

            # Manejador de errores
            self.application.add_error_handler(self.handlers.error_handler)
            
            logger.info("Handlers configurados correctamente")
            
        except Exception as e:
            logger.error(f"Error configurando handlers: {e}")
            raise

    def health_check(self) -> dict:
        """Verifica el estado del bot y la base de datos."""
        try:
            db_health = self.db_manager.health_check()
            
            return {
                'bot_status': 'healthy',
                'database': db_health,
                'settings': {
                    'radius_m': self.settings.radius_m,
                    'cooldown_seconds': self.settings.cooldown_seconds,
                    'city_default': self.settings.city_default
                }
            }
        except Exception as e:
            logger.error(f"Error en health check: {e}")
            return {
                'bot_status': 'error',
                'error': str(e)
            }

    def start_bot(self) -> None:
        """Inicia el bot."""
        try:
            # Crear aplicación
            self.application = Application.builder().token(self.settings.telegram_token).build()
            
            # Configurar handlers
            self.setup_handlers()
            
            # Health check
            health = self.health_check()
            logger.info(f"Health check: {health}")
            
            # Iniciar bot
            logger.info("🤖 Iniciando Caja Cercana ISP Bot...")
            print("🤖 Bot Caja Cercana ISP iniciado!")
            print(f"📊 Cajas operativas: {health['database'].get('cajas_operativas', 0)}")
            print(f"📏 Radio de búsqueda: {self.settings.radius_m}m")
            print("Presiona Ctrl+C para detener el bot")
            
            # Iniciar polling
            self.application.run_polling(
                allowed_updates=['message', 'callback_query'],
                drop_pending_updates=True
            )
            
        except TelegramError as e:
            logger.error(f"Error de Telegram: {e}")
            raise
        except Exception as e:
            logger.error(f"Error iniciando bot: {e}")
            raise

    async def stop_bot(self) -> None:
        """Detiene el bot."""
        try:
            if self.application:
                await self.application.stop()
            logger.info("Bot detenido correctamente")
        except Exception as e:
            logger.error(f"Error deteniendo bot: {e}")


def main():
    """Función principal."""
    try:
        # Verificar que existe el archivo de base de datos
        settings = get_settings()
        if not os.path.exists(settings.db_path):
            logger.error(f"Base de datos no encontrada en {settings.db_path}")
            logger.error("Ejecuta primero: python -m src.db.seed")
            sys.exit(1)
        
        # Crear e iniciar bot
        bot = CajaCercanaBot()
        bot.start_bot()
        
    except KeyboardInterrupt:
        logger.info("Bot detenido por el usuario")
        print("\n👋 Bot detenido. ¡Hasta luego!")
    except Exception as e:
        logger.error(f"Error fatal: {e}")
        print(f"❌ Error fatal: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
