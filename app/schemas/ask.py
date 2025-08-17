from pydantic import BaseModel
from typing import Optional, List, Any
from app.schemas.provider import ProviderResponse

class AskRequest(BaseModel):
    question: str
    user_location: Optional[str] = None  # ZIP code or city for "near me" queries

class AskResponse(BaseModel):
    answer: str
    sql_query: Optional[str] = None
    providers: Optional[List[ProviderResponse]] = None
    total_count: Optional[int] = None
    confidence: float  # 0.0 to 1.0
    explanation: Optional[str] = None
    is_out_of_scope: bool = False 