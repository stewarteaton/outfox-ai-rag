# Healthcare Cost Navigator (MVP)

A web service that enables patients to search for hospitals offering MS-DRG procedures, view estimated prices & quality ratings, and interact with an AI assistant for natural language queries.

## Features

- **Hospital Search**: Find hospitals by MS-DRG procedure, ZIP code, and radius with precise geographic coordinates
- **Cost Comparison**: View estimated prices sorted by cost for specific procedures
- **Quality Ratings**: See DRG-specific quality ratings (1-10 scale) for each provider-procedure combination
- **AI Assistant**: Natural language interface that converts questions to SQL queries
- **Geographic Search**: Precise radius-based searches using latitude/longitude coordinates
- **Data Source**: Uses real CMS (Centers for Medicare & Medicaid Services) data
- **Normalized Schema**: Efficient database design for fast searches and accurate pricing
- **Real-time Queries**: Dynamic SQL generation and execution for complex healthcare questions

## Architecture

- **Backend**: FastAPI with async SQLAlchemy 2.0
- **Database**: PostgreSQL with async driver and proper normalization
- **AI Integration**: OpenAI API for natural language processing
- **Containerization**: Docker Compose for easy deployment
- **Database Migrations**: Alembic for schema management

## Architecture Decisions & Trade-offs

### Database Design Choices

**Normalized Schema vs. Denormalized**

- **Choice**: Fully normalized 3NF design
- **Trade-off**: More complex queries but eliminates data duplication
- **Benefit**: Data integrity, easier updates, smaller storage footprint
- **Cost**: Requires JOINs for most queries

**Quality Rating Storage**

- **Choice**: Store quality ratings in both `provider_procedures` (procedure-specific) and `provider_ratings` (overall provider)
- **Trade-off**: Some data redundancy but enables flexible querying
- **Benefit**: Can search by procedure quality or overall provider quality
- **Cost**: Slightly more complex data model

### API Design Decisions

**RESTful vs. GraphQL**

- **Choice**: RESTful API with specific endpoints
- **Trade-off**: Less flexible than GraphQL but simpler to implement and cache
- **Benefit**: Easy to understand, good caching, simple client integration
- **Cost**: Multiple API calls for complex data requirements

**Async vs. Synchronous**

- **Choice**: Fully async backend with async database operations
- **Trade-off**: More complex error handling but better scalability
- **Benefit**: Higher throughput, better resource utilization
- **Cost**: More complex debugging and testing

### AI Integration Trade-offs

**OpenAI GPT-4 vs. Local Models**

- **Choice**: OpenAI GPT-4 for SQL generation
- **Trade-off**: Dependency on external service vs. local control
- **Benefit**: High accuracy, no model training required
- **Cost**: API costs, network latency, potential rate limits

**Template-based vs. Free-form Generation**

- **Choice**: Hybrid approach with strict rules and fallback templates
- **Trade-off**: Less creative but more reliable
- **Benefit**: Consistent query structure, better error handling
- **Cost**: May miss edge cases, requires template maintenance

### Performance Considerations

**Database Indexing Strategy**

- **Choice**: Comprehensive indexing on search fields
- **Trade-off**: Slower writes but much faster reads
- **Benefit**: Sub-second response times for complex queries
- **Cost**: Increased storage, slower INSERT/UPDATE operations

**Caching Strategy**

- **Choice**: No caching implemented in MVP
- **Trade-off**: Simpler implementation but slower repeated queries
- **Benefit**: Always fresh data, no cache invalidation complexity
- **Cost**: Higher database load, slower response times

### Security & Compliance

**Data Exposure**

- **Choice**: Expose all CMS data through API
- **Trade-off**: Transparency vs. potential privacy concerns
- **Benefit**: Full data access for users
- **Cost**: Need to ensure no PII is exposed

**Authentication**

- **Choice**: No authentication in MVP
- **Trade-off**: Simplicity vs. security
- **Benefit**: Easy to test and integrate
- **Cost**: No access control, potential abuse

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

### 4. Docker Compose Setup

```bash
# Build and start all services
docker compose up --build -d

# Check if services are running
docker compose ps

# View logs if needed
docker compose logs app
docker compose logs db
```

### 5. Database Schema Setup

```bash
# Apply all migrations (including quality_rating and coordinates)
docker compose exec app alembic upgrade head

# Verify tables were created
docker compose exec db psql -U postgres -d healthcare_navigator -c "\dt"

# Check table structure
docker compose exec db psql -U postgres -d healthcare_navigator -c "\d provider_procedures"
docker compose exec db psql -U postgres -d healthcare_navigator -c "\d providers"
```

### 6. Database Seeding

