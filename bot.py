#!/usr/bin/env python3
"""
Bot de Telegram simple creado con python-telegram-bot
"""

import logging
import os
from dotenv import load_dotenv
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

# Configuración del logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Token del bot desde el archivo .env
load_dotenv()
BOT_TOKEN = os.getenv("TELEGRAM_TOKEN", "")

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Manejador para el comando /start"""
    user = update.effective_user
    welcome_message = (
        f"¡Hola {user.first_name}! 👋\n\n"
        "¡Bienvenido a mi bot de Telegram!\n"
        "Soy un bot simple creado con python-telegram-bot.\n\n"
        "Usa /ayuda para ver los comandos disponibles."
    )
    await update.message.reply_text(welcome_message)

async def ayuda(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Manejador para el comando /ayuda"""
    help_message = (
        "🤖 **Comandos disponibles:**\n\n"
        "/start - Muestra el mensaje de bienvenida\n"
        "/ayuda - Muestra esta ayuda\n\n"
        "¡Simplemente escribe uno de estos comandos para interactuar conmigo!"
    )
    await update.message.reply_text(help_message, parse_mode='Markdown')

async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Manejador de errores global"""
    logger.error(f"Error al procesar la actualización: {update}")
    if isinstance(update, Update) and update.effective_message:
        await update.effective_message.reply_text(
            "❌ Ocurrió un error inesperado. Por favor, intenta de nuevo más tarde."
        )

def main() -> None:
    """Función principal para iniciar el bot"""
    # Crear la aplicación
    application = Application.builder().token(BOT_TOKEN).build()

    # Agregar manejadores de comandos
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("ayuda", ayuda))

    # Agregar manejador de errores
    application.add_error_handler(error_handler)

    # Iniciar el bot
    logger.info("Iniciando el bot...")
    print("🤖 Bot iniciado! Presiona Ctrl+C para detener.")
    
    try:
        # Ejecutar el bot hasta que se presione Ctrl+C
        application.run_polling(allowed_updates=Update.ALL_TYPES)
    except KeyboardInterrupt:
        logger.info("Bot detenido por el usuario")
        print("\n👋 Bot detenido. ¡Hasta luego!")
    except Exception as e:
        logger.error(f"Error fatal: {e}")
        print(f"❌ Error fatal: {e}")

if __name__ == '__main__':
    main()
