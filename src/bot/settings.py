"""Configuración del bot Caja Cercana ISP."""

import os
import logging
from typing import List, Optional

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)


def _parse_ids(value: str) -> set:
    """'123, 456' -> {'123', '456'}"""
    return {v.strip() for v in value.split(",") if v.strip()}


class BotSettings:
    """Configuración del bot (leída desde variables de entorno / archivo .env)."""

    def __init__(self):
        """Inicializa la configuración desde el entorno."""
        # Token de Telegram (NUNCA escribirlo en el código)
        self.telegram_token = os.getenv("TELEGRAM_TOKEN", "")

        # Base de datos
        self.db_path = os.getenv("DB_PATH", "./data/cajas.db")

        # Configuración geográfica
        self.radius_m = int(os.getenv("RADIUS_M", "5000"))

        # Roles (IDs de Telegram separados por coma). Quien no esté en ninguna lista NO puede usar el bot.
        #  - admin: todo, incluidos datos personales de clientes (/cliente)
        #  - tecnico: red, cajas, puertos y códigos de cliente (sin datos personales)
        self.admin_users = _parse_ids(os.getenv("ADMIN_USERS", ""))
        # ALLOWED_USERS se mantiene por compatibilidad: cuenta como técnico
        self.tecnico_users = _parse_ids(os.getenv("TECNICO_USERS", "")) | _parse_ids(os.getenv("ALLOWED_USERS", ""))

        # Ciudad por defecto
        self.city_default = os.getenv("CITY_DEFAULT", "Quito")

        # Configuración de throttling
        self.cooldown_seconds = int(os.getenv("COOLDOWN_SECONDS", "3"))

        # Configuración de logging
        self.log_level = os.getenv("LOG_LEVEL", "INFO")

        # IA (Gemini). Sin API key el bot funciona igual, sin lenguaje natural.
        self.gemini_api_key = os.getenv("GEMINI_API_KEY", "")
        self.gemini_model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
        # Modelos de respaldo separados por coma, se usan si el principal está saturado
        self.gemini_fallback_models = [
            m.strip()
            for m in os.getenv("GEMINI_FALLBACK_MODELS", "gemini-3.1-flash-lite").split(",")
            if m.strip()
        ]

    def get_rol(self, user_id: str) -> Optional[str]:
        """Devuelve 'admin', 'tecnico' o None (sin acceso)."""
        user_id = str(user_id)
        if user_id in self.admin_users:
            return "admin"
        if user_id in self.tecnico_users:
            return "tecnico"
        return None

    def is_user_allowed(self, user_id: str) -> bool:
        """Verifica si un usuario tiene algún rol."""
        return self.get_rol(user_id) is not None

    def validate_settings(self) -> bool:
        """Valida que la configuración sea correcta."""
        errors = []
        
        if not self.telegram_token:
            errors.append("TELEGRAM_TOKEN es requerido")
        
        if self.radius_m <= 0:
            errors.append("RADIUS_M debe ser mayor a 0")
        
        if self.cooldown_seconds < 0:
            errors.append("COOLDOWN_SECONDS debe ser mayor o igual a 0")

        if not self.admin_users and not self.tecnico_users:
            logger.warning("ADMIN_USERS y TECNICO_USERS vacíos: nadie podrá usar el bot")
        
        if errors:
            for error in errors:
                logger.error(f"Error de configuración: {error}")
            return False
        
        return True


# Instancia global de configuración
settings = BotSettings()

# Validar configuración al importar
if not settings.validate_settings():
    raise ValueError("Configuración inválida. Revisa las variables de entorno.")


def get_settings() -> BotSettings:
    """Obtiene la configuración del bot."""
    return settings
