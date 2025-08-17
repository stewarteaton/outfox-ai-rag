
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
  -d '{"question": "What hospitals offer heart surgery near 10001?"}'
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
head -5 data/cms_data.csv
```

**OpenAI API errors:**
- Verify API key in `.env` file
- Check API key permissions and billing status

## Performance Considerations

- **Database Indexes**: Optimized for ZIP code and DRG searches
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