```bash
# Run the ETL script to populate the database
docker compose exec app python scripts/etl.py

# Verify data was loaded
docker compose exec db psql -U postgres -d healthcare_navigator -c "SELECT COUNT(*) FROM providers;"
docker compose exec db psql -U postgres -d healthcare_navigator -c "SELECT COUNT(*) FROM provider_procedures;"
docker compose exec db psql -U postgres -d healthcare_navigator -c "SELECT COUNT(*) FROM drgs;"
```

### 7. Access the API

- **API Documentation**: http://localhost:8000/docs
- **Health Check**: http://localhost:8000/health
- **Base URL**: http://localhost:8000

## API Endpoints & Sample cURL Commands

### GET /providers

Search for hospitals by DRG, ZIP code, and radius.

**Parameters:**

- `drg` (string): MS-DRG code or description
- `zip` (string): ZIP code for location search
- `radius_km` (integer): Search radius in kilometers

**Sample cURL Commands:**

```bash
# Search for knee replacement procedures near NYC
curl "http://localhost:8000/providers?drg=470&zip=10001&radius_km=40"

# Search for heart procedures by description
curl "http://localhost:8000/providers?drg=heart%20failure&zip=10001&radius_km=25"

# Search for specific DRG code
curl "http://localhost:8000/providers?drg=291&zip=10001&radius_km=30"

# Search without location constraints
curl "http://localhost:8000/providers?drg=knee%20replacement"

# Search with larger radius
curl "http://localhost:8000/providers?drg=470&zip=10001&radius_km=100"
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
    "drg_code": "470",
    "drg_description": "Major Joint Replacement",
    "average_covered_charges": 45000.0,
    "average_total_payments": 38000.0,
    "quality_rating": 8.5,
    "provider_rating": 8.2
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

**Sample cURL Commands:**

```bash
# Find cheapest knee replacement
curl -X POST "http://localhost:8000/ask" \
  -H "Content-Type: application/json" \
  -d '{"question": "What is the cheapest hospital for knee replacement near 10001?"}'

# Find best rated providers for heart procedures
curl -X POST "http://localhost:8000/ask" \
  -H "Content-Type: application/json" \
  -d '{"question": "Which hospitals have the best ratings for heart procedures near 10001?"}'

# Search by DRG code
curl -X POST "http://localhost:8000/ask" \
  -H "Content-Type: application/json" \
  -d '{"question": "Who offers DRG 470 within 25 miles of 10001?"}'

# Find most expensive options
curl -X POST "http://localhost:8000/ask" \
  -H "Content-Type: application/json" \
  -d '{"question": "What are the most expensive hospitals for hip replacement?"}'

# Quality-focused search
curl -X POST "http://localhost:8000/ask" \
  -H "Content-Type: application/json" \
  -d '{"question": "Show me hospitals with the highest quality ratings for respiratory infections"}'
