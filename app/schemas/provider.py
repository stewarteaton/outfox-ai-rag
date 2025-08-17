from pydantic import BaseModel
from typing import Optional, List
from decimal import Decimal

class ProviderBase(BaseModel):
    provider_id: str
    provider_name: str
    provider_city: str
    provider_state: str
    provider_zip_code: str

class ProviderSearch(BaseModel):
    drg: Optional[str] = None
    zip_code: Optional[str] = None
    radius_km: Optional[float] = None

class ProviderResponse(BaseModel):
    provider_id: str
    provider_name: str
    provider_city: str
    provider_state: str
    provider_zip_code: str
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    drg_code: str
    drg_description: str
    total_discharges: int
    average_covered_charges: float
    average_total_payments: float
    average_medicare_payments: float
    provider_rating: Optional[float] = None  # Overall provider rating
    procedure_rating: Optional[float] = None  # Procedure-specific rating
    distance_km: Optional[float] = None

class ProviderListResponse(BaseModel):
    providers: List[ProviderResponse]
    total_count: int
    search_params: ProviderSearch 