# Healthcare Cost Navigator (MVP)

A web service that enables patients to search for hospitals offering MS-DRG procedures, view estimated prices & quality ratings, and interact with an AI assistant for natural language queries.

## Features

- **Hospital Search**: Find hospitals by MS-DRG procedure, ZIP code, and radius with precise geographic coordinates
- **Cost Comparison**: View estimated prices sorted by cost for specific procedures
- **Quality Ratings**: See DRG-specific quality ratings (1-10 scale) for each provider-procedure combination
- **AI Assistant**: Natural language interface for healthcare cost and quality queries
- **Data Source**: Uses real CMS (Centers for Medicare & Medicaid Services) data
- **Normalized Schema**: Efficient database design for fast searches and accurate pricing

## Architecture

- **Backend**: FastAPI with async SQLAlchemy 2.0
- **Database**: PostgreSQL with async driver and proper normalization
- **AI Integration**: OpenAI API for natural language processing
- **Containerization**: Docker Compose for easy deployment
- **Database Migrations**: Alembic for schema management

## Database Schema

### Recent Updates

The schema has been enhanced with:

- **Quality Ratings**: Added `quality_rating` field to ProviderProcedure table for DRG-specific quality metrics
- **Geographic Coordinates**: Added `latitude` and `longitude` fields to Providers table for precise radius searches
- **Enhanced Indexing**: New indexes for quality ratings and spatial coordinates

### Normalized Design

The database uses a properly normalized schema to efficiently handle the many-to-many relationship between hospitals and procedures:

#### 1. **Providers Table** (Hospitals)

- `provider_id`: Unique CMS provider identifier
- `provider_name`: Hospital name
- `provider_city/state/zip_code`: Location information
- `latitude/longitude`: Geographic coordinates for precise radius searches
- **Indexes**: ZIP code, state, and coordinates for fast geographic searches

#### 2. **DRGs Table** (Procedures)

- `drg_code`: MS-DRG procedure code (e.g., "470" for knee replacement)
- `drg_description`: Human-readable procedure description
- **Indexes**: DRG code and description for fast procedure searches

#### 3. **ProviderProcedure Table** (Pricing Data)

- `provider_id`: Foreign key to providers
- `drg_code`: Foreign key to DRGs
- `total_discharges`: Number of procedures performed
- `average_covered_charges`: Estimated cost
- `average_total_payments`: Actual payments
- `average_medicare_payments`: Medicare reimbursement
- `quality_rating`: DRG-specific quality rating (1-10 scale)
- **Unique Constraint**: One record per provider-DRG combination
- **Indexes**: Charges, payments, and quality rating for cost and quality-based sorting

#### 4. **ProviderRating Table** (Quality Metrics)

- `provider_id`: Foreign key to providers
- `rating`: Quality rating (1-10 scale)
- **Indexes**: Rating for quality-based sorting

### Benefits of This Design

- **Eliminates Data Duplication**: Each provider-DRG combination has one pricing record
- **Fast Searches**: Proper indexing for ZIP code, DRG, cost, and quality queries
- **Precise Location Search**: Latitude/longitude coordinates enable accurate radius-based searches
- **Quality Integration**: DRG-specific quality ratings for better decision making
- **Data Integrity**: Foreign key constraints prevent orphaned records
- **Scalability**: Easy to add new procedures or providers without affecting existing data

## Quick Start

### Prerequisites

- Docker Desktop installed and running
- OpenAI API key

### 1. Clone and Setup

```bash
git clone <your-repo-url>
cd outfox-mvp
```

### 2. Environment Configuration

Create a `.env` file in the root directory:

```bash
OPENAI_API_KEY=your_openai_api_key_here
DATABASE_URL=postgresql+asyncpg://postgres:password@db:5432/healthcare_navigator
POSTGRES_DB=healthcare_navigator
POSTGRES_USER=postgres
POSTGRES_PASSWORD=password
```

