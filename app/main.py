from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from app.database import create_tables
from app.api.providers import router as providers_router
from app.api.ask import router as ask_router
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

@app.get("/db-status")
async def db_status():
    """Check database connection and table status"""
    from sqlalchemy import text
    from app.database import get_db
    
    try:
        async for db in get_db():
            # Check if tables exist
            result = await db.execute(text("""
                SELECT table_name 
                FROM information_schema.tables 
                WHERE table_schema = 'public' 
                AND table_name IN ('providers', 'provider_procedures', 'drgs', 'provider_ratings')
                ORDER BY table_name
            """))
            tables = [row[0] for row in result.fetchall()]
            
            # Check if providers table has data
            if 'providers' in tables:
                result = await db.execute(text("SELECT COUNT(*) FROM providers"))
                provider_count = result.scalar()
                
                result = await db.execute(text("SELECT COUNT(*) FROM providers WHERE latitude IS NOT NULL AND longitude IS NOT NULL"))
                coord_count = result.scalar()
                
                return {
                    "status": "healthy",
                    "tables": tables,
                    "provider_count": provider_count,
                    "providers_with_coordinates": coord_count
                }
            else:
                return {
                    "status": "healthy",
                    "tables": tables,
                    "error": "providers table not found"
                }
    except Exception as e:
        return {
            "status": "error",
            "error": str(e)
        }

# Include API routers
app.include_router(providers_router)
app.include_router(ask_router)
logger.info("Providers and Ask routers included successfully")

# Add a catch-all for undefined routes
@app.get("/{path:path}")
async def catch_all(path: str):
    """Catch-all for undefined routes"""
    from fastapi import HTTPException
    raise HTTPException(status_code=404, detail=f"Endpoint /{path} not found")