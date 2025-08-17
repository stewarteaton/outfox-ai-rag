from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.schemas.ask import AskRequest, AskResponse
from app.services.ai_service import AIService
import logging

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/ask", tags=["ask"])

@router.post("/", response_model=AskResponse)
async def ask_question(
    request: AskRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    Natural language interface for healthcare cost queries.
    
    Accepts questions like:
    - "Who is cheapest for DRG 470 within 25 miles of 10001?"
    - "What's the cheapest hospital for knee replacement near me?"
    - "Which hospitals have the best ratings for heart failure?"
    
    Returns grounded answers based on database results.
    """
    
    try:
        # Validate the question
        if not request.question or len(request.question.strip()) < 10:
            raise HTTPException(
                status_code=400,
                detail="Question must be at least 10 characters long"
            )
        
        # Check if question is within scope
        if not _is_question_in_scope(request.question):
            return AskResponse(
                answer="I can only answer questions about healthcare costs, hospital quality, and provider information. Please ask about hospital costs, ratings, or provider details.",
                confidence=0.0,
                explanation="Question is outside the scope of healthcare cost and quality data",
                is_out_of_scope=True
            )
        
        # Create AI service instance
        ai_service = AIService(db)
        
        # Process the question
        result = await ai_service.process_question(
            question=request.question,
            user_location=request.user_location
        )
        
        # Convert result to response model
        try:
            response = AskResponse(
                answer=result["answer"],
                sql_query=result.get("sql_query"),
                providers=result.get("providers"),
                total_count=result.get("total_count"),
                confidence=result["confidence"],
                explanation=result.get("explanation"),
                is_out_of_scope=result["is_out_of_scope"]
            )
            
            logger.info(f"Successfully processed question: {request.question[:50]}...")
            return response
            
        except Exception as e:
            logger.error(f"Error creating response model: {e}")
            # Fallback to a safe response
            return AskResponse(
                answer="I found some results but encountered an issue formatting them. Please try rephrasing your question.",
                confidence=result.get("confidence", 0.5),
                explanation="Data formatting error occurred",
                is_out_of_scope=False
            )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error processing ask request: {e}")
        raise HTTPException(
            status_code=500,
            detail="Failed to process your question. Please try again later."
        )

def _is_question_in_scope(question: str) -> bool:
    """
    Check if the question is within the scope of healthcare cost and quality data.
    """
    question_lower = question.lower()
    
    # Healthcare-related keywords
    healthcare_keywords = [
        "hospital", "provider", "doctor", "medical", "healthcare", "health care",
        "cost", "price", "charge", "payment", "affordable", "cheap", "expensive",
        "rating", "quality", "performance", "best", "worst", "top", "ranked",
        "procedure", "failure", "treatment", "drg", "diagnosis", "discharge",
        "medicare", "insurance", "covered", "total", "average"
    ]
    
    # Location-related keywords
    location_keywords = [
        "near", "within", "miles", "km", "kilometers", "distance", "location",
        "zip", "zipcode", "city", "state", "area", "region"
    ]
    
    # Check if question contains healthcare-related content
    has_healthcare_content = any(keyword in question_lower for keyword in healthcare_keywords)
    
    # Check if question contains location-related content
    has_location_content = any(keyword in question_lower for keyword in location_keywords)
    
    # Question is in scope if it has healthcare content or is asking about location-based healthcare
    return has_healthcare_content or has_location_content 