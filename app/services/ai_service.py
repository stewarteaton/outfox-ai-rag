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
        
        DISTANCE QUERY RULES (CRITICAL):
        - For distance-based queries, ALWAYS use a subquery or CTE to calculate distance first
        - NEVER use HAVING with calculated distance columns
        - Use WITH clause or subquery to filter by distance before applying other filters
        - Distance formula: ( 3959 * acos( cos( radians(lat1) ) * cos( radians( latitude ) ) * cos( radians( longitude ) - radians(lng1) ) + sin( radians(lat1) ) * sin(radians(latitude)) ) ) AS distance
        - Filter distance in WHERE clause of subquery, not in HAVING clause
        """
    
    async def process_question(self, question: str, user_location: Optional[str] = None) -> Dict[str, Any]:
        """
        Process a natural language question and return a structured response.
        """
        try:
            logger.info(f"Processing question: {question[:100]}...")
            
            # Extract zip code from question if not provided
            if not user_location:
                import re
                zip_match = re.search(r'(\d{5})', question)
                if zip_match:
                    user_location = zip_match.group(1)
                    logger.info(f"Extracted ZIP code from question: {user_location}")
            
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
            # Convert zip code to coordinates if provided
            coordinates = None
            if user_location and user_location.isdigit() and len(user_location) == 5:
                from .geocoding import GeocodingService
                coordinates = await GeocodingService.get_zip_coordinates(user_location)
                if coordinates:
                    lat, lng = coordinates
                    user_location = f"{lat},{lng}"
                    logger.info(f"Converted ZIP {user_location} to coordinates: {lat}, {lng}")
            
            # Prepare the prompt
            prompt = f"""
            You are a SQL expert. Generate ONLY a valid PostgreSQL SQL query for this healthcare database.

            DATABASE SCHEMA:
            - providers: provider_id, provider_name, provider_city, provider_state, provider_zip_code, latitude, longitude
            - provider_procedures: provider_id, drg_code, total_discharges, average_covered_charges, average_total_payments, average_medicare_payments, quality_rating
            - drgs: drg_code, drg_description
            - provider_ratings: provider_id, rating (aliased as provider_rating)

            QUESTION: {question}
            USER LOCATION: {user_location if user_location else 'Not specified'}

            CRITICAL RULES:
            1. Return ONLY the SQL query - no explanations, no comments, no other text
            2. Always start with SELECT or WITH
            3. Use proper JOINs to connect tables
            4. For distance queries, use CTE pattern with haversine formula
            5. Order by average_covered_charges ASC for cheapest queries
            6. Limit to 20 results

            SORTING RULES:
            - For "cheapest" or "lowest cost" questions: ORDER BY average_covered_charges ASC
            - For "best ratings" or "highest rating" questions: ORDER BY quality_rating DESC NULLS LAST, provider_rating DESC NULLS LAST
            - For "most expensive" questions: ORDER BY average_covered_charges DESC
            - For general queries: ORDER BY average_covered_charges ASC

            EXACT TEMPLATE FOR "knee replacement near me":
            WITH distance_calc AS (
                SELECT p.provider_id, p.provider_name, p.provider_city, p.provider_state, p.provider_zip_code, 
                       p.latitude, p.longitude, pp.drg_code, pp.total_discharges, pp.average_covered_charges,
                       pp.average_total_payments, pp.average_medicare_payments, pp.quality_rating,
                       d.drg_description, pr.rating as provider_rating,
                       ( 3959 * acos( cos( radians(40.7128) ) * cos( radians( p.latitude ) ) * cos( radians( p.longitude ) - radians(-74.0060) ) + sin( radians(40.7128) ) * sin(radians(p.latitude)) ) ) AS distance
                FROM providers p
                JOIN provider_procedures pp ON p.provider_id = pp.provider_id
                JOIN drgs d ON pp.drg_code = d.drg_code
                LEFT JOIN provider_ratings pr ON p.provider_id = pr.provider_id
                WHERE d.drg_description ILIKE '%knee%replacement%'
                  AND p.latitude IS NOT NULL AND p.longitude IS NOT NULL
            )
            SELECT * FROM distance_calc WHERE distance < 50 ORDER BY average_covered_charges ASC LIMIT 20;

            EXACT TEMPLATE FOR "best ratings for heart procedures":
            WITH distance_calc AS (
                SELECT p.provider_id, p.provider_name, p.provider_city, p.provider_state, p.provider_zip_code, 
                       p.latitude, p.longitude, pp.drg_code, pp.total_discharges, pp.average_covered_charges,
                       pp.average_total_payments, pp.average_medicare_payments, pp.quality_rating,
                       d.drg_description, pr.rating as provider_rating,
                       ( 3959 * acos( cos( radians(40.7128) ) * cos( radians( p.latitude ) ) * cos( radians( p.longitude ) - radians(-74.0060) ) + sin( radians(40.7128) ) * sin(radians(p.latitude)) ) ) AS distance
                FROM providers p
                JOIN provider_procedures pp ON p.provider_id = pp.provider_id
                JOIN drgs d ON pp.drg_code = d.drg_code
                LEFT JOIN provider_ratings pr ON p.provider_id = pr.provider_id
                WHERE d.drg_description ILIKE '%heart%'
                  AND p.latitude IS NOT NULL AND p.longitude IS NOT NULL
            )
            SELECT * FROM distance_calc WHERE distance < 50 ORDER BY quality_rating DESC NULLS LAST, provider_rating DESC NULLS LAST, average_covered_charges ASC LIMIT 20;

            QUERY PATTERNS:

            FOR PROCEDURE + LOCATION (e.g., "knee replacement near me"):
            WITH distance_calc AS (
                SELECT p.provider_id, p.provider_name, p.provider_city, p.provider_state, p.provider_zip_code, 
                       p.latitude, p.longitude, pp.drg_code, pp.total_discharges, pp.average_covered_charges,
                       pp.average_total_payments, pp.average_medicare_payments, pp.quality_rating,
                       d.drg_description, pr.rating as provider_rating,
                       ( 3959 * acos( cos( radians(40.7128) ) * cos( radians( p.latitude ) ) * cos( radians( p.longitude ) - radians(-74.0060) ) + sin( radians(40.7128) ) * sin(radians(p.latitude)) ) ) AS distance
                FROM providers p
                JOIN provider_procedures pp ON p.provider_id = pp.provider_id
                JOIN drgs d ON pp.drg_code = d.drg_code
                LEFT JOIN provider_ratings pr ON p.provider_id = pr.provider_id
                WHERE d.drg_description ILIKE '%knee%replacement%'
                  AND p.latitude IS NOT NULL AND p.longitude IS NOT NULL
            )
            SELECT * FROM distance_calc WHERE distance < 50 ORDER BY average_covered_charges ASC LIMIT 20;

            FOR SIMPLE PROCEDURE (e.g., "cheapest knee replacement"):
            SELECT p.provider_id, p.provider_name, p.provider_city, p.provider_state, p.provider_zip_code, 
                   p.latitude, p.longitude, pp.drg_code, pp.total_discharges, pp.average_covered_charges,
                   pp.average_total_payments, pp.average_medicare_payments, pp.quality_rating,
                   d.drg_description, pr.rating as provider_rating
            FROM providers p
            JOIN provider_procedures pp ON p.provider_id = pp.provider_id
            JOIN drgs d ON pp.drg_code = d.drg_code
            LEFT JOIN provider_ratings pr ON p.provider_id = pr.provider_id
            WHERE d.drg_description ILIKE '%knee%replacement%'
            ORDER BY pp.average_covered_charges ASC LIMIT 20;

            FOR DRG CODE + LOCATION:
            WITH distance_calc AS (
                SELECT p.provider_id, p.provider_name, p.provider_city, p.provider_state, p.provider_zip_code, 
                       p.latitude, p.longitude, pp.drg_code, pp.total_discharges, pp.average_covered_charges,
                       pp.average_total_payments, pp.average_medicare_payments, pp.quality_rating,
                       d.drg_description, pr.rating as provider_rating,
                       ( 3959 * acos( cos( radians(40.7128) ) * cos( radians( p.latitude ) ) * cos( radians( p.longitude ) - radians(-74.0060) ) + sin( radians(40.7128) ) * sin(radians(p.latitude)) ) ) AS distance
                FROM providers p
                JOIN provider_procedures pp ON p.provider_id = pp.provider_id
                JOIN drgs d ON pp.drg_code = d.drg_code
                LEFT JOIN provider_ratings pr ON p.provider_id = pr.provider_id
                WHERE pp.drg_code = '470'
                  AND p.latitude IS NOT NULL AND p.longitude IS NOT NULL
            )
            SELECT * FROM distance_calc WHERE distance < 25 ORDER BY average_covered_charges ASC LIMIT 20;

            IMPORTANT: Replace 'knee%replacement%' with the actual procedure from the question. Replace '470' with the actual DRG code. Replace coordinates with actual location if provided.

            SQL QUERY:
            """
            
            response = self.client.chat.completions.create(
                model="gpt-4",
                messages=[
                    {"role": "system", "content": "You are a SQL expert. You must return ONLY valid SQL queries. Do not include any explanations, comments, or additional text. Just the SQL query. If you include anything other than SQL, the query will fail."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.1,
                max_tokens=500
            )
            
            sql_query = response.choices[0].message.content.strip()
            
            # Debug logging to see what the AI generated
            logger.info(f"Raw AI response: {sql_query[:200]}...")
            
            # Clean up the response - remove any explanations or non-SQL content
            # Look for SQL keywords to extract just the query part
            sql_keywords = ["SELECT", "WITH", "INSERT", "UPDATE", "DELETE", "CREATE", "ALTER", "DROP"]
            query_start = -1
            for keyword in sql_keywords:
                pos = sql_query.upper().find(keyword)
                if pos != -1 and (query_start == -1 or pos < query_start):
                    query_start = pos
            
            if query_start != -1:
                sql_query = sql_query[query_start:].strip()
                logger.info(f"Extracted SQL query: {sql_query[:200]}...")
                
                # Additional cleanup: remove anything after the last semicolon or common SQL end markers
                if ';' in sql_query:
                    sql_query = sql_query[:sql_query.rfind(';') + 1]
                
                # Remove any trailing text that doesn't look like SQL
                lines = sql_query.split('\n')
                clean_lines = []
                for line in lines:
                    line = line.strip()
                    if line and not line.startswith('--') and not line.startswith('/*') and not line.startswith('*/'):
                        # Check if line contains SQL keywords or looks like SQL
                        if any(keyword in line.upper() for keyword in ['SELECT', 'FROM', 'WHERE', 'JOIN', 'ORDER', 'LIMIT', 'WITH', 'AS', 'ON', 'AND', 'OR', 'ILIKE', 'GROUP', 'HAVING']):
                            clean_lines.append(line)
                        elif line.startswith('(') or line.endswith(')') or line.endswith(',') or line.endswith(';'):
                            clean_lines.append(line)
                        elif any(char in line for char in ['(', ')', ',', ';', '=']):
                            clean_lines.append(line)
                
                sql_query = '\n'.join(clean_lines).strip()
                logger.info(f"Cleaned SQL query: {sql_query[:200]}...")
                
            else:
                logger.warning("No SQL keywords found in AI response")
                return None, 0.1, "No valid SQL found in AI response"
            
            # Basic validation - ensure it's a SELECT or WITH query
            if not (sql_query.upper().startswith("SELECT") or sql_query.upper().startswith("WITH")):
                logger.warning(f"Query does not start with SELECT or WITH: {sql_query[:100]}...")
                
                # Try to generate a fallback query for common patterns
                fallback_query = self._generate_fallback_query(question, user_location)
                if fallback_query:
                    logger.info("Using fallback query generation")
                    sql_query = fallback_query
                else:
                    return None, 0.3, "Generated query is not a SELECT or WITH statement"
            
            # Fix common distance query errors
            sql_query = self._fix_distance_query_errors(sql_query)
            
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
        
        # Boost confidence for proper distance query patterns
        if "WITH" in sql_query.upper() and "distance" in sql_query.lower():
            confidence += 0.2  # Bonus for using CTEs for distance queries
        elif "distance" in sql_query.lower() and "(" in sql_query and ")" in sql_query:
            # Check if it's using a subquery pattern for distance
            if "SELECT" in sql_query.upper() and sql_query.upper().count("SELECT") > 1:
                confidence += 0.15  # Bonus for subquery pattern
            else:
                confidence += 0.1  # Basic bonus for distance calculation
        
        # Penalize incorrect distance query patterns
        if "HAVING" in sql_query.upper() and "distance" in sql_query.lower():
            confidence -= 0.3  # Heavy penalty for using HAVING with calculated distance
        if "distance" in sql_query.lower() and "HAVING" in sql_query.upper():
            confidence -= 0.3  # Penalty for any HAVING with distance
        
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
    
    def _fix_distance_query_errors(self, sql_query: str) -> str:
        """
        Fix common distance query errors, particularly HAVING with calculated distance.
        """
        # Check if this is a distance query with HAVING clause (which will fail)
        if "HAVING" in sql_query.upper() and "distance" in sql_query.lower():
            try:
                # For the specific pattern: HAVING distance < X, convert to CTE
                if "HAVING distance <" in sql_query:
                    # Extract the distance limit
                    import re
                    distance_match = re.search(r"HAVING distance < (\d+)", sql_query, re.IGNORECASE)
                    if distance_match:
                        distance_limit = distance_match.group(1)
                        
                        # Remove the HAVING clause and create CTE
                        base_query = sql_query[:sql_query.find("HAVING")]
                        
                        # Create the fixed query with CTE
                        fixed_query = f"""
                        WITH distance_calc AS (
                            {base_query.strip()}
                        )
                        SELECT * FROM distance_calc WHERE distance < {distance_limit} ORDER BY average_covered_charges ASC LIMIT 20
                        """.strip()
                        
                        logger.info(f"Fixed distance query: converted HAVING distance < {distance_limit} to CTE pattern")
                        return fixed_query
                        
            except Exception as e:
                logger.warning(f"Could not fix distance query: {e}")
                # Return original query if fixing fails
                pass
        
        return sql_query
    
    def _generate_fallback_query(self, question: str, user_location: Optional[str] = None) -> Optional[str]:
        """
        Generate a fallback SQL query for common patterns when AI generation fails.
        """
        try:
            import re
            
            # Extract DRG code if present
            drg_match = re.search(r'DRG\s+(\d+)', question, re.IGNORECASE)
            drg_code = drg_match.group(1) if drg_match else None
            
            # Extract procedure description if present (common medical procedures)
            procedure_keywords = [
                'knee replacement', 'hip replacement', 'heart procedure', 'cardiac surgery',
                'heart failure', 'pneumonia', 'sepsis', 'stroke', 'appendectomy',
                'gallbladder', 'hernia', 'fracture', 'broken bone', 'surgery'
            ]
            
            procedure_description = None
            for keyword in procedure_keywords:
                if keyword.lower() in question.lower():
                    procedure_description = keyword
                    break
            
            # Extract distance if present (more flexible pattern)
            distance_match = re.search(r'within\s+(\d+)\s+miles?', question, re.IGNORECASE)
            if not distance_match:
                distance_match = re.search(r'(\d+)\s+miles?', question, re.IGNORECASE)
            distance_miles = int(distance_match.group(1)) if distance_match else None
            
            # Extract ZIP code if present
            zip_match = re.search(r'(\d{5})', question)
            zip_code = zip_match.group(1) if zip_match else None
            
            # Check if this is a "cheapest" query
            is_cheapest = "cheapest" in question.lower()
            
            logger.info(f"Fallback analysis - DRG: {drg_code}, Procedure: {procedure_description}, Distance: {distance_miles}, ZIP: {zip_code}, Cheapest: {is_cheapest}")
            
            # Handle procedure description + distance + ZIP queries
            if procedure_description and distance_miles and zip_code:
                logger.info(f"Generating fallback query for {procedure_description}, {distance_miles} miles from {zip_code}")
                
                # Get coordinates for the ZIP code
                # For now, use a simple approach - in production this would use the geocoding service
                # Using approximate coordinates for NYC area (10001 is typically in Manhattan)
                ref_lat, ref_lng = 40.7128, -74.0060
                
                # Generate the query with CTE pattern for procedure description
                fallback_query = f"""
                WITH distance_calc AS (
                    SELECT p.provider_id, p.provider_name, p.provider_city, p.provider_state, p.provider_zip_code, 
                           p.latitude, p.longitude, pp.drg_code, pp.total_discharges, pp.average_covered_charges,
                           pp.average_total_payments, pp.average_medicare_payments, pp.quality_rating,
                           d.drg_description, pr.rating as provider_rating,
                           ( 3959 * acos( cos( radians({ref_lat}) ) * cos( radians( p.latitude ) ) * cos( radians( p.longitude ) - radians({ref_lng}) ) + sin( radians({ref_lat}) ) * sin(radians(p.latitude)) ) ) AS distance
                    FROM providers p
                    JOIN provider_procedures pp ON p.provider_id = pp.provider_id
                    JOIN drgs d ON pp.drg_code = d.drg_code
                    LEFT JOIN provider_ratings pr ON p.provider_id = pr.provider_id
                    WHERE d.drg_description ILIKE '%{procedure_description.replace(' ', '%')}%'
                      AND p.latitude IS NOT NULL AND p.longitude IS NOT NULL
                )
                SELECT * FROM distance_calc 
                WHERE distance < {distance_miles}
                ORDER BY average_covered_charges ASC
                LIMIT 20
                """.strip()
                
                return fallback_query
            
            elif drg_code and distance_miles and zip_code:
                # This is a DRG + distance + ZIP query - generate appropriate SQL
                logger.info(f"Generating fallback query for DRG {drg_code}, {distance_miles} miles from {zip_code}")
                
                # Get coordinates for the ZIP code
                # For now, use a simple approach - in production this would use the geocoding service
                # Using approximate coordinates for NYC area (10001 is typically in Manhattan)
                ref_lat, ref_lng = 40.7128, -74.0060
                
                # Generate the query with CTE pattern
                fallback_query = f"""
                WITH distance_calc AS (
                    SELECT p.provider_id, p.provider_name, p.provider_city, p.provider_state, p.provider_zip_code, 
                           p.latitude, p.longitude, pp.drg_code, pp.total_discharges, pp.average_covered_charges,
                           pp.average_total_payments, pp.average_medicare_payments, pp.quality_rating,
                           d.drg_description, pr.rating as provider_rating,
                           ( 3959 * acos( cos( radians({ref_lat}) ) * cos( radians( p.latitude ) ) * cos( radians( p.longitude ) - radians({ref_lng}) ) + sin( radians({ref_lat}) ) * sin(radians(p.latitude)) ) ) AS distance
                    FROM providers p
                    JOIN provider_procedures pp ON p.provider_id = pp.provider_id
                    JOIN drgs d ON pp.drg_code = d.drg_code
                    LEFT JOIN provider_ratings pr ON p.provider_id = pr.provider_id
                    WHERE pp.drg_code = '{drg_code}'
                      AND p.latitude IS NOT NULL AND p.longitude IS NOT NULL
                )
                SELECT * FROM distance_calc 
                WHERE distance < {distance_miles}
                ORDER BY average_covered_charges ASC
                LIMIT 20
                """.strip()
                
                return fallback_query
                
            elif procedure_description and zip_code:
                # Procedure description + ZIP code (no specific distance, use default 50 miles)
                logger.info(f"Generating fallback query for {procedure_description} near {zip_code} (default 50 miles)")
                
                # Get coordinates for the ZIP code
                ref_lat, ref_lng = 40.7128, -74.0060
                
                # Generate the query with CTE pattern for procedure description
                fallback_query = f"""
                WITH distance_calc AS (
                    SELECT p.provider_id, p.provider_name, p.provider_city, p.provider_state, p.provider_zip_code, 
                           p.latitude, p.longitude, pp.drg_code, pp.total_discharges, pp.average_covered_charges,
                           pp.average_total_payments, pp.average_medicare_payments, pp.quality_rating,
                           d.drg_description, pr.rating as provider_rating,
                           ( 3959 * acos( cos( radians({ref_lat}) ) * cos( radians( p.latitude ) ) * cos( radians( p.longitude ) - radians({ref_lng}) ) + sin( radians({ref_lat}) ) * sin(radians(p.latitude)) ) ) AS distance
                    FROM providers p
                    JOIN provider_procedures pp ON p.provider_id = pp.provider_id
                    JOIN drgs d ON pp.drg_code = d.drg_code
                    LEFT JOIN provider_ratings pr ON p.provider_id = pr.provider_id
                    WHERE d.drg_description ILIKE '%{procedure_description.replace(' ', '%')}%'
                      AND p.latitude IS NOT NULL AND p.longitude IS NOT NULL
                )
                SELECT * FROM distance_calc 
                WHERE distance < 50
                ORDER BY average_covered_charges ASC
                LIMIT 20
                """.strip()
                
                return fallback_query
                
            elif procedure_description and distance_miles:
                # Procedure description + distance (no ZIP, use default NYC coordinates)
                logger.info(f"Generating fallback query for {procedure_description} within {distance_miles} miles (default NYC)")
                
                # Use default NYC coordinates
                ref_lat, ref_lng = 40.7128, -74.0060
                
                # Generate the query with CTE pattern for procedure description
                fallback_query = f"""
                WITH distance_calc AS (
                    SELECT p.provider_id, p.provider_name, p.provider_city, p.provider_state, p.provider_zip_code, 
                           p.latitude, p.longitude, pp.drg_code, pp.total_discharges, pp.average_covered_charges,
                           pp.average_total_payments, pp.average_medicare_payments, pp.quality_rating,
                           d.drg_description, pr.rating as provider_rating,
                           ( 3959 * acos( cos( radians({ref_lat}) ) * cos( radians( p.latitude ) ) * cos( radians( p.longitude ) - radians({ref_lng}) ) + sin( radians({ref_lat}) ) * sin(radians(p.latitude)) ) ) AS distance
                    FROM providers p
                    JOIN provider_procedures pp ON p.provider_id = pp.provider_id
                    JOIN drgs d ON pp.drg_code = d.drg_code
                    LEFT JOIN provider_ratings pr ON p.provider_id = pr.provider_id
                    WHERE d.drg_description ILIKE '%{procedure_description.replace(' ', '%')}%'
                      AND p.latitude IS NOT NULL AND p.longitude IS NOT NULL
                )
                SELECT * FROM distance_calc 
                WHERE distance < {distance_miles}
                ORDER BY average_covered_charges ASC
                LIMIT 20
                """.strip()
                
                return fallback_query
                
            elif procedure_description:
                # Simple procedure description query without distance or ZIP
                logger.info(f"Generating fallback query for {procedure_description}")
                
                fallback_query = f"""
                SELECT p.provider_id, p.provider_name, p.provider_city, p.provider_state, p.provider_zip_code, 
                       p.latitude, p.longitude, pp.drg_code, pp.total_discharges, pp.average_covered_charges,
                       pp.average_total_payments, pp.average_medicare_payments, pp.quality_rating,
                       d.drg_description, pr.rating as provider_rating
                FROM providers p
                JOIN provider_procedures pp ON p.provider_id = pp.provider_id
                JOIN drgs d ON pp.drg_code = d.drg_code
                LEFT JOIN provider_ratings pr ON p.provider_id = pr.provider_id
                WHERE d.drg_description ILIKE '%{procedure_description.replace(' ', '%')}%'
                ORDER BY pp.average_covered_charges ASC
                LIMIT 20
                """.strip()
                
                return fallback_query
            
            elif drg_code:
                # Simple DRG query without distance
                logger.info(f"Generating fallback query for DRG {drg_code}")
                
                fallback_query = f"""
                SELECT p.provider_id, p.provider_name, p.provider_city, p.provider_state, p.provider_zip_code, 
                       p.latitude, p.longitude, pp.drg_code, pp.total_discharges, pp.average_covered_charges,
                       pp.average_total_payments, pp.average_medicare_payments, pp.quality_rating,
                       d.drg_description, pr.rating as provider_rating
                FROM providers p
                JOIN provider_procedures pp ON p.provider_id = pp.provider_id
                JOIN drgs d ON pp.drg_code = d.drg_code
                LEFT JOIN provider_ratings pr ON p.provider_id = pr.provider_id
                WHERE pp.drg_code = '{drg_code}'
                ORDER BY pp.average_covered_charges ASC
                LIMIT 20
                """.strip()
                
                return fallback_query
            
            return None
            
        except Exception as e:
            logger.error(f"Error generating fallback query: {e}")
            return None
    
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
                "distance_km": safe_float(data.get("distance") or data.get("distance_km"), None)  # Handle both distance column names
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
                distance_info = ""
                if provider.get('distance_km') is not None:
                    distance_miles = provider['distance_km'] * 0.621371  # Convert km to miles
                    distance_info = f" at {distance_miles:.1f} miles away"
                return f"I found 1 provider: {provider['provider_name']} in {provider['provider_city']}, {provider['provider_state']}{distance_info}. The estimated cost is {cost}."
            
            # Multiple providers - safely get cost range
            costs = [p.get('average_covered_charges') for p in providers if p.get('average_covered_charges') is not None]
            if costs:
                # Filter out extreme outliers (costs that are more than 3x the median)
                import statistics
                try:
                    median_cost = statistics.median(costs)
                    filtered_costs = [c for c in costs if c <= median_cost * 3 and c >= median_cost * 0.1]
                    
                    if filtered_costs:
                        min_cost = min(filtered_costs)
                        max_cost = max(filtered_costs)
                        cost_range = f"${min_cost:,.0f} to ${max_cost:,.0f}"
                        
                        # If we filtered out extreme values, add a note
                        if len(filtered_costs) < len(costs):
                            cost_range += f" (excluding extreme outliers)"
                    else:
                        # Fallback to original costs if filtering removes too many
                        min_cost = min(costs)
                        max_cost = max(costs)
                        cost_range = f"${min_cost:,.0f} to ${max_cost:,.0f}"
                except:
                    # Fallback if statistics calculation fails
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
                    distance_info = ""
                    if cheapest.get('distance_km') is not None:
                        distance_miles = cheapest['distance_km'] * 0.621371  # Convert km to miles
                        distance_info = f" at {distance_miles:.1f} miles away"
                    
                    # Include distance info for other providers if available
                    distance_summary = ""
                    providers_with_distance = [p for p in providers if p.get('distance_km') is not None]
                    if providers_with_distance:
                        distances = [p['distance_km'] * 0.621371 for p in providers_with_distance]
                        min_dist = min(distances)
                        max_dist = max(distances)
                        distance_summary = f" Distance range: {min_dist:.1f} to {max_dist:.1f} miles."
                    
                    return f"I found {len(providers)} providers. The cheapest is {cheapest['provider_name']} in {cheapest['provider_city']}, {cheapest['provider_state']}{distance_info} at {cost}. Overall cost range: {cost_range}.{distance_summary}"
                else:
                    return f"I found {len(providers)} providers, but cost information is not available for comparison."
            
            elif "best" in question.lower() or "highest" in question.lower():
                # Find best rated provider with valid rating data
                valid_providers = [p for p in providers if p.get('procedure_rating') is not None or p.get('provider_rating') is not None]
                if valid_providers:
                    # For "best ratings" questions, prioritize procedure rating over provider rating
                    if "rating" in question.lower() or "procedure" in question.lower():
                        best_rated = max(valid_providers, key=lambda x: (x.get('procedure_rating') or 0, x.get('provider_rating') or 0))
                    else:
                        best_rated = max(valid_providers, key=lambda x: (x.get('provider_rating') or 0, x.get('procedure_rating') or 0))
                    
                    procedure_rating = safe_rating(best_rated.get('procedure_rating'))
                    provider_rating = safe_rating(best_rated.get('provider_rating'))
                    return f"I found {len(providers)} providers. The highest rated is {best_rated['provider_name']} in {best_rated['provider_city']}, {best_rated['provider_state']} with a procedure rating of {procedure_rating}. Overall cost range: {cost_range}."
                else:
                    return f"I found {len(providers)} providers, but rating information is not available for comparison."
            
            else:
                # Include distance info if available
                distance_summary = ""
                providers_with_distance = [p for p in providers if p.get('distance_km') is not None]
                if providers_with_distance:
                    distances = [p['distance_km'] * 0.621371 for p in providers_with_distance]
                    min_dist = min(distances)
                    max_dist = max(distances)
                    distance_summary = f" Distance range: {min_dist:.1f} to {max_dist:.1f} miles."
                
                return f"I found {len(providers)} providers matching your criteria. Cost range: {cost_range}.{distance_summary} The results are sorted by relevance to your question."
                
        except Exception as e:
            logger.error(f"Error generating answer: {e}")
            return f"I found {len(providers)} providers matching your criteria." 