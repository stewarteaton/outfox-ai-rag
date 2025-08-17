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

from app.models import Base, Provider, ProviderRating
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
        # Try different encodings for the CSV file
        print("Reading CMS data...")
        df = None
        
        # Try different encodings
        encodings = ['utf-8', 'latin-1', 'cp1252', 'iso-8859-1']
        
        for encoding in encodings:
            try:
                print(f"Trying encoding: {encoding}")
                df = pd.read_csv('data/sample_prices_ny.csv', encoding=encoding)
                print(f"Successfully read with {encoding} encoding")
                break
            except UnicodeDecodeError:
                print(f"Failed with {encoding} encoding, trying next...")
                continue
        
        if df is None:
            raise Exception("Could not read CSV file with any encoding")
        
        print(f"Loaded {len(df)} rows from CSV")
        print("Columns:", df.columns.tolist())
        
        # Clean and prepare the data
        print("Cleaning data...")
        df = clean_cms_data(df)
        
        # Load providers with complete data
        print("Loading providers with complete data...")
        await load_providers_complete(df, async_session)
        
        # Generate and load ratings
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
        'Rndrng_Prvdr_St': 'provider_street',
        'Rndrng_Prvdr_State_Abrvtn': 'provider_state',
        'Rndrng_Prvdr_Zip5': 'provider_zip_code',
        'DRG_Cd': 'drg_code',
        'DRG_Desc': 'ms_drg_definition',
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
    
    # Clean numeric columns
    numeric_columns = ['total_discharges', 'average_covered_charges', 'average_total_payments', 'average_medicare_payments']
    for col in numeric_columns:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors='coerce').fillna(0)
    
    # Clean text columns
    text_columns = ['ms_drg_definition']
    for col in text_columns:
        if col in df.columns:
            df[col] = df[col].astype(str).fillna('Unknown DRG')
    
    print(f"Cleaned data shape: {df.shape}")
    
    # Show sample of cleaned data
    print("\nSample of cleaned data:")
    if 'provider_id' in df.columns:
        print("Provider ID sample:", df['provider_id'].head().tolist())
    if 'ms_drg_definition' in df.columns:
        print("DRG sample:", df['ms_drg_definition'].head().tolist())
    if 'average_covered_charges' in df.columns:
        print("Charges sample:", df['average_covered_charges'].head().tolist())
    
    return df

async def load_providers_complete(df, async_session):
    """Load complete provider data including procedures and charges"""
    async with async_session() as session:
        # First, clear existing data in the correct order (child tables first)
        print("Clearing existing data...")
        
        # Delete ratings first (child table)
        await session.execute(delete(ProviderRating))
        print("Cleared provider_ratings table")
        
        # Then delete providers (parent table)
        await session.execute(delete(Provider))
        print("Cleared providers table")
        
        await session.commit()
        print("All existing data cleared")
        
        # Get all unique providers with their procedure data
        # Group by provider and aggregate procedure data
        provider_data = []
        
        for provider_id in df['provider_id'].unique():
            provider_rows = df[df['provider_id'] == provider_id]
            
            # Get basic provider info from first row
            first_row = provider_rows.iloc[0]
            
            # Aggregate procedure data
            total_procedures = len(provider_rows)
            avg_charges = provider_rows['average_covered_charges'].mean() if 'average_covered_charges' in provider_rows.columns else 0
            avg_payments = provider_rows['average_total_payments'].mean() if 'average_total_payments' in provider_rows.columns else 0
            avg_medicare = provider_rows['average_medicare_payments'].mean() if 'average_medicare_payments' in provider_rows.columns else 0
            
            # Get a sample DRG description
            sample_drg = provider_rows['ms_drg_definition'].iloc[0] if 'ms_drg_definition' in provider_rows.columns else 'Unknown DRG'
            
            provider_data.append({
                'provider_id': str(provider_id),
                'provider_name': str(first_row.get('provider_name', 'Unknown Provider')),
                'provider_city': str(first_row.get('provider_city', 'Unknown City')),
                'provider_state': str(first_row.get('provider_state', 'NY')),
                'provider_zip_code': str(first_row.get('provider_zip_code', '00000')),
                'ms_drg_definition': str(sample_drg),
                'total_discharges': int(provider_rows['total_discharges'].sum()) if 'total_discharges' in provider_rows.columns else 0,
                'average_covered_charges': float(avg_charges),
                'average_total_payments': float(avg_payments),
                'average_medicare_payments': float(avg_medicare)
            })
        
        print(f"Prepared {len(provider_data)} providers with complete data")
        
        # Load all providers
        for provider_info in provider_data:
            provider = Provider(**provider_info)
            session.add(provider)
        
        await session.commit()
        print("Providers loaded successfully with complete data!")

async def generate_ratings(async_session):
    """Generate mock ratings for each provider"""
    async with async_session() as session:
        # Get all providers using ORM
        result = await session.execute(select(Provider.provider_id))
        provider_ids = [row[0] for row in result.fetchall()]
        
        print(f"Generating ratings for {len(provider_ids)} providers...")
        
        for provider_id in provider_ids:
            # Generate a realistic rating (1-10 scale)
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