from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional
from app.database import get_db
from app.schemas.provider import ProviderSearch, ProviderResponse, ProviderListResponse
from app.services.provider_service import ProviderService
import logging

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/providers", tags=["providers"])

@router.get("/", response_model=ProviderListResponse)
@router.get("", response_model=ProviderListResponse)  # Add this line to handle both URLs
async def get_providers(
    drg: Optional[str] = Query(None, description="DRG code or description to search for"),
    zip_code: Optional[str] = Query(None, description="ZIP code for location-based search"),
    radius_km: Optional[float] = Query(None, description="Search radius in kilometers (required if zip_code provided)"),
    db: AsyncSession = Depends(get_db)
):
    """
    Search for hospitals by DRG, ZIP code, and radius.
    
    - **drg**: MS-DRG code (e.g., "470") or description (e.g., "knee replacement")
    - **zip_code**: ZIP code for location search (optional)
    - **radius_km**: Search radius in kilometers (required only if zip_code provided)
    
    Returns hospitals sorted by average_covered_charges (lowest first).
    """
    
    # Create search parameters object
    search_params = ProviderSearch(
        drg=drg,
        zip_code=zip_code,
        radius_km=radius_km
    )
    
    # Validate parameters
    if search_params.zip_code and not search_params.radius_km:
        raise HTTPException(
            status_code=400, 
            detail="radius_km is required when zip_code is provided"
        )
    
    if search_params.radius_km and not search_params.zip_code:
        raise HTTPException(
            status_code=400, 
            detail="zip_code is required when radius_km is provided"
        )
    
    if search_params.radius_km and search_params.radius_km <= 0:
        raise HTTPException(
            status_code=400, 
            detail="radius_km must be greater than 0"
        )
    
    try:
        # Create service instance
        provider_service = ProviderService(db)
        
        # Perform search based on parameters
        if search_params.zip_code and search_params.radius_km:
            providers = await provider_service.search_providers_by_radius(search_params)
        else:
            providers = await provider_service.search_providers_simple(search_params)
        
        # Return structured response
        return ProviderListResponse(
            providers=providers,
            total_count=len(providers),
            search_params=search_params
        )
            
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Provider search failed: {e}")
        raise HTTPException(status_code=500, detail="Search failed. Please try again later.") 