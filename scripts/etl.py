import pandas as pd
import asyncio
import random
import aiohttp
from concurrent.futures import ThreadPoolExecutor
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker
from sqlalchemy import text, select, delete
import os
import sys
from typing import List, Tuple, Optional

# Add the app directory to the path so we can import models
sys.path.append(os.path.join(os.path.dirname(__file__), '..'))

from app.models import Base, Provider, DRG, ProviderProcedure, ProviderRating
from app.database import DATABASE_URL

async def get_zip_coordinates(zip_code: str, session: aiohttp.ClientSession) -> Optional[Tuple[float, float]]:
    """Get coordinates for a ZIP code using the zippopotam.us API"""
    try:
        url = f"https://api.zippopotam.us/US/{zip_code}"
        async with session.get(url, timeout=10) as response:
            if response.status == 200:
                data = await response.json()
                lat = float(data['places'][0]['latitude'])
                lng = float(data['places'][0]['longitude'])
                return (lat, lng)
            else:
                print(f"Failed to get coordinates for ZIP {zip_code}: {response.status}")
                return None
    except Exception as e:
        print(f"Error getting coordinates for ZIP {zip_code}: {e}")
        return None

async def fetch_coordinates_parallel(unique_zip_codes: List[str], max_concurrent: int = 10) -> dict:
    """Fetch coordinates for multiple ZIP codes in parallel"""
    coordinates = {}
    
    async with aiohttp.ClientSession() as session:
        # Create semaphore to limit concurrent requests
        semaphore = asyncio.Semaphore(max_concurrent)
        
        async def fetch_with_semaphore(zip_code: str):
            async with semaphore:
                coords = await get_zip_coordinates(zip_code, session)
                if coords:
                    coordinates[zip_code] = coords
                return zip_code, coords
        
        # Create tasks for all ZIP codes
        tasks = [fetch_with_semaphore(zip_code) for zip_code in unique_zip_codes]
        
        # Execute all tasks concurrently
        print(f"Fetching coordinates for {len(unique_zip_codes)} unique ZIP codes...")
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Count successful fetches
        successful = sum(1 for result in results if isinstance(result, tuple) and result[1] is not None)
        print(f"Successfully fetched coordinates for {successful}/{len(unique_zip_codes)} ZIP codes")
        
        return coordinates

def generate_mock_ratings_batch(provider_ids: List[str]) -> List[Tuple[str, float]]:
    """Generate mock ratings for a batch of providers"""
    return [(provider_id, round(random.uniform(1.0, 10.0), 1)) for provider_id in provider_ids]

