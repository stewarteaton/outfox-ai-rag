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
            
            return {
                "answer": answer,
                "sql_query": sql_query,
                "providers": providers,
                "total_count": total_count,
                "confidence": confidence,
                "explanation": explanation,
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
            
            Rules:
            1. Only return valid PostgreSQL SQL, no explanations
            2. Use proper JOINs to connect tables
            3. For location-based queries, use the haversine formula for distance calculations
            4. For "near me" queries, use the user_location as the reference point
            5. Always include ORDER BY for meaningful results
            6. Limit results to top 20 providers
            7. Handle NULL values appropriately
            8. Use proper aggregation functions when needed
            
            Common query patterns:
            - Cost queries: ORDER BY average_covered_charges ASC
            - Quality queries: ORDER BY quality_rating DESC, rating DESC
            - Distance queries: ORDER BY distance_km ASC
            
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
            
            # Map to provider response format
            provider_dict = {
                "provider_id": data.get("provider_id", ""),
                "provider_name": data.get("provider_name", ""),
                "provider_city": data.get("provider_city", ""),
                "provider_state": data.get("provider_state", ""),
                "provider_zip_code": data.get("provider_zip_code", ""),
                "latitude": data.get("latitude"),
                "longitude": data.get("longitude"),
                "drg_code": data.get("drg_code", ""),
                "drg_description": data.get("drg_description", ""),
                "total_discharges": data.get("total_discharges", 0),
                "average_covered_charges": float(data.get("average_covered_charges", 0)),
                "average_total_payments": float(data.get("average_total_payments", 0)),
                "average_medicare_payments": float(data.get("average_medicare_payments", 0)),
                "provider_rating": data.get("rating"),
                "procedure_rating": data.get("quality_rating"),
                "distance_km": data.get("distance_km")
            }
            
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
            # Create a summary of the results
            if len(providers) == 1:
                provider = providers[0]
                return f"I found 1 provider: {provider['provider_name']} in {provider['provider_city']}, {provider['provider_state']}. The estimated cost is ${provider['average_covered_charges']:,.0f}."
            
            # Multiple providers
            cost_range = f"${min(p['average_covered_charges'] for p in providers):,.0f} to ${max(p['average_covered_charges'] for p in providers):,.0f}"
            
            if "cheapest" in question.lower() or "lowest" in question.lower():
                cheapest = min(providers, key=lambda x: x['average_covered_charges'])
                return f"I found {len(providers)} providers. The cheapest is {cheapest['provider_name']} in {cheapest['provider_city']}, {cheapest['provider_state']} at ${cheapest['average_covered_charges']:,.0f}. Overall cost range: {cost_range}."
            
            elif "best" in question.lower() or "highest" in question.lower():
                best_rated = max(providers, key=lambda x: (x['procedure_rating'] or 0, x['provider_rating'] or 0))
                return f"I found {len(providers)} providers. The highest rated is {best_rated['provider_name']} in {best_rated['provider_city']}, {best_rated['provider_state']} with a procedure rating of {best_rated['procedure_rating']}/10. Overall cost range: {cost_range}."
            
            else:
                return f"I found {len(providers)} providers matching your criteria. Cost range: {cost_range}. The results are sorted by relevance to your question."
                
        except Exception as e:
            logger.error(f"Error generating answer: {e}")
            return f"I found {len(providers)} providers matching your criteria." 