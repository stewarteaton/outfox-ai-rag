from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import create_tables, get_db
from app.models import Provider, ProviderRating

app = FastAPI(title="Healthcare Cost Navigator", version="1.0.0")

# Add CORS middleware
app.add_middleware(
  CORSMiddleware,
  allow_origins=["*"],
  allow_credentials=True,
  allow_methods=["*"],
  allow_headers=["*"],
)

@app.get("startup")
async def startup_event():
  await create_tables()
  
@app.get("/")
async def root():
  return {"message": "Healthcare Cost Navigator API"}

@app.get("/health")
async def health_check():
  return {"status": "healthy"}

@app.get("/test-db")
async def test_db(db: AsyncSession = Depends(get_db)):
  try:
    # Test a smimple query
    result = await db.execute(text("SELECT 1"))
    return { "database": "connected", "test_query": result.scalar()}
  except Exception as e:
    return { "database": "error", "error": str(e)}

@app.get("/providers")
async def search_providers(
  drg: str,
  zip: str,
  radius_km: float = 25.0,
):    
  return {"message": "Providers search endpoint"}

@app.post("/ask")
async def ask_question(question: str):
  return {"message": "AI assistant endpoint"}