from sqlalchemy import Column, Integer, String, Float, Text, Index
from sqlalchemy.ext.declarative import declarative_base

Base = declarative_base()

class Provider(Base):
    __tablename__ = "providers"
    
    id = Column(Integer, primary_key=True)
    provider_id = Column(String(50), unique=True, nullable=False)
    provider_name = Column(String(255), nullable=False)
    provider_city = Column(String(100))
    provider_state = Column(String(2))
    provider_zip_code = Column(String(10))
    ms_drg_definition = Column(Text)
    total_discharges = Column(Integer)
    average_covered_charges = Column(Float)
    average_total_payments = Column(Float)
    average_medicare_payments = Column(Float)
    
    # Add indexes for performance
    __table_args__ = (
        Index('idx_provider_zip', 'provider_zip_code'),
        Index('idx_ms_drg', 'ms_drg_definition'),
        Index('idx_charges', 'average_covered_charges'),
    )

class ProviderRating(Base):
    __tablename__ = "provider_ratings"
    
    id = Column(Integer, primary_key=True)
    provider_id = Column(String(50), nullable=False)
    rating = Column(Float, nullable=False)  # 1-10 scale