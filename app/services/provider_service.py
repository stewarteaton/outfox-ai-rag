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
        
        # Get coordinates for the search ZIP code
        search_lat, search_lng = await GeocodingService.get_zip_coordinates(
            search_params.zip_code
        )
        
        if not search_lat or not search_lng:
            raise ValueError(f"Could not get coordinates for ZIP code {search_params.zip_code}")
        
        # Build the geographic search query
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
                pr.rating,
                -- Calculate distance in kilometers using Haversine formula
                (
                    6371 * acos(
                        cos(radians(:search_lat)) * cos(radians(p.latitude)) *
                        cos(radians(p.longitude) - radians(:search_lng)) +
                        sin(radians(:search_lat)) * sin(radians(p.latitude))
                    )
                ) as distance_km
            FROM providers p
            JOIN provider_procedures pp ON p.provider_id = pp.provider_id
            JOIN drgs d ON pp.drg_code = d.drg_code
            LEFT JOIN provider_ratings pr ON p.provider_id = pr.provider_id
            WHERE p.latitude IS NOT NULL 
            AND p.longitude IS NOT NULL
            AND (
                :drg IS NULL 
                OR d.drg_code = :drg 
                OR d.drg_description ILIKE :drg_desc
            )
            HAVING (
                6371 * acos(
                    cos(radians(:search_lat)) * cos(radians(p.latitude)) *
                    cos(radians(p.longitude) - radians(:search_lng)) +
                    sin(radians(:search_lat)) * sin(radians(p.latitude))
                )
            ) <= :radius_km
            ORDER BY pp.average_covered_charges ASC, distance_km ASC
        """)
        
        # Execute the query
        result = await self.db.execute(query, {
            "drg": search_params.drg,
            "drg_desc": f"%{search_params.drg}%" if search_params.drg else None,
            "search_lat": search_lat,
            "search_lng": search_lng,
            "radius_km": search_params.radius_km
        })
        
        providers = result.fetchall()
        logger.info(f"Found {len(providers)} providers within {search_params.radius_km}km of {search_params.zip_code}")
        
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
                    pr.rating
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
                    pr.rating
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
    
    def _row_to_provider_response(self, row) -> ProviderResponse:
        """Convert database row to ProviderResponse schema"""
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
            rating=row.rating,
            distance_km=round(getattr(row, 'distance_km', 0), 2) if hasattr(row, 'distance_km') else None
        ) 