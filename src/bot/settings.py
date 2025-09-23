"""Configuración del bot Caja Cercana ISP."""

import os
import logging
from typing import List, Optional

logger = logging.getLogger(__name__)


class BotSettings:
    """Configuración del bot."""
    
    def __init__(self):
        """Inicializa la configuración con valores por defecto."""
        # Token de Telegram
        self.telegram_token = "REDACTED_TOKEN"
        
        # Base de datos
        self.db_path = "./data/cajas.db"
        
        # Configuración geográfica
        self.radius_m = 5000
        
        # Usuarios permitidos (vacío = todos)
        self.allowed_users = ""
        
        # Ciudad por defecto
        self.city_default = "Quito"
        
        # Configuración de throttling
        self.cooldown_seconds = 3
        
        # Configuración de logging
        self.log_level = "INFO"

    def get_allowed_users_list(self) -> List[str]:
        """Obtiene la lista de usuarios permitidos."""
        if not self.allowed_users:
            return []
        return [user.strip() for user in self.allowed_users.split(",") if user.strip()]

    def is_user_allowed(self, user_id: str) -> bool:
        """Verifica si un usuario está permitido."""
        allowed_list = self.get_allowed_users_list()
        return len(allowed_list) == 0 or user_id in allowed_list

    def validate_settings(self) -> bool:
        """Valida que la configuración sea correcta."""
        errors = []
        
        if not self.telegram_token:
            errors.append("TELEGRAM_TOKEN es requerido")
        
        if self.radius_m <= 0:
            errors.append("RADIUS_M debe ser mayor a 0")
        
        if self.cooldown_seconds < 0:
            errors.append("COOLDOWN_SECONDS debe ser mayor o igual a 0")
        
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