```

**Response:**

```json
{
  "answer": "Based on the data, Mount Sinai Hospital offers knee replacement (DRG 470) at $45,000, which is the most affordable option within 25 miles of 10001. They also have a quality rating of 8.5/10.",
  "sql_query": "WITH distance_calc AS (SELECT p.provider_id, p.provider_name...",
  "providers": [...],
  "total_count": 15,
  "confidence": 0.95,
  "explanation": "SQL query generated successfully",
  "is_out_of_scope": false
}
```

### GET /health

Health check endpoint.

```bash
curl "http://localhost:8000/health"
```

### GET /test-db

Test database connection.

```bash
curl "http://localhost:8000/test-db"
```

## AI Assistant Example Prompts

The AI assistant can answer various healthcare cost and quality questions using natural language. Here are 10+ example prompts:

### Cost-Focused Queries

1. **"What's the cheapest hospital for knee replacement near me?"**
2. **"Who has the lowest cost for hip replacement within 50 miles of 10001?"**
3. **"Show me the most affordable options for heart procedures near NYC"**
4. **"What are the cheapest hospitals for DRG 470?"**
5. **"Find the lowest cost providers for appendectomy near 10032"**

### Quality-Focused Queries

6. **"Which hospitals have the best ratings for diabetes?"**
7. **"Show me providers with the highest quality ratings for cardiac procedures"**
8. **"Who has the best performance for knee replacement near me?"**
9. **"Find hospitals with top ratings for heart failure treatment"**
10. **"Which providers offer the best quality for DRG 291?"**

### Location-Based Queries

11. **"Who is cheapest for DRG 470 within 25 miles of 10001?"**
12. **"Find heart procedures within 30 miles of New York"**
13. **"Show me knee replacement options near Brooklyn"**
14. **"What hospitals offer hip replacement within 40 miles of 10001?"**

### Combined Queries

15. **"What are the quality ratings for hospitals in New York?"**
16. **"Which providers offer the best value for cardiac procedures?"**
17. **"Find the best rated and most affordable knee replacement near me"**
18. **"Show me hospitals with good ratings and reasonable prices for heart procedures"**

### Specific Medical Procedures

19. **"Who performs the most hip replacements near 10001?"**
20. **"Find providers for sepsis treatment with good ratings"**
21. **"Show me pneumonia treatment options near NYC"**
22. **"Which hospitals specialize in stroke treatment?"**

The AI assistant understands medical terminology, DRG codes, location references, and can combine multiple criteria to find the best matches for your healthcare needs.

## AI Service: NLP to SQL Conversion

The AI service (`app/services/ai_service.py`) converts natural language questions into executable SQL queries using OpenAI's GPT-4 model. Here's how it works:

### How It Works

1. **Question Processing**: Takes natural language questions like "What's the cheapest knee replacement near me?"
2. **OpenAI Integration**: Uses GPT-4 to generate PostgreSQL queries with specific templates and rules
3. **Query Validation**: Cleans and validates the generated SQL before execution
4. **Database Execution**: Runs the query against the healthcare database
5. **Natural Language Response**: Converts results back to human-readable answers

### Key Features

- **Smart Text Search**: Uses `ILIKE` with wildcards for fuzzy procedure matching
- **Distance Calculations**: Implements haversine formula for geographic radius searches
- **Quality Integration**: Combines procedure-specific and provider ratings
- **Fallback Queries**: Generates backup SQL when AI generation fails
- **Error Handling**: Robust error handling for malformed queries

### SQL Generation Rules

The AI service follows strict rules to generate valid queries:

- **Text Search**: Always uses `ILIKE '%term%'` for procedure descriptions
- **Distance Queries**: Uses CTEs (Common Table Expressions) to avoid HAVING clause issues
- **Joins**: Properly connects providers, procedures, DRGs, and ratings tables
- **Sorting**: Applies appropriate ORDER BY clauses based on question intent
- **Limits**: Restricts results to 20 providers for performance

### Example Conversion

**Input**: "What's the cheapest knee replacement near 10001?"

**Generated SQL**:

```sql
WITH distance_calc AS (
    SELECT p.provider_id, p.provider_name, p.provider_city, p.provider_state,
           p.provider_zip_code, p.latitude, p.longitude, pp.drg_code,
           pp.total_discharges, pp.average_covered_charges, pp.average_total_payments,
           pp.average_medicare_payments, pp.quality_rating, d.drg_description,
           pr.rating as provider_rating,
           (3959 * acos(cos(radians(40.7128)) * cos(radians(p.latitude)) *
            cos(radians(p.longitude) - radians(-74.0060)) +
            sin(radians(40.7128)) * sin(radians(p.latitude)))) AS distance
    FROM providers p
    JOIN provider_procedures pp ON p.provider_id = pp.provider_id
    JOIN drgs d ON pp.drg_code = d.drg_code
    LEFT JOIN provider_ratings pr ON p.provider_id = pr.provider_id
    WHERE d.drg_description ILIKE '%knee%replacement%'
      AND p.latitude IS NOT NULL AND p.longitude IS NOT NULL
)
SELECT * FROM distance_calc
WHERE distance < 50
ORDER BY average_covered_charges ASC
LIMIT 20;
```

### Confidence Scoring

The service calculates confidence scores based on:

- Query complexity and structure
- Proper use of text search patterns
- Distance query implementation
- Presence of required SQL elements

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

## Demo & Testing

### Live Demo

**Demo Recording**: [Link to recorded demo showing /providers and /ask endpoints working]

> **Note**: To create a demo recording, you can use tools like:
>
> - **Screen recording**: OBS Studio, QuickTime (Mac), or built-in Windows Game Bar
> - **GIF creation**: ScreenToGif, LICEcap, or online tools
> - **Video editing**: DaVinci Resolve (free), iMovie, or online editors
>
> **Recommended demo flow**:
>
> 1. Show the `/providers` endpoint with different search parameters
> 2. Demonstrate the `/ask` endpoint with natural language questions
> 3. Highlight the SQL generation and execution process
> 4. Show quality ratings and cost comparisons in action

The demo showcases:

- Natural language queries being converted to SQL
- Real-time database searches with geographic filtering
- Quality ratings and cost comparisons
- AI-generated responses with confidence scoring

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

### Interactive Testing

Visit the API documentation at http://localhost:8000/docs to:

- Test endpoints interactively
- See request/response schemas
- Experiment with different parameters
- View example responses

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
