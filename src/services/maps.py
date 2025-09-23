"""Servicios de integración con mapas para Caja Cercana ISP."""

import logging
from typing import Optional
from urllib.parse import quote

logger = logging.getLogger(__name__)


class MapsService:
    """Servicio para generar enlaces de mapas."""

    @staticmethod
    def build_gmaps_link(lat: float, lon: float, label: str = "") -> str:
        """
        Genera un enlace de Google Maps para un punto específico.
        
        Args:
            lat: Latitud
            lon: Longitud
            label: Etiqueta opcional para el punto
            
        Returns:
            URL de Google Maps
        """
        try:
            base_url = "https://www.google.com/maps"
            params = f"q={lat},{lon}"
            
            if label:
                params += f"&q={quote(label)}"
            
            return f"{base_url}?{params}"
        except Exception as e:
            logger.error(f"Error generando enlace de Google Maps: {e}")
            return f"https://www.google.com/maps?q={lat},{lon}"

    @staticmethod
    def build_gmaps_directions_link(
        user_lat: float, 
        user_lon: float, 
        dest_lat: float, 
        dest_lon: float, 
        mode: str = "driving"
    ) -> str:
        """
        Genera un enlace de Google Maps con direcciones.
        
        Args:
            user_lat: Latitud del usuario
            user_lon: Longitud del usuario
            dest_lat: Latitud del destino
            dest_lon: Longitud del destino
            mode: Modo de transporte (driving, walking, transit)
            
        Returns:
            URL de Google Maps con direcciones
        """
        try:
            base_url = "https://www.google.com/maps/dir"
            origin = f"{user_lat},{user_lon}"
            destination = f"{dest_lat},{dest_lon}"
            
            params = f"?api=1&origin={origin}&destination={destination}&travelmode={mode}"
            return f"{base_url}{params}"
        except Exception as e:
            logger.error(f"Error generando enlace de direcciones: {e}")
            return f"https://www.google.com/maps/dir/{user_lat},{user_lon}/{dest_lat},{dest_lon}"

    @staticmethod
    def build_osm_link(lat: float, lon: float, zoom: int = 17) -> str:
        """
        Genera un enlace de OpenStreetMap para un punto específico.
        
        Args:
            lat: Latitud
            lon: Longitud
            zoom: Nivel de zoom (1-18)
            
        Returns:
            URL de OpenStreetMap
        """
        try:
            return f"https://www.openstreetmap.org/?mlat={lat}&mlon={lon}#map={zoom}/{lat}/{lon}"
        except Exception as e:
            logger.error(f"Error generando enlace de OSM: {e}")
            return f"https://www.openstreetmap.org/?mlat={lat}&mlon={lon}"

    @staticmethod
    def build_whatsapp_location_link(lat: float, lon: float, label: str = "") -> str:
        """
        Genera un enlace de WhatsApp para compartir ubicación.
        
        Args:
            lat: Latitud
            lon: Longitud
            label: Etiqueta opcional
            
        Returns:
            URL de WhatsApp
        """
        try:
            location_text = f"Ubicación: {lat},{lon}"
            if label:
                location_text += f" - {label}"
            
            message = f"https://wa.me/?text={quote(location_text)}"
            return message
        except Exception as e:
            logger.error(f"Error generando enlace de WhatsApp: {e}")
            return f"https://wa.me/?text=Ubicación: {lat},{lon}"

    @staticmethod
    def format_location_message(
        caja_name: str,
        distance_m: float,
        address: Optional[str] = None,
        caja_lat: float = 0.0,
        caja_lon: float = 0.0,
        user_lat: float = 0.0,
        user_lon: float = 0.0
    ) -> str:
        """
        Formatea un mensaje con información de ubicación y enlaces.
        
        Args:
            caja_name: Nombre de la caja
            distance_m: Distancia en metros
            address: Dirección de la caja
            caja_lat, caja_lon: Coordenadas de la caja
            user_lat, user_lon: Coordenadas del usuario
            
        Returns:
            Mensaje formateado
        """
        try:
            # Formatear distancia
            if distance_m < 1000:
                distance_str = f"{int(distance_m)}m"
            else:
                distance_str = f"{distance_m/1000:.1f}km"
            
            # Construir mensaje
            message = f"📍 **{caja_name}**\n"
            message += f"📏 Distancia: {distance_str}\n"
            
            if address:
                message += f"🏠 Dirección: {address}\n"
            
            # Agregar enlaces
            gmaps_link = MapsService.build_gmaps_link(caja_lat, caja_lon, caja_name)
            message += f"\n🗺️ [Abrir en Google Maps]({gmaps_link})"
            
            if user_lat and user_lon:
                directions_link = MapsService.build_gmaps_directions_link(
                    user_lat, user_lon, caja_lat, caja_lon
                )
                message += f"\n🚗 [Cómo llegar]({directions_link})"
            
            return message
            
        except Exception as e:
            logger.error(f"Error formateando mensaje de ubicación: {e}")
            return f"📍 {caja_name} - {distance_m}m de distancia"
