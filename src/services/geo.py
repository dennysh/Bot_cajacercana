"""Servicios de cálculo geográfico para Caja Cercana ISP."""

import math
import logging
from typing import List, Tuple, Optional
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class GeoPoint:
    """Punto geográfico con latitud y longitud."""
    lat: float
    lon: float

    def __str__(self) -> str:
        return f"({self.lat:.6f}, {self.lon:.6f})"


class GeoCalculator:
    """Calculadora de distancias geográficas usando la fórmula de Haversine."""

    # Radio de la Tierra en metros
    EARTH_RADIUS_M = 6371000

    @staticmethod
    def haversine_distance(point1: GeoPoint, point2: GeoPoint) -> float:
        """
        Calcula la distancia entre dos puntos geográficos usando la fórmula de Haversine.
        
        Args:
            point1: Primer punto geográfico
            point2: Segundo punto geográfico
            
        Returns:
            Distancia en metros
        """
        try:
            # Convertir grados a radianes
            lat1_rad = math.radians(point1.lat)
            lat2_rad = math.radians(point2.lat)
            delta_lat = math.radians(point2.lat - point1.lat)
            delta_lon = math.radians(point2.lon - point1.lon)

            # Fórmula de Haversine
            a = (math.sin(delta_lat / 2) ** 2 +
                 math.cos(lat1_rad) * math.cos(lat2_rad) *
                 math.sin(delta_lon / 2) ** 2)
            c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

            distance = GeoCalculator.EARTH_RADIUS_M * c
            return round(distance, 2)

        except Exception as e:
            logger.error(f"Error calculando distancia Haversine: {e}")
            return float('inf')

    @staticmethod
    def haversine_distance_coords(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        """
        Calcula la distancia entre dos coordenadas usando Haversine.
        
        Args:
            lat1, lon1: Coordenadas del primer punto
            lat2, lon2: Coordenadas del segundo punto
            
        Returns:
            Distancia en metros
        """
        point1 = GeoPoint(lat1, lon1)
        point2 = GeoPoint(lat2, lon2)
        return GeoCalculator.haversine_distance(point1, point2)

    @staticmethod
    def validate_coordinates(lat: float, lon: float) -> bool:
        """
        Valida que las coordenadas estén dentro de rangos válidos.
        
        Args:
            lat: Latitud
            lon: Longitud
            
        Returns:
            True si las coordenadas son válidas
        """
        return (-90 <= lat <= 90) and (-180 <= lon <= 180)

    @staticmethod
    def is_within_radius(point1: GeoPoint, point2: GeoPoint, radius_m: float) -> bool:
        """
        Verifica si dos puntos están dentro de un radio específico.
        
        Args:
            point1: Primer punto
            point2: Segundo punto
            radius_m: Radio en metros
            
        Returns:
            True si están dentro del radio
        """
        distance = GeoCalculator.haversine_distance(point1, point2)
        return distance <= radius_m


class CajaFinder:
    """Buscador de cajas más cercanas."""

    def __init__(self, cajas: List, radius_m: float = 5000):
        """
        Inicializa el buscador de cajas.
        
        Args:
            cajas: Lista de cajas disponibles
            radius_m: Radio de búsqueda en metros
        """
        self.cajas = cajas
        self.radius_m = radius_m

    def find_closest_caja(self, user_lat: float, user_lon: float) -> Tuple[Optional[object], float]:
        """
        Encuentra la caja más cercana al usuario.
        
        Args:
            user_lat: Latitud del usuario
            user_lon: Longitud del usuario
            
        Returns:
            Tupla con (caja_más_cercana, distancia_en_metros)
        """
        if not self.cajas:
            return None, float('inf')

        user_point = GeoPoint(user_lat, user_lon)
        closest_caja = None
        min_distance = float('inf')

        for caja in self.cajas:
            caja_point = GeoPoint(caja.lat, caja.lon)
            distance = GeoCalculator.haversine_distance(user_point, caja_point)
            
            if distance < min_distance:
                min_distance = distance
                closest_caja = caja

        return closest_caja, min_distance

    def find_cajas_within_radius(self, user_lat: float, user_lon: float) -> List[Tuple[object, float]]:
        """
        Encuentra todas las cajas dentro del radio especificado.
        
        Args:
            user_lat: Latitud del usuario
            user_lon: Longitud del usuario
            
        Returns:
            Lista de tuplas (caja, distancia)
        """
        user_point = GeoPoint(user_lat, user_lon)
        cajas_within = []

        for caja in self.cajas:
            caja_point = GeoPoint(caja.lat, caja.lon)
            distance = GeoCalculator.haversine_distance(user_point, caja_point)
            
            if distance <= self.radius_m:
                cajas_within.append((caja, distance))

        # Ordenar por distancia y luego por prioridad
        cajas_within.sort(key=lambda x: (x[1], -x[0].prioridad))
        return cajas_within

    def find_top_cajas(self, user_lat: float, user_lon: float, limit: int = 3) -> List[Tuple[object, float]]:
        """
        Encuentra las N cajas más cercanas.
        
        Args:
            user_lat: Latitud del usuario
            user_lon: Longitud del usuario
            limit: Número máximo de cajas a retornar
            
        Returns:
            Lista de tuplas (caja, distancia) ordenadas por distancia
        """
        user_point = GeoPoint(user_lat, user_lon)
        cajas_distances = []

        for caja in self.cajas:
            caja_point = GeoPoint(caja.lat, caja.lon)
            distance = GeoCalculator.haversine_distance(user_point, caja_point)
            cajas_distances.append((caja, distance))

        # Ordenar por distancia y luego por prioridad
        cajas_distances.sort(key=lambda x: (x[1], -x[0].prioridad))
        return cajas_distances[:limit]


def format_distance(distance_m: float) -> str:
    """
    Formatea la distancia en metros a un string legible.
    
    Args:
        distance_m: Distancia en metros
        
    Returns:
        String formateado de la distancia
    """
    if distance_m < 1000:
        return f"{int(distance_m)}m"
    else:
        km = distance_m / 1000
        return f"{km:.1f}km"