**Get your OpenAI API key from**: [https://platform.openai.com/api-keys](https://platform.openai.com/api-keys)

### 3. Download CMS Data

Download the sample CMS data and place it in the `data/` directory:

```bash
mkdir -p data
# Download from: https://catalog.data.gov/dataset/medicare-inpatient-hospitals-by-provider-and-service-9af02/resource/e51cf14c-615a-4efe-ba6b-3a3ef15dcfb0
# Place the CSV file in data/sample_prices_ny.csv
```

### 4. Start the Application

```bash
# Build and start all services
docker compose up --build -d

# Check if services are running
docker compose ps
```

### 5. Setup Database Schema

```bash
# Create initial migration
docker compose exec app alembic revision --autogenerate -m "Initial schema with normalized design"

# Apply migrations
docker compose exec app alembic upgrade head

# Verify tables were created
docker compose exec db psql -U postgres -d healthcare_navigator -c "\dt"
```

### 6. Load Sample Data

```bash
# Run the ETL script to populate the database
docker compose exec app python scripts/etl.py
```

### 7. Access the API

- **API Documentation**: http://localhost:8000/docs
- **Health Check**: http://localhost:8000/health
- **Base URL**: http://localhost:8000

## API Endpoints

### GET /providers

Search for hospitals by DRG, ZIP code, and radius.

**Parameters:**

- `drg` (string): MS-DRG code or description
- `zip` (string): ZIP code for location search
- `radius_km` (integer): Search radius in kilometers

**Example:**

```bash
curl "http://localhost:8000/providers?drg=470&zip=10001&radius_km=40"
```

**Response:**

```json
[
  {
    "provider_id": "330393",
    "provider_name": "Mount Sinai Hospital",
    "provider_city": "New York",
    "provider_state": "NY",
    "provider_zip_code": "10029",
    "ms_drg_definition": "Major Joint Replacement",
    "average_covered_charges": 45000.0,
    "average_total_payments": 38000.0,
    "quality_rating": 8.5
  }
]
```

### POST /ask

Natural language interface for healthcare queries.

**Request Body:**

```json
{
  "question": "Who has the best ratings for heart failure near 10032?"
}
```

**Example:**

```bash
curl -X POST "http://localhost:8000/ask" \
  -H "Content-Type: application/json" \
  -d '{"question": "What is the cheapest hospital for knee replacement near 10001?"}'
```

**Response:**

```json
{
  "answer": "Based on the data, Mount Sinai Hospital offers knee replacement (DRG 470) at $45,000, which is the most affordable option within 25 miles of 10001. They also have a rating of 8.5/10.",
  "data_source": "CMS Medicare data and provider ratings"
}
```

## Sample AI Assistant Prompts

The AI assistant can answer various healthcare cost and quality questions:

1. **"What's the cheapest hospital for knee replacement near me?"**
2. **"Which hospitals have the best ratings for surgery?"**
3. **"Who is cheapest for DRG 470 within 25 miles of 10001?"**
4. **"What are the quality ratings for hospitals in New York?"**
5. **"Which providers offer the best value for cardiac procedures?"**

## ETL Process

### Data Flow

1. **CMS CSV Import**: Reads raw Medicare data with proper encoding handling
2. **Data Cleaning**: Normalizes column names, handles missing values, converts data types
3. **Schema Creation**: Creates normalized tables with proper relationships
4. **Data Loading**: Populates tables in correct order (DRGs → Providers → Procedures → Ratings)
5. **Validation**: Ensures data integrity and completeness

### Data Quality Features

- **Encoding Detection**: Automatically detects and handles various CSV encodings
- **Data Type Conversion**: Ensures proper types for database storage
- **Duplicate Removal**: Eliminates duplicate provider-DRG combinations
- **Missing Value Handling**: Provides sensible defaults for incomplete data

## Development

### Project Structure

```
outfox-mvp/
├── app
```

### Local Development

```bash
# Start only the database
docker compose up db -d

# Run the app locally
pip install -r requirements.txt
uvicorn app.main:app --reload
```

### Database Operations

```bash
# View logs
docker compose logs app

# Access database directly
docker compose exec db psql -U postgres -d healthcare_navigator

# Reset database
docker compose down -v
docker compose up -d
```

## Testing

### Manual Testing

```bash
# Test database connection
curl http://localhost:8000/test-db

# Test providers endpoint
curl "http://localhost:8000/providers?drg=470&zip=10001&radius_km=40"

# Test AI assistant
curl -X POST "http://localhost:8000/ask" \
  -H "Content-Type: application/json" \
  -d '{"question": "What hospitals offer heart failure near 10001?"}'
```

### End-to-End Testing

1. Start the application
2. Load sample data
3. Test search functionality
4. Test AI assistant with various prompts
5. Verify data accuracy and response quality

## Troubleshooting

### Common Issues

**Container won't start:**

```bash
docker compose logs app
docker compose down
docker compose up --build -d
```

**Database connection errors:**

```bash
docker compose ps  # Check if db service is running
docker compose logs db
```

**ETL script fails:**

```bash
# Check if CMS data file exists
ls -la data/
# Verify file format
head -5 data/sample_prices_ny.csv
```

**OpenAI API errors:**

- Verify API key in `.env` file
- Check API key permissions and billing status

## Performance Considerations

- **Database Indexes**: Optimized for ZIP code, DRG, cost, quality, and coordinate searches
- **Spatial Indexing**: Efficient radius-based geographic searches using latitude/longitude
- **Async Operations**: Non-blocking database queries
- **Connection Pooling**: Efficient database connection management
- **Caching**: Consider Redis for frequently accessed data

## Security Notes

- **Environment Variables**: Sensitive data stored in `.env` (not committed to git)
- **Database Access**: Containerized database with limited external access
- **API Rate Limiting**: Consider implementing for production use

## Deployment

### Production Considerations

- Use proper secrets management
- Implement HTTPS/TLS
- Add authentication and authorization
- Set up monitoring and logging
- Use production-grade database
- Implement rate limiting

### Docker Production

```bash
# Build production image
docker build -t healthcare-navigator:prod .

# Run with production environment
docker run -p 8000:8000 --env-file .env.prod healthcare-navigator:prod
```

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Add tests if applicable
5. Submit a pull request

## License

[Your License Here]

## Support

For issues and questions:

1. Check the troubleshooting section
2. Review Docker and FastAPI logs
3. Open an issue in the repository

---

**Note**: This is an MVP (Minimum Viable Product) for demonstration purposes. For production healthcare applications, additional security, compliance, and validation measures would be required.
