#!/usr/bin/env python3
"""
Test the improved AI service with better text search handling
"""

import asyncio
import os
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

async def test_improved_ai():
    """Test the improved AI service"""
    
    print("🧪 Testing Improved AI Service")
    print("=" * 50)
    
    # Check if OpenAI API key is available
    if not os.getenv("OPENAI_API_KEY"):
        print("❌ OPENAI_API_KEY not found in environment variables")
        return
    
    print("✅ OpenAI API key found")
    
    try:
        from app.services.ai_service import AIService
        from unittest.mock import AsyncMock
        
        # Create a mock database session
        mock_db = AsyncMock()
        
        # Create AI service instance
        ai_service = AIService(mock_db)
        print("✅ AI Service created successfully")
        
        # Test questions that should generate better SQL
        test_questions = [
            "What's the cheapest hospital for knee replacement?",
            "Which hospitals have the best ratings for heart surgery?",
            "Show me affordable hospitals for cardiac procedures",
            "Find the cheapest DRG 470 providers",
            "What are the best hospitals for knee replacement near me?"
        ]
        
        for i, question in enumerate(test_questions, 1):
            print(f"\n📝 Test {i}: {question}")
            print("-" * 40)
            
            # Test SQL generation
            sql_query, confidence, explanation = await ai_service._generate_sql(question, None)
            
            if sql_query:
                print(f"✅ SQL generated successfully")
                print(f"Confidence: {confidence:.2f}")
                print(f"Explanation: {explanation}")
                print(f"SQL Query: {sql_query}")
                
                # Check if it uses proper text search
                if "ILIKE" in sql_query.upper() and "%" in sql_query:
                    print("✅ Uses proper fuzzy search (ILIKE with wildcards)")
                elif "ILIKE" in sql_query.upper():
                    print("⚠️ Uses ILIKE but no wildcards")
                else:
                    print("❌ Does not use ILIKE for text search")
                    
                # Check for exact text matching (which is wrong)
                if "=" in sql_query and "drg_description" in sql_query and "'" in sql_query:
                    print("❌ Uses exact text matching (this is wrong!)")
                else:
                    print("✅ Avoids exact text matching")
                    
            else:
                print(f"❌ SQL generation failed: {explanation}")
        
        print(f"\n🎯 Key Improvements Made:")
        print("- Added explicit ILIKE instructions in schema context")
        print("- Enhanced prompt with TEXT SEARCH RULES")
        print("- Added example queries showing proper patterns")
        print("- Improved confidence scoring for text search")
        print("- Added penalties for exact text matching")
        
    except Exception as e:
        print(f"❌ Test failed: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(test_improved_ai()) 