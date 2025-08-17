import os
import logging
from typing import Dict, Any, Optional, Tuple
from openai import OpenAI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

class AIService:
    def __init__(self, db: AsyncSession):
        self.db = db
        # Initialize OpenAI client with proper configuration
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise ValueError("OPENAI_API_KEY environment variable is required")
        
        self.client = OpenAI(
            api_key=api_key,
            # Remove any problematic arguments that might cause issues
        )
        
        # Database schema information for context
        self.schema_context = """
        Database Schema:
        - providers: provider_id, provider_name, provider_city, provider_state, provider_zip_code, latitude, longitude
        - provider_procedures: provider_id, drg_code, total_discharges, average_covered_charges, average_total_payments, average_medicare_payments, quality_rating
        - drgs: drg_code, drg_description
        - provider_ratings: provider_id, rating (1-10 scale)
        
        Key relationships:
        - providers.provider_id = provider_procedures.provider_id
        - provider_procedures.drg_code = drgs.drg_code
        - providers.provider_id = provider_ratings.provider_id
        
        Notes:
        - average_covered_charges: estimated cost
        - average_total_payments: actual payments
        - quality_rating: procedure-specific rating (1-10)
        - rating: overall provider rating (1-10)
        - latitude/longitude available for distance calculations
        
        IMPORTANT TEXT SEARCH RULES:
        - ALWAYS use ILIKE with wildcards for text searches: WHERE drg_description ILIKE '%knee%replacement%'
        - For procedure descriptions, use: WHERE drg_description ILIKE '%search_term%'
        - For partial matches, use: WHERE drg_description ILIKE '%knee%' OR drg_description ILIKE '%replacement%'
        - For DRG codes, use exact match: WHERE drg_code = '470'
        - For location searches, use: WHERE provider_city ILIKE '%new%york%'
        """
    
    async def process_question(self, question: str, user_location: Optional[str] = None) -> Dict[str, Any]:
        """
        Process a natural language question and return a structured response.
        """
        try:
            logger.info(f"Processing question: {question[:100]}...")
            
            # Generate SQL query using OpenAI
            sql_query, confidence, explanation = await self._generate_sql(question, user_location)
            
            if not sql_query:
                logger.warning("No SQL query generated")
                return {
                    "answer": "I couldn't understand your question. Please try rephrasing it.",
                    "confidence": confidence,
                    "explanation": explanation,
                    "is_out_of_scope": True
                }
            
            logger.info(f"Generated SQL query: {sql_query[:100]}...")
            
            # Execute the SQL query
            providers, total_count = await self._execute_query(sql_query)
            
            logger.info(f"Query executed, found {total_count} providers")
            
            # Generate natural language answer
            answer = await self._generate_answer(question, providers, sql_query)
            
            # Final validation of the response data
            try:
                # Test JSON serialization to catch any remaining issues
                import json
                test_data = {
                    "answer": answer,
                    "sql_query": sql_query,
                    "providers": providers,
                    "total_count": total_count,
                    "confidence": confidence,
                    "explanation": explanation,
                    "is_out_of_scope": False
                }
                json.dumps(test_data)  # This will raise an error if there are JSON serialization issues
                
                return test_data
                
            except (ValueError, TypeError) as e:
                logger.error(f"JSON serialization error in response: {e}")
                # Return a safe response without problematic data
                return {
                    "answer": "I found some results but encountered an issue formatting them. Please try rephrasing your question.",
                    "sql_query": sql_query,
                    "providers": [],  # Empty list to avoid issues
                    "total_count": 0,
                    "confidence": confidence,
                    "explanation": "Data formatting error occurred",
                    "is_out_of_scope": False
                }
            
        except Exception as e:
            logger.error(f"Error processing question: {e}", exc_info=True)
            return {
                "answer": "I encountered an error while processing your question. Please try again.",
                "confidence": 0.0,
                "explanation": f"Error: {str(e)}",
                "is_out_of_scope": True
            }
    
    async def _generate_sql(self, question: str, user_location: Optional[str] = None) -> Tuple[Optional[str], float, str]:
        """
        Use OpenAI to convert natural language question to SQL query.
        """
        try:
            # Prepare the prompt
            prompt = f"""
            You are a SQL expert for a healthcare cost database. Convert the following question to a SQL query.
            
            {self.schema_context}
            
            Question: {question}
            User Location: {user_location if user_location else 'Not specified'}
            
            CRITICAL RULES:
            1. Only return valid PostgreSQL SQL, no explanations
            2. Use proper JOINs to connect tables
            3. For location-based queries, use the haversine formula for distance calculations
            4. For "near me" queries, use the user_location as the reference point
            5. Always include ORDER BY for meaningful results
            6. Limit results to top 20 providers
            7. Handle NULL values appropriately
            8. Use proper aggregation functions when needed
            
            TEXT SEARCH RULES (MOST IMPORTANT):
            - ALWAYS use ILIKE with wildcards for text searches: WHERE drg_description ILIKE '%knee%replacement%'
            - NEVER use exact text matching: WHERE drg_description = 'Knee Replacement' (WRONG!)
            - For procedure descriptions, use: WHERE drg_description ILIKE '%search_term%'
            - For partial matches, use: WHERE drg_description ILIKE '%knee%' OR drg_description ILIKE '%replacement%'
            - For DRG codes, use exact match: WHERE drg_code = '470'
            - For location searches, use: WHERE provider_city ILIKE '%new%york%'
            
            COLUMN SELECTION RULES:
            - ALWAYS select ALL required columns listed above
            - Use LEFT JOIN for provider_ratings to handle providers without ratings
            - Alias provider_ratings.rating as provider_rating for clarity
            - Include all payment fields: average_covered_charges, average_total_payments, average_medicare_payments
            
            Common query patterns:
            - Cost queries: ORDER BY average_covered_charges ASC
            - Quality queries: ORDER BY quality_rating DESC, rating DESC
            - Distance queries: ORDER BY distance_km ASC
            
            EXAMPLE QUERIES:
            - For "knee replacement": WHERE drg_description ILIKE '%knee%replacement%' OR drg_description ILIKE '%knee%' OR drg_description ILIKE '%replacement%'
            - For "heart surgery": WHERE drg_description ILIKE '%heart%surgery%' OR drg_description ILIKE '%cardiac%' OR drg_description ILIKE '%heart%'
            - For "cheapest": ORDER BY average_covered_charges ASC
            - For "best quality": ORDER BY quality_rating DESC NULLS LAST, rating DESC NULLS LAST
            
            REQUIRED COLUMNS (ALWAYS SELECT THESE):
            - providers: provider_id, provider_name, provider_city, provider_state, provider_zip_code, latitude, longitude
            - provider_procedures: drg_code, total_discharges, average_covered_charges, average_total_payments, average_medicare_payments, quality_rating
            - drgs: drg_description
            - provider_ratings: rating (aliased as provider_rating)
            
            COMPLETE QUERY EXAMPLE:
            SELECT 
                p.provider_id, p.provider_name, p.provider_city, p.provider_state, p.provider_zip_code, 
                p.latitude, p.longitude, pp.drg_code, pp.total_discharges, pp.average_covered_charges,
                pp.average_total_payments, pp.average_medicare_payments, pp.quality_rating,
                d.drg_description, pr.rating as provider_rating
            FROM providers p
            JOIN provider_procedures pp ON p.provider_id = pp.provider_id
            JOIN drgs d ON pp.drg_code = d.drg_code
            LEFT JOIN provider_ratings pr ON p.provider_id = pr.provider_id
            WHERE d.drg_description ILIKE '%knee%replacement%'
            ORDER BY pp.average_covered_charges ASC
            LIMIT 20;
            
            SQL Query:
            """
            
            response = self.client.chat.completions.create(
                model="gpt-4",
                messages=[
                    {"role": "system", "content": "You are a SQL expert. Return only valid SQL queries, no explanations."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.1,
                max_tokens=500
            )
            
            sql_query = response.choices[0].message.content.strip()
            
            # Basic validation - ensure it's a SELECT query
            if not sql_query.upper().startswith("SELECT"):
                return None, 0.3, "Generated query is not a SELECT statement"
            
            # Check confidence based on query complexity and keywords
            confidence = self._calculate_confidence(question, sql_query)
            
            return sql_query, confidence, "SQL query generated successfully"
            
        except Exception as e:
            logger.error(f"Error generating SQL: {e}", exc_info=True)
            return None, 0.0, f"Failed to generate SQL: {str(e)}"
    
    def _calculate_confidence(self, question: str, sql_query: str) -> float:
        """
        Calculate confidence score based on question complexity and SQL quality.
        """
        confidence = 0.7  # Base confidence
        
        # Boost confidence for clear cost/quality queries
        cost_keywords = ["cheapest", "lowest cost", "most expensive", "cost", "price", "affordable"]
        quality_keywords = ["best", "highest rating", "quality", "rating", "performance"]
        location_keywords = ["near", "within", "miles", "km", "distance"]
        
        if any(keyword in question.lower() for keyword in cost_keywords):
            confidence += 0.1
        if any(keyword in question.lower() for keyword in quality_keywords):
            confidence += 0.1
        if any(keyword in question.lower() for keyword in location_keywords):
            confidence += 0.1
        
        # Boost confidence for specific DRG codes
        if any(char.isdigit() for char in question):
            confidence += 0.1
        
        # Boost confidence for proper text search patterns
        if "ILIKE" in sql_query.upper() and "%" in sql_query:
            confidence += 0.15  # Bonus for using proper fuzzy search
            # Extra bonus for multiple ILIKE conditions (better fuzzy search)
            if sql_query.upper().count("ILIKE") > 1:
                confidence += 0.1  # Bonus for comprehensive fuzzy search
        elif "ILIKE" in sql_query.upper():
            confidence += 0.1   # Good for using ILIKE
        

        
        # Reduce confidence for exact text matching (which is wrong)
        # Only penalize if it's actually using = with drg_description and quotes
        if "=" in sql_query and "drg_description" in sql_query and "'" in sql_query:
            # Check if it's actually exact matching, not just part of a larger query
            # Look for patterns like "drg_description = 'some text'"
            import re
            exact_match_pattern = r"drg_description\s*=\s*'[^']*'"
            if re.search(exact_match_pattern, sql_query):
                confidence -= 0.2  # Penalty for exact text matching
        
        # Reduce confidence for complex queries
        if "JOIN" in sql_query.upper() and sql_query.upper().count("JOIN") > 2:
            confidence -= 0.1
        
        return min(confidence, 1.0)
    

    
    async def _execute_query(self, sql_query: str) -> Tuple[list, int]:
        """
        Execute the generated SQL query and return results.
        """
        try:
            # Execute the query
            result = await self.db.execute(text(sql_query))
            # In SQLAlchemy 2.0+, fetchall() returns the actual rows
            rows = result.fetchall()
            
            # Convert rows to provider response format
            providers = []
            for row in rows:
                # Handle different column structures based on the query
                provider_data = self._row_to_provider_dict(row)
                if provider_data:
                    providers.append(provider_data)
            
            return providers, len(providers)
            
        except Exception as e:
            logger.error(f"Error executing SQL query: {e}", exc_info=True)
            logger.error(f"SQL Query: {sql_query}")
            raise e
    
    def _row_to_provider_dict(self, row) -> Optional[Dict[str, Any]]:
        """
        Convert a database row to a provider dictionary.
        """
        try:
            # Get column names
            columns = row._mapping.keys()
            
            # Create a mapping of available data
            data = {}
            for col in columns:
                data[col] = getattr(row, col)
            
            # Helper function to safely convert numeric values
            def safe_float(value, default=0.0):
                """Safely convert value to float, handling None, NaN, and inf values."""
                if value is None:
                    return default
                try:
                    float_val = float(value)
                    # Check for NaN or inf values
                    if float_val != float_val or float_val == float('inf') or float_val == float('-inf'):
                        return default
                    return float_val
                except (ValueError, TypeError):
                    return default
            
            # Helper function to safely convert integer values
            def safe_int(value, default=0):
                """Safely convert value to integer, handling None and invalid values."""
                if value is None:
                    return default
                try:
                    int_val = int(value)
                    return int_val
                except (ValueError, TypeError):
                    return default
            
            # Map to provider response format with safe conversions
            provider_dict = {
                "provider_id": str(data.get("provider_id", "")),
                "provider_name": str(data.get("provider_name", "")),
                "provider_city": str(data.get("provider_city", "")),
                "provider_state": str(data.get("provider_state", "")),
                "provider_zip_code": str(data.get("provider_zip_code", "")),
                "latitude": safe_float(data.get("latitude"), None),  # Keep as None if not available
                "longitude": safe_float(data.get("longitude"), None),  # Keep as None if not available
                "drg_code": str(data.get("drg_code", "")),
                "drg_description": str(data.get("drg_description", "")),
                "total_discharges": safe_int(data.get("total_discharges"), 0),
                "average_covered_charges": safe_float(data.get("average_covered_charges"), 0.0),
                "average_total_payments": safe_float(data.get("average_total_payments"), 0.0),
                "average_medicare_payments": safe_float(data.get("average_medicare_payments"), 0.0),
                "provider_rating": safe_float(data.get("provider_rating") or data.get("rating"), None),  # Handle both aliases
                "procedure_rating": safe_float(data.get("procedure_rating") or data.get("quality_rating"), None),  # Handle both aliases
                "distance_km": safe_float(data.get("distance_km"), None)
            }
            
            # Remove None values for fields that should be omitted if not present
            # This prevents JSON serialization issues
            provider_dict = {k: v for k, v in provider_dict.items() if v is not None or k in ["provider_id", "provider_name", "provider_city", "provider_state", "provider_zip_code", "drg_code", "drg_description"]}
            
            # Additional validation to ensure no problematic values remain
            for key, value in provider_dict.items():
                if isinstance(value, float):
                    if value != value or value == float('inf') or value == float('-inf'):
                        logger.warning(f"Found problematic float value {value} for field {key}, setting to None")
                        provider_dict[key] = None
                elif isinstance(value, str) and value == 'nan':
                    logger.warning(f"Found 'nan' string value for field {key}, setting to None")
                    provider_dict[key] = None
            
            # Final cleanup - remove any None values that might cause issues
            provider_dict = {k: v for k, v in provider_dict.items() if v is not None or k in ["provider_id", "provider_name", "provider_city", "provider_state", "provider_zip_code", "drg_code", "drg_description"]}
            
            return provider_dict
            
        except Exception as e:
            logger.error(f"Error converting row to provider dict: {e}")
            return None
    
    async def _generate_answer(self, question: str, providers: list, sql_query: str) -> str:
        """
        Generate a natural language answer based on the results.
        """
        if not providers:
            return "I couldn't find any providers matching your criteria."
        
        try:
            # Helper function to safely format currency
            def safe_currency(value, default=0.0):
                """Safely format currency values, handling None and invalid values."""
                if value is None or value == 0:
                    return "not available"
                try:
                    return f"${float(value):,.0f}"
                except (ValueError, TypeError):
                    return "not available"
            
            # Helper function to safely get rating
            def safe_rating(value, default="not available"):
                """Safely get rating values, handling None and invalid values."""
                if value is None:
                    return default
                try:
                    rating_val = float(value)
                    if rating_val != rating_val or rating_val == float('inf') or rating_val == float('-inf'):
                        return default
                    return f"{rating_val}/10"
                except (ValueError, TypeError):
                    return default
            
            # Create a summary of the results
            if len(providers) == 1:
                provider = providers[0]
                cost = safe_currency(provider.get('average_covered_charges'))
                return f"I found 1 provider: {provider['provider_name']} in {provider['provider_city']}, {provider['provider_state']}. The estimated cost is {cost}."
            
            # Multiple providers - safely get cost range
            costs = [p.get('average_covered_charges') for p in providers if p.get('average_covered_charges') is not None]
            if costs:
                min_cost = min(costs)
                max_cost = max(costs)
                cost_range = f"${min_cost:,.0f} to ${max_cost:,.0f}"
            else:
                cost_range = "costs not available"
            
            if "cheapest" in question.lower() or "lowest" in question.lower():
                # Find cheapest provider with valid cost data
                valid_providers = [p for p in providers if p.get('average_covered_charges') is not None]
                if valid_providers:
                    cheapest = min(valid_providers, key=lambda x: x['average_covered_charges'])
                    cost = safe_currency(cheapest['average_covered_charges'])
                    return f"I found {len(providers)} providers. The cheapest is {cheapest['provider_name']} in {cheapest['provider_city']}, {cheapest['provider_state']} at {cost}. Overall cost range: {cost_range}."
                else:
                    return f"I found {len(providers)} providers, but cost information is not available for comparison."
            
            elif "best" in question.lower() or "highest" in question.lower():
                # Find best rated provider with valid rating data
                valid_providers = [p for p in providers if p.get('procedure_rating') is not None or p.get('provider_rating') is not None]
                if valid_providers:
                    best_rated = max(valid_providers, key=lambda x: (x.get('procedure_rating') or 0, x.get('provider_rating') or 0))
                    procedure_rating = safe_rating(best_rated.get('procedure_rating'))
                    provider_rating = safe_rating(best_rated.get('provider_rating'))
                    return f"I found {len(providers)} providers. The highest rated is {best_rated['provider_name']} in {best_rated['provider_city']}, {best_rated['provider_state']} with a procedure rating of {procedure_rating}. Overall cost range: {cost_range}."
                else:
                    return f"I found {len(providers)} providers, but rating information is not available for comparison."
            
            else:
                return f"I found {len(providers)} providers matching your criteria. Cost range: {cost_range}. The results are sorted by relevance to your question."
                
        except Exception as e:
            logger.error(f"Error generating answer: {e}")
            return f"I found {len(providers)} providers matching your criteria." 