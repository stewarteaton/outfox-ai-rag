from sqlalchemy import Column, Integer, String, Float, Text, Index, ForeignKey, UniqueConstraint
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship

Base = declarative_base()

class Provider(Base):
    __tablename__ = "providers"
    
    id = Column(Integer, primary_key=True)
    provider_id = Column(String(50), unique=True, nullable=False, index=True)
    provider_name = Column(String(255), nullable=False)
    provider_city = Column(String(100))
    provider_state = Column(String(2))
    provider_zip_code = Column(String(10))
    
    # Add these new fields for radius search
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    
    # Relationships
    procedures = relationship("ProviderProcedure", back_populates="provider")
    ratings = relationship("ProviderRating", back_populates="provider")
    
    __table_args__ = (
        Index('idx_provider_zip', 'provider_zip_code'),
        Index('idx_provider_state', 'provider_state'),
        Index('idx_coordinates', 'latitude', 'longitude'),  # New spatial index
    )

class DRG(Base):
    __tablename__ = "drgs"
    
    id = Column(Integer, primary_key=True)
    drg_code = Column(String(10), unique=True, nullable=False, index=True)
    drg_description = Column(Text, nullable=False)
    
    # Relationships
    procedures = relationship("ProviderProcedure", back_populates="drg")
    
    __table_args__ = (
        Index('idx_drg_code', 'drg_code'),
        Index('idx_drg_description', 'drg_description'),
    )

class ProviderProcedure(Base):
    __tablename__ = "provider_procedures"
    
    id = Column(Integer, primary_key=True)
    provider_id = Column(String(50), ForeignKey('providers.provider_id'), nullable=False, index=True)
    drg_code = Column(String(10), ForeignKey('drgs.drg_code'), nullable=False, index=True)
    
    # Pricing and volume data (unique per provider-DRG combination)
    total_discharges = Column(Integer)
    average_covered_charges = Column(Float)
    average_total_payments = Column(Float)
    average_medicare_payments = Column(Float)
    
    # Simple quality rating (DRG-specific)
    quality_rating = Column(Float)  # 1-10 scale, higher is better
    
    # Relationships
    provider = relationship("Provider", back_populates="procedures")
    drg = relationship("DRG", back_populates="procedures")
    
    # Composite unique constraint
    __table_args__ = (
        UniqueConstraint('provider_id', 'drg_code', name='uq_provider_drg'),
        Index('idx_provider_drg', 'provider_id', 'drg_code'),
        Index('idx_charges', 'average_covered_charges'),
        Index('idx_payments', 'average_total_payments'),
        Index('idx_quality', 'quality_rating'),  # For quality-based searches
    )

class ProviderRating(Base):
    __tablename__ = "provider_ratings"
    
    id = Column(Integer, primary_key=True)
    provider_id = Column(String(50), ForeignKey('providers.provider_id'), nullable=False, index=True)
    rating = Column(Float, nullable=False)  # 1-10 scale
    
    provider = relationship("Provider", back_populates="ratings")
    
    __table_args__ = (
        Index('idx_rating', 'rating'),
    )

