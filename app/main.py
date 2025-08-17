from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from app.database import create_tables
from app.api.providers import router as providers_router
import logging

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Healthcare Cost Navigator", 
    version="1.0.0",
    description="A web service for searching hospitals by procedure, location, and cost"
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount static files
app.mount("/static", StaticFiles(directory="app/static"), name="static")

@app.on_event("startup")
async def startup_event():
    """Initialize application on startup"""
    logger.info("Starting Healthcare Cost Navigator...")
    await create_tables()
    logger.info("Application startup complete")

@app.get("/")
async def root():
    """Serve the HTML interface"""
    return FileResponse("app/static/index.html")

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "healthy"}

# Include API routers
app.include_router(providers_router)
logger.info("Providers router included successfully")

# Add a catch-all for undefined routes
@app.get("/{path:path}")
async def catch_all(path: str):
    """Catch-all for undefined routes"""
    from fastapi import HTTPException
    raise HTTPException(status_code=404, detail=f"Endpoint /{path} not found")