from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text, select
from typing import List, Optional
from app.schemas.provider import ProviderSearch, ProviderResponse
from app.services.geocoding import GeocodingService
import logging

logger = logging.getLogger(__name__)

class ProviderService:
    """Service for handling provider-related database operations"""
    
    def __init__(self, db: AsyncSession):
        self.db = db
    
    async def search_providers_by_radius(
        self, 
        search_params: ProviderSearch
    ) -> List[ProviderResponse]:
        """Search providers within a geographic radius"""
        
        if not search_params.zip_code or not search_params.radius_km:
            raise ValueError("ZIP code and radius are required for geographic search")
        
        # First try to get coordinates from the database (using stored provider coordinates)
        coords = await GeocodingService.get_zip_coordinates_from_db(
            self.db, search_params.zip_code
        )
        
        if coords:
            search_lat, search_lng = coords
        else:
            # If not found in database, fall back to external geocoding
            logger.info(f"ZIP {search_params.zip_code} not found in database, using external geocoding...")
            coords = await GeocodingService.get_zip_coordinates(
                search_params.zip_code
            )
            if coords:
                search_lat, search_lng = coords
            else:
                search_lat, search_lng = None, None
        
        if not search_lat or not search_lng:
            raise ValueError(f"Could not get coordinates for ZIP code {search_params.zip_code}")
        
        # Build the geographic search query using stored coordinates with distance calculation
        if search_params.drg:
            # Search with DRG filter
            query = text("""
                SELECT 
                    p.provider_id,
                    p.provider_name,
                    p.provider_city,
                    p.provider_state,
                    p.provider_zip_code,
                    p.latitude,
                    p.longitude,
                    d.drg_code,
                    d.drg_description,
                    pp.total_discharges,
                    pp.average_covered_charges,
                    pp.average_total_payments,
                    pp.average_medicare_payments,
                    pr.rating as provider_rating,
                    pp.quality_rating as procedure_rating,
                    -- Calculate distance in kilometers using simpler formula (approximate but faster)
                    (
                        ABS(p.latitude - :search_lat) * 111.32 + ABS(p.longitude - :search_lng) * 111.32
                    ) as distance_km
                FROM providers p
                JOIN provider_procedures pp ON p.provider_id = pp.provider_id
                JOIN drgs d ON pp.drg_code = d.drg_code
                LEFT JOIN provider_ratings pr ON p.provider_id = pr.provider_id
                WHERE p.latitude IS NOT NULL 
                AND p.longitude IS NOT NULL
                AND (d.drg_code = :drg OR d.drg_description ILIKE :drg_desc)
                AND (
                    ABS(p.latitude - :search_lat) * 111.32 + ABS(p.longitude - :search_lng) * 111.32
                ) <= :radius_km
                ORDER BY pp.average_covered_charges ASC, distance_km ASC
            """)
            
            # Execute the query with DRG filter
            try:
                result = await self.db.execute(query, {
                    "drg": search_params.drg,
                    "drg_desc": f"%{search_params.drg}%",
                    "search_lat": search_lat,
                    "search_lng": search_lng,
                    "radius_km": search_params.radius_km
                })
            except Exception as e:
                logger.error(f"Database query failed: {e}")
                logger.error(f"Query parameters: drg={search_params.drg}, search_lat={search_lat}, search_lng={search_lng}, radius_km={search_params.radius_km}")
                raise
        else:
            # Search without DRG filter (all procedures)
            query = text("""
                SELECT 
                    p.provider_id,
                    p.provider_name,
                    p.provider_city,
                    p.provider_state,
                    p.provider_zip_code,
                    p.latitude,
                    p.longitude,
                    d.drg_code,
                    d.drg_description,
                    pp.total_discharges,
                    pp.average_covered_charges,
                    pp.average_total_payments,
                    pp.average_medicare_payments,
                    pr.rating as provider_rating,
                    pp.quality_rating as procedure_rating,
                    -- Calculate distance in kilometers using simpler formula (approximate but faster)
                    (
                        ABS(p.latitude - :search_lat) * 111.32 + ABS(p.longitude - :search_lng) * 111.32
                    ) as distance_km
                FROM providers p
                JOIN provider_procedures pp ON p.provider_id = pp.provider_id
                JOIN drgs d ON pp.drg_code = d.drg_code
                LEFT JOIN provider_ratings pr ON p.provider_id = pr.provider_id
                WHERE p.latitude IS NOT NULL 
                AND p.longitude IS NOT NULL
                AND (
                    ABS(p.latitude - :search_lat) * 111.32 + ABS(p.longitude - :search_lng) * 111.32
                ) <= :radius_km
                ORDER BY pp.average_covered_charges ASC, distance_km ASC
            """)
            
            # Execute the query without DRG filter
            try:
                result = await self.db.execute(query, {
                    "search_lat": search_lat,
                    "search_lng": search_lng,
                    "radius_km": search_params.radius_km
                })
            except Exception as e:
                logger.error(f"Database query failed: {e}")
                logger.error(f"Query parameters: search_lat={search_lat}, search_lng={search_lng}, radius_km={search_params.radius_km}")
                raise
        
        providers = result.fetchall()
        logger.info(f"Found {len(providers)} providers within {search_params.radius_km}km of ZIP {search_params.zip_code}")
        
        return [self._row_to_provider_response(row) for row in providers]
    
    async def search_providers_by_coordinates(
        self,
        latitude: float,
        longitude: float,
        radius_km: float,
        drg: Optional[str] = None
    ) -> List[ProviderResponse]:
        """Search providers within a geographic radius using direct coordinates"""
        
        if not latitude or not longitude or not radius_km:
            raise ValueError("Latitude, longitude, and radius are required for coordinate-based search")
        
        # Build the geographic search query using provided coordinates
        if drg:
            # Search with DRG filter
            query = text("""
                SELECT 
                    p.provider_id,
                    p.provider_name,
                    p.provider_city,
                    p.provider_state,
                    p.provider_zip_code,
                    p.latitude,
                    p.longitude,
                    d.drg_code,
                    d.drg_description,
                    pp.total_discharges,
                    pp.average_covered_charges,
                    pp.average_total_payments,
                    pp.average_medicare_payments,
                    pr.rating as provider_rating,
                    pp.quality_rating as procedure_rating,
                    -- Calculate distance in kilometers using simpler formula (approximate but faster)
                    (
                        ABS(p.latitude - :search_lat) * 111.32 + ABS(p.longitude - :search_lng) * 111.32
                    ) as distance_km
                FROM providers p
                JOIN provider_procedures pp ON p.provider_id = pp.provider_id
                JOIN drgs d ON pp.drg_code = d.drg_code
                LEFT JOIN provider_ratings pr ON p.provider_id = pr.provider_id
                WHERE p.latitude IS NOT NULL 
                AND p.longitude IS NOT NULL
                AND (d.drg_code = :drg OR d.drg_description ILIKE :drg_desc)
                AND (
                    ABS(p.latitude - :search_lat) * 111.32 + ABS(p.longitude - :search_lng) * 111.32
                ) <= :radius_km
                ORDER BY pp.average_covered_charges ASC, distance_km ASC
            """)
            
            # Execute the query with DRG filter
            try:
                result = await self.db.execute(query, {
                    "drg": drg,
                    "drg_desc": f"%{drg}%",
                    "search_lat": latitude,
                    "search_lng": longitude,
                    "radius_km": radius_km
                })
            except Exception as e:
                logger.error(f"Database query failed: {e}")
                logger.error(f"Query parameters: drg={drg}, search_lat={latitude}, search_lng={longitude}, radius_km={radius_km}")
                raise
        else:
            # Search without DRG filter (all procedures)
            query = text("""
                SELECT 
                    p.provider_id,
                    p.provider_name,
                    p.provider_city,
                    p.provider_state,
                    p.provider_zip_code,
                    p.latitude,
                    p.longitude,
                    d.drg_code,
                    d.drg_description,
                    pp.total_discharges,
                    pp.average_covered_charges,
                    pp.average_total_payments,
                    pp.average_medicare_payments,
                    pr.rating as provider_rating,
                    pp.quality_rating as procedure_rating,
                    -- Calculate distance in kilometers using simpler formula (approximate but faster)
                    (
                        ABS(p.latitude - :search_lat) * 111.32 + ABS(p.longitude - :search_lng) * 111.32
                    ) as distance_km
                FROM providers p
                JOIN provider_procedures pp ON p.provider_id = pp.provider_id
                JOIN drgs d ON pp.drg_code = d.drg_code
                LEFT JOIN provider_ratings pr ON p.provider_id = pr.provider_id
                WHERE p.latitude IS NOT NULL 
                AND p.longitude IS NOT NULL
                AND (
                    ABS(p.latitude - :search_lat) * 111.32 + ABS(p.longitude - :search_lng) * 111.32
                ) <= :radius_km
                ORDER BY pp.average_covered_charges ASC, distance_km ASC
            """)
            
            # Execute the query without DRG filter
            try:
                result = await self.db.execute(query, {
                    "search_lat": latitude,
                    "search_lng": longitude,
                    "radius_km": radius_km
                })
            except Exception as e:
                logger.error(f"Database query failed: {e}")
                logger.error(f"Query parameters: search_lat={latitude}, search_lng={longitude}, radius_km={radius_km}")
                raise
        
        providers = result.fetchall()
        logger.info(f"Found {len(providers)} providers within {radius_km}km of coordinates ({latitude}, {longitude})")
        
        return [self._row_to_provider_response(row) for row in providers]
    
    async def search_providers_simple(
        self, 
        search_params: ProviderSearch
    ) -> List[ProviderResponse]:
        """Simple search without geographic constraints"""
        
        if not search_params.drg:
            # Return all providers if no DRG specified
            query = text("""
                SELECT 
                    p.provider_id,
                    p.provider_name,
                    p.provider_city,
                    p.provider_state,
                    p.provider_zip_code,
                    d.drg_code,
                    d.drg_description,
                    pp.total_discharges,
                    pp.average_covered_charges,
                    pp.average_total_payments,
                    pp.average_medicare_payments,
                    pr.rating as provider_rating,
                    pp.quality_rating as procedure_rating
                FROM providers p
                JOIN provider_procedures pp ON p.provider_id = pp.provider_id
                JOIN drgs d ON pp.drg_code = d.drg_code
                LEFT JOIN provider_ratings pr ON p.provider_id = pr.provider_id
                ORDER BY pp.average_covered_charges ASC
                LIMIT 100
            """)
            
            result = await self.db.execute(query)
        else:
            # Search by DRG code or description
            query = text("""
                SELECT 
                    p.provider_id,
                    p.provider_name,
                    p.provider_city,
                    p.provider_state,
                    p.provider_zip_code,
                    d.drg_code,
                    d.drg_description,
                    pp.total_discharges,
                    pp.average_covered_charges,
                    pp.average_total_payments,
                    pp.average_medicare_payments,
                    pr.rating as provider_rating,
                    pp.quality_rating as procedure_rating
                FROM providers p
                JOIN provider_procedures pp ON p.provider_id = pp.provider_id
                JOIN drgs d ON pp.drg_code = d.drg_code
                LEFT JOIN provider_ratings pr ON p.provider_id = pr.provider_id
                WHERE d.drg_code = :drg 
                OR d.drg_description ILIKE :drg_desc
                ORDER BY pp.average_covered_charges ASC
            """)
            
            result = await self.db.execute(query, {
                "drg": search_params.drg,
                "drg_desc": f"%{search_params.drg}%"
            })
        
        providers = result.fetchall()
        logger.info(f"Found {len(providers)} providers for search: {search_params.drg or 'all'}")
        
        return [self._row_to_provider_response(row) for row in providers]
    
    async def find_nearby_providers(
        self,
        provider_id: str,
        radius_km: float,
        drg: Optional[str] = None
    ) -> List[ProviderResponse]:
        """Find providers within a radius of a specific provider"""
        
        # First get the coordinates of the reference provider
        query = text("""
            SELECT latitude, longitude 
            FROM providers 
            WHERE provider_id = :provider_id
        """)
        
        result = await self.db.execute(query, {"provider_id": provider_id})
        provider = result.fetchone()
        
        if not provider or not provider.latitude or not provider.longitude:
            raise ValueError(f"Provider {provider_id} not found or has no coordinates")
        
        # Now search for nearby providers using the reference provider's coordinates
        return await self.search_providers_by_coordinates(
            latitude=provider.latitude,
            longitude=provider.longitude,
            radius_km=radius_km,
            drg=drg
        )
    
    def _row_to_provider_response(self, row) -> ProviderResponse:
        """Convert database row to ProviderResponse schema"""
        # Get distance_km if available
        distance_km = None
        if hasattr(row, 'distance_km') and row.distance_km is not None:
            distance_km = round(row.distance_km, 2)
        
        return ProviderResponse(
            provider_id=row.provider_id,
            provider_name=row.provider_name,
            provider_city=row.provider_city,
            provider_state=row.provider_state,
            provider_zip_code=row.provider_zip_code,
            latitude=getattr(row, 'latitude', None),
            longitude=getattr(row, 'longitude', None),
            drg_code=row.drg_code,
            drg_description=row.drg_description,
            total_discharges=row.total_discharges,
            average_covered_charges=row.average_covered_charges,
            average_total_payments=row.average_total_payments,
            average_medicare_payments=row.average_medicare_payments,
            provider_rating=getattr(row, 'provider_rating', None),
            procedure_rating=getattr(row, 'procedure_rating', None),
            distance_km=distance_km
        ) 