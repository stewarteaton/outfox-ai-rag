from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="Healthcare Cost Navigator", version="1.0.0")

# Add CORS middleware
app.add_middleware(
  CORSMiddleware,
  allow_origins=["*"],
  allow_credentials=True,
  allow_methods=["*"],
  allow_headers=["*"],
)

@app.get("/")
async def root():
  return {"message": "Healthcare Cost Navigator API"}

@app.get("/health")
async def health_check():
  return {"status": "healthy"}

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