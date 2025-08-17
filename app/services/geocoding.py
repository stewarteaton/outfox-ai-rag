import aiohttp
from typing import Optional, Tuple
import logging

logger = logging.getLogger(__name__)

class GeocodingService:
    """Service for handling ZIP code to coordinate conversions"""
    
    @staticmethod
    async def get_zip_coordinates(zip_code: str) -> Optional[Tuple[float, float]]:
        """
        Get coordinates for a ZIP code using a geocoding service
        
        Args:
            zip_code: The ZIP code to geocode
            
        Returns:
            Tuple of (latitude, longitude) or None if failed
        """
        url = f"https://api.zippopotam.us/US/{zip_code}"
        
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, timeout=5) as response:
                    if response.status == 200:
                        data = await response.json()
                        lat = float(data['places'][0]['latitude'])
                        lng = float(data['places'][0]['longitude'])
                        logger.info(f"Successfully geocoded ZIP {zip_code}: {lat}, {lng}")
                        return lat, lng
                    else:
                        logger.warning(f"Geocoding failed for ZIP {zip_code}: HTTP {response.status}")
                        
        except Exception as e:
            logger.error(f"Error geocoding ZIP {zip_code}: {e}")
            
        return None

    @staticmethod
    def calculate_distance(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
        """
        Calculate distance between two points using Haversine formula
        
        Args:
            lat1, lng1: First point coordinates
            lat2, lng2: Second point coordinates
            
        Returns:
            Distance in kilometers
        """
        import math
        
        # Convert to radians
        lat1, lng1, lat2, lng2 = map(math.radians, [lat1, lng1, lat2, lng2])
        
        # Haversine formula
        dlat = lat2 - lat1
        dlng = lng2 - lng1
        a = math.sin(dlat/2)**2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlng/2)**2
        c = 2 * math.asin(math.sqrt(a))
        
        # Earth's radius in kilometers
        r = 6371
        
        return c * r 