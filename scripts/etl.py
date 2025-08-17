import pandas as pd
import asyncio
import random
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker
from sqlalchemy import text, select, delete
import os
import sys

# Add the app directory to the path so we can import models
sys.path.append(os.path.join(os.path.dirname(__file__), '..'))

from app.models import Base, Provider, DRG, ProviderProcedure, ProviderRating
from app.database import DATABASE_URL

async def create_tables():
    """Create all tables"""
    engine = create_async_engine(DATABASE_URL, echo=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await engine.dispose()

async def load_cms_data():
    """Load CMS data into the database"""
    engine = create_async_engine(DATABASE_URL, echo=True)
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    
    try:
        # Read the CSV file
        print("Reading CMS data...")
        df = pd.read_csv('data/sample_prices_ny.csv', encoding='latin-1')
        print(f"Loaded {len(df)} rows from CSV")
        
        # Clean and prepare the data
        print("Cleaning data...")
        df = clean_cms_data(df)
        
        # Load data in the correct order
        print("Loading DRGs...")
        await load_drgs(df, async_session)
        
        print("Loading providers...")
        await load_providers(df, async_session)
        
        print("Loading provider procedures...")
        await load_provider_procedures(df, async_session)
        
        print("Generating ratings...")
        await generate_ratings(async_session)
        
        print("ETL completed successfully!")
        
    except Exception as e:
        print(f"Error during ETL: {e}")
        raise
    finally:
        await engine.dispose()

def clean_cms_data(df):
    """Clean and prepare the CMS data"""
    print("Original columns:", df.columns.tolist())
    
    # Rename columns to match our expected names
    column_mapping = {
        'Rndrng_Prvdr_CCN': 'provider_id',
        'Rndrng_Prvdr_Org_Name': 'provider_name',
        'Rndrng_Prvdr_City': 'provider_city',
        'Rndrng_Prvdr_State_Abrvtn': 'provider_state',
        'Rndrng_Prvdr_Zip5': 'provider_zip_code',
        'DRG_Cd': 'drg_code',
        'DRG_Desc': 'drg_description',
        'Tot_Dschrgs': 'total_discharges',
        'Avg_Submtd_Cvrd_Chrg': 'average_covered_charges',
        'Avg_Tot_Pymt_Amt': 'average_total_payments',
        'Avg_Mdcr_Pymt_Amt': 'average_medicare_payments'
    }
    
    # Rename columns that exist in the CSV
    existing_columns = {k: v for k, v in column_mapping.items() if k in df.columns}
    df = df.rename(columns=existing_columns)
    
    print("Renamed columns:", df.columns.tolist())
    
    # Remove duplicates
    df = df.drop_duplicates()
    
    # Convert data types
    if 'provider_id' in df.columns:
        df['provider_id'] = df['provider_id'].astype(str).fillna('UNKNOWN')
    if 'provider_name' in df.columns:
        df['provider_name'] = df['provider_name'].astype(str).fillna('Unknown Provider')
    if 'provider_city' in df.columns:
        df['provider_city'] = df['provider_city'].astype(str).fillna('Unknown City')
    if 'provider_state' in df.columns:
        df['provider_state'] = df['provider_state'].astype(str).fillna('NY')
    if 'provider_zip_code' in df.columns:
        df['provider_zip_code'] = df['provider_zip_code'].astype(str).fillna('00000')
    if 'drg_code' in df.columns:
        df['drg_code'] = df['drg_code'].astype(str).fillna('UNKNOWN')
    if 'drg_description' in df.columns:
        df['drg_description'] = df['drg_description'].astype(str).fillna('Unknown DRG')
    
    # Clean numeric columns
    numeric_columns = ['total_discharges', 'average_covered_charges', 'average_total_payments', 'average_medicare_payments']
    for col in numeric_columns:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors='coerce').fillna(0)
    
    print(f"Cleaned data shape: {df.shape}")
    return df

async def load_drgs(df, async_session):
    """Load unique DRGs"""
    async with async_session() as session:
        # Clear existing DRGs
        await session.execute(delete(DRG))
        
        # Get unique DRGs
        unique_drgs = df[['drg_code', 'drg_description']].drop_duplicates()
        print(f"Loading {len(unique_drgs)} unique DRGs...")
        
        for _, row in unique_drgs.iterrows():
            drg = DRG(
                drg_code=str(row['drg_code']),
                drg_description=str(row['drg_description'])
            )
            session.add(drg)
        
        await session.commit()
        print("DRGs loaded successfully!")

async def load_providers(df, async_session):
    """Load unique providers"""
    async with async_session() as session:
        # Clear existing providers
        await session.execute(delete(Provider))
        
        # Get unique providers
        unique_providers = df[['provider_id', 'provider_name', 'provider_city', 'provider_state', 'provider_zip_code']].drop_duplicates()
        print(f"Loading {len(unique_providers)} unique providers...")
        
        for _, row in unique_providers.iterrows():
            provider = Provider(
                provider_id=str(row['provider_id']),
                provider_name=str(row['provider_name']),
                provider_city=str(row['provider_city']),
                provider_state=str(row['provider_state']),
                provider_zip_code=str(row['provider_zip_code'])
            )
            session.add(provider)
        
        await session.commit()
        print("Providers loaded successfully!")

async def load_provider_procedures(df, async_session):
    """Load provider-procedure combinations with pricing"""
    async with async_session() as session:
        # Clear existing procedures
        await session.execute(delete(ProviderProcedure))
        
        print(f"Loading {len(df)} provider-procedure combinations...")
        
        for _, row in df.iterrows():
            procedure = ProviderProcedure(
                provider_id=str(row['provider_id']),
                drg_code=str(row['drg_code']),
                total_discharges=int(row['total_discharges']) if 'total_discharges' in row else 0,
                average_covered_charges=float(row['average_covered_charges']) if 'average_covered_charges' in row else 0,
                average_total_payments=float(row['average_total_payments']) if 'average_total_payments' in row else 0,
                average_medicare_payments=float(row['average_medicare_payments']) if 'average_medicare_payments' in row else 0
            )
            session.add(procedure)
        
        await session.commit()
        print("Provider procedures loaded successfully!")

async def generate_ratings(async_session):
    """Generate mock ratings for each provider"""
    async with async_session() as session:
        # Clear existing ratings
        await session.execute(delete(ProviderRating))
        
        # Get all providers
        result = await session.execute(select(Provider.provider_id))
        provider_ids = [row[0] for row in result.fetchall()]
        
        print(f"Generating ratings for {len(provider_ids)} providers...")
        
        for provider_id in provider_ids:
            rating = random.uniform(3.0, 9.0)
            rating = round(rating, 1)
            
            provider_rating = ProviderRating(
                provider_id=provider_id,
                rating=rating
            )
            session.add(provider_rating)
        
        await session.commit()
        print("Ratings generated successfully!")

async def main():
    """Main ETL function"""
    print("Starting Healthcare Cost Navigator ETL...")
    
    # Create tables
    await create_tables()
    
    # Load data
    await load_cms_data()
    
    print("ETL completed!")

if __name__ == "__main__":
    asyncio.run(main())