async def create_tables():
    """Create all tables"""
    engine = create_async_engine(DATABASE_URL, echo=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    await engine.dispose()

async def load_data():
    """Load data from CSV and populate database"""
    engine = create_async_engine(DATABASE_URL, echo=False)
    
    # Create session factory
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    
    try:
        # Read CSV with proper encoding
        print("Reading CSV file...")
        df = pd.read_csv('data/sample_prices_ny.csv', encoding='latin-1')
        print(f"Loaded {len(df)} rows from CSV")
        print("Original CSV columns:", df.columns.tolist())
        
        # Clean and map column names
        df_clean = df.copy()
        df_clean.columns = df_clean.columns.str.strip()
        
        # Update the column mapping to match your actual CSV columns
        column_mapping = {
            'Rndrng_Prvdr_CCN': 'provider_id',
            'Rndrng_Prvdr_Org_Name': 'provider_name', 
            'Rndrng_Prvdr_City': 'provider_city',
            'Rndrng_Prvdr_State_Abrvtn': 'provider_state',  # Use the abbreviation column
            'Rndrng_Prvdr_Zip5': 'provider_zip_code',
            'DRG_Cd': 'drg_code',
            'DRG_Desc': 'drg_description',
            'Tot_Dschrgs': 'total_discharges',
            'Avg_Submtd_Cvrd_Chrg': 'average_covered_charges',
            'Avg_Tot_Pymt_Amt': 'average_total_payments',
            'Avg_Mdcr_Pymt_Amt': 'average_medicare_payments'
        }
        
        # Rename columns
        df_clean = df_clean.rename(columns=column_mapping)
        
        # After renaming columns, add validation
        print("Sample data after mapping:")
        print(df_clean[['provider_id', 'provider_name', 'provider_city', 'provider_state', 'provider_zip_code']].head())

        # Validate state column contains only 2-letter codes
        invalid_states = df_clean[df_clean['provider_state'].str.len() != 2]['provider_state'].unique()
        if len(invalid_states) > 0:
            print(f"❌ Found invalid state values (not 2 letters): {invalid_states[:10]}")
            # Clean invalid states
            df_clean = df_clean[df_clean['provider_state'].str.len() == 2]
            print(f"Filtered to {len(df_clean)} rows with valid state codes")
        
        # Force string conversion for ID fields
        df_clean['drg_code'] = df_clean['drg_code'].astype(str)
        df_clean['provider_id'] = df_clean['provider_id'].astype(str)
        df_clean['provider_zip_code'] = df_clean['provider_zip_code'].astype(str)

        # After data type conversion, add validation
        print("Data types after conversion:")
        print(df_clean.dtypes)

        print("Sample DRG codes:")
        print(df_clean[['drg_code', 'drg_description']].head(10))

        # Validate DRG codes are strings
        if df_clean['drg_code'].dtype != 'object':
            print("❌ DRG codes are not strings, converting...")
            df_clean['drg_code'] = df_clean['drg_code'].astype(str)

        # Validate provider IDs are strings
        if df_clean['provider_id'].dtype != 'object':
            print("❌ Provider IDs are not strings, converting...")
            df_clean['provider_id'] = df_clean['provider_id'].astype(str)

        # Convert data types - ensure DRG codes are strings
        df_clean['total_discharges'] = pd.to_numeric(df_clean['total_discharges'], errors='coerce').fillna(0)
        df_clean['average_covered_charges'] = pd.to_numeric(df_clean['average_covered_charges'], errors='coerce').fillna(0)
        df_clean['average_total_payments'] = pd.to_numeric(df_clean['average_total_payments'], errors='coerce').fillna(0)
        df_clean['average_medicare_payments'] = pd.to_numeric(df_clean['average_medicare_payments'], errors='coerce').fillna(0)
        
        # Get unique providers and ZIP codes
        unique_providers = df_clean[['provider_id', 'provider_name', 'provider_city', 'provider_state', 'provider_zip_code']].drop_duplicates()
        unique_zip_codes = unique_providers['provider_zip_code'].unique().tolist()
        
        print(f"Found {len(unique_providers)} unique providers")
        print(f"Found {len(unique_zip_codes)} unique ZIP codes")
        
        # Fetch coordinates for all ZIP codes in parallel
        coordinates = await fetch_coordinates_parallel(unique_zip_codes, max_concurrent=20)
        
        # Add coordinates to providers dataframe
        unique_providers['latitude'] = unique_providers['provider_zip_code'].map(lambda x: coordinates.get(x, (None, None))[0])
        unique_providers['longitude'] = unique_providers['provider_zip_code'].map(lambda x: coordinates.get(x, (None, None))[1])
        
        # Count providers with coordinates
        providers_with_coords = unique_providers[unique_providers['latitude'].notna()].shape[0]
        print(f"Providers with coordinates: {providers_with_coords}/{len(unique_providers)}")
        
        async with async_session() as session:
            # Clear existing data
            print("Clearing existing data...")
            await session.execute(delete(ProviderRating))
            await session.execute(delete(ProviderProcedure))
            await session.execute(delete(DRG))
            await session.execute(delete(Provider))
            await session.commit()
            
            # Insert providers
            print("Inserting providers...")
            providers_data = []
            for _, row in unique_providers.iterrows():
                provider = Provider(
                    provider_id=row['provider_id'],
                    provider_name=row['provider_name'],
                    provider_city=row['provider_city'],
                    provider_state=row['provider_state'],
                    provider_zip_code=row['provider_zip_code'],
                    latitude=row['latitude'],
                    longitude=row['longitude']
                )
                providers_data.append(provider)
            
            session.add_all(providers_data)
            await session.commit()
            print(f"Inserted {len(providers_data)} providers")
            
            # Insert DRGs
            print("Inserting DRGs...")
            unique_drgs = df_clean[['drg_code', 'drg_description']].drop_duplicates()
            drgs_data = []
            for _, row in unique_drgs.iterrows():
                drg = DRG(
                    drg_code=row['drg_code'],
                    drg_description=row['drg_description']
                )
                drgs_data.append(drg)
            
            session.add_all(drgs_data)
            await session.commit()
            print(f"Inserted {len(drgs_data)} DRGs")
            
            # Insert provider procedures with mock quality ratings
            print("Inserting provider procedures...")
            procedures_data = []
            for _, row in df_clean.iterrows():
                # Generate random quality rating (1-10)
                quality_rating = round(random.uniform(1.0, 10.0), 1)
                
                procedure = ProviderProcedure(
                    provider_id=row['provider_id'],
                    drg_code=row['drg_code'],
                    total_discharges=row['total_discharges'],
                    average_covered_charges=row['average_covered_charges'],
                    average_total_payments=row['average_total_payments'],
                    average_medicare_payments=row['average_medicare_payments'],
                    quality_rating=quality_rating
                )
                procedures_data.append(procedure)
            
            session.add_all(procedures_data)
            await session.commit()
            print(f"Inserted {len(procedures_data)} provider procedures")
            
            # Generate mock provider ratings in parallel
            print("Generating mock provider ratings...")
            provider_ids = [p.provider_id for p in providers_data]
            
            # Use ThreadPoolExecutor for parallel processing
            with ThreadPoolExecutor(max_workers=10) as executor:
                # Split providers into batches
                batch_size = len(provider_ids) // 10 + 1
                batches = [provider_ids[i:i + batch_size] for i in range(0, len(provider_ids), batch_size)]
                
                # Generate ratings for each batch in parallel
                futures = [executor.submit(generate_mock_ratings_batch, batch) for batch in batches]
                
                # Collect all ratings
                all_ratings = []
                for future in futures:
                    batch_ratings = future.result()
                    all_ratings.extend(batch_ratings)
            
            # Insert provider ratings
            print("Inserting provider ratings...")
            ratings_data = []
            for provider_id, rating in all_ratings:
                provider_rating = ProviderRating(
                    provider_id=provider_id,
                    rating=rating
                )
                ratings_data.append(provider_rating)
            
            session.add_all(ratings_data)
            await session.commit()
            print(f"Inserted {len(ratings_data)} provider ratings")
            
            print("ETL completed successfully!")
            
    except Exception as e:
        print(f"Error during ETL: {e}")
        import traceback
        traceback.print_exc()
        raise
    finally:
        await engine.dispose()

async def main():
    """Main ETL function"""
    print("Starting ETL process...")
    
    # Create tables
    await create_tables()
    
    # Load data
    await load_data()
    
    print("ETL process completed!")

if __name__ == "__main__":
    asyncio.run(main())