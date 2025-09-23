"""Validadores para el bot Caja Cercana ISP."""

import re
import logging
from typing import Optional, Tuple
from telegram import Update, Location

logger = logging.getLogger(__name__)


class InputValidator:
    """Validador de entradas del usuario."""

    @staticmethod
    def is_valid_coordinates(lat: float, lon: float) -> bool:
        """
        Valida que las coordenadas estén en rangos válidos.
        
        Args:
            lat: Latitud
            lon: Longitud
            
        Returns:
            True si las coordenadas son válidas
        """
        return (-90 <= lat <= 90) and (-180 <= lon <= 180)

    @staticmethod
    def is_valid_search_term(term: str) -> bool:
        """
        Valida que el término de búsqueda sea válido.
        
        Args:
            term: Término de búsqueda
            
        Returns:
            True si el término es válido
        """
        if not term or not term.strip():
            return False
        
        # Debe tener al menos 2 caracteres
        if len(term.strip()) < 2:
            return False
        
        # No debe contener caracteres especiales peligrosos
        dangerous_chars = ['<', '>', '"', "'", '&', ';', '(', ')', '{', '}']
        if any(char in term for char in dangerous_chars):
            return False
        
        return True

    @staticmethod
    def extract_search_term(text: str) -> Optional[str]:
        """
        Extrae el término de búsqueda de un comando.
        
        Args:
            text: Texto del comando
            
        Returns:
            Término de búsqueda o None si no es válido
        """
        # Remover comando y espacios
        term = text.strip()
        
        # Si es un comando, extraer el argumento
        if term.startswith('/'):
            parts = term.split(' ', 1)
            if len(parts) > 1:
                term = parts[1].strip()
            else:
                return None
        
        return term if InputValidator.is_valid_search_term(term) else None

    @staticmethod
    def is_location_message(text: str) -> bool:
        """
        Verifica si el mensaje es una solicitud de caja más cercana.
        
        Args:
            text: Texto del mensaje
            
        Returns:
            True si es una solicitud de caja más cercana
        """
        if not text:
            return False
        
        text_lower = text.lower().strip()
        
        # Patrones que indican solicitud de caja más cercana
        patterns = [
            r'caja.*cercana',
            r'caja.*más.*cercana',
            r'caja.*mas.*cercana',
            r'caja.*cerca',
            r'ubicación.*caja',
            r'ubicacion.*caja',
            r'buscar.*caja',
            r'necesito.*caja',
            r'dónde.*caja',
            r'donde.*caja'
        ]
        
        for pattern in patterns:
            if re.search(pattern, text_lower):
                return True
        
        return False


class LocationValidator:
    """Validador específico para ubicaciones."""

    @staticmethod
    def validate_telegram_location(location: Location) -> Tuple[bool, Optional[str]]:
        """
        Valida una ubicación de Telegram.
        
        Args:
            location: Objeto Location de Telegram
            
        Returns:
            Tupla (es_válida, mensaje_error)
        """
        try:
            if not location:
                return False, "No se recibió ubicación"
            
            lat = location.latitude
            lon = location.longitude
            
            if not InputValidator.is_valid_coordinates(lat, lon):
                return False, "Coordenadas inválidas"
            
            # Verificar que no esté en el océano (coordenadas 0,0)
            if lat == 0.0 and lon == 0.0:
                return False, "Ubicación no válida (coordenadas 0,0)"
            
            return True, None
            
        except Exception as e:
            logger.error(f"Error validando ubicación: {e}")
            return False, "Error al procesar ubicación"

    @staticmethod
    def is_location_in_ecuador(lat: float, lon: float) -> bool:
        """
        Verifica si las coordenadas están en Ecuador.
        
        Args:
            lat: Latitud
            lon: Longitud
            
        Returns:
            True si está en Ecuador
        """
        # Aproximación de los límites de Ecuador
        ecuador_bounds = {
            'min_lat': -5.0,
            'max_lat': 1.5,
            'min_lon': -92.0,
            'max_lon': -75.0
        }
        
        return (ecuador_bounds['min_lat'] <= lat <= ecuador_bounds['max_lat'] and
                ecuador_bounds['min_lon'] <= lon <= ecuador_bounds['max_lon'])


class UserValidator:
    """Validador de usuarios."""

    @staticmethod
    def is_valid_user_id(user_id: int) -> bool:
        """
        Valida que el ID de usuario sea válido.
        
        Args:
            user_id: ID del usuario de Telegram
            
        Returns:
            True si el ID es válido
        """
        return isinstance(user_id, int) and user_id > 0

    @staticmethod
    def get_user_info(update: Update) -> Tuple[Optional[int], Optional[str]]:
        """
        Extrae información del usuario del update.
        
        Args:
            update: Update de Telegram
            
        Returns:
            Tupla (user_id, username)
        """
        try:
            if not update.effective_user:
                return None, None
            
            user = update.effective_user
            user_id = user.id
            username = user.username or user.first_name or "Usuario"
            
            return user_id, username
            
        except Exception as e:
            logger.error(f"Error obteniendo información del usuario: {e}")
            return None, None


class MessageValidator:
    """Validador de mensajes."""

    @staticmethod
    def is_valid_message(update: Update) -> bool:
        """
        Valida que el update contenga un mensaje válido.
        
        Args:
            update: Update de Telegram
            
        Returns:
            True si el mensaje es válido
        """
        return (update.message is not None and 
                update.message.text is not None and 
                update.message.text.strip() != "")

    @staticmethod
    def clean_message_text(text: str) -> str:
        """
        Limpia el texto del mensaje.
        
        Args:
            text: Texto del mensaje
            
        Returns:
            Texto limpio
        """
        if not text:
            return ""
        
        # Remover espacios extra y caracteres de control
        cleaned = re.sub(r'\s+', ' ', text.strip())
        
        # Remover caracteres de control
        cleaned = re.sub(r'[\x00-\x1f\x7f-\x9f]', '', cleaned)
        
        return cleaned
