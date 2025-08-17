from sqlalchemy import Column, Integer, String, Float, Text, Index, ForeignKey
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
    ms_drg_definition = Column(Text)
    total_discharges = Column(Integer)
    average_covered_charges = Column(Float)
    average_total_payments = Column(Float)
    average_medicare_payments = Column(Float)
    
    # Relationship to ratings
    ratings = relationship("ProviderRating", back_populates="provider", cascade="all, delete-orphan")
    
    # Indexes for performance
    __table_args__ = (
        Index('idx_provider_zip', 'provider_zip_code'),
        Index('idx_ms_drg', 'ms_drg_definition'),
        Index('idx_charges', 'average_covered_charges'),
        Index('idx_state', 'provider_state'),
    )

class ProviderRating(Base):
    __tablename__ = "provider_ratings"
    
    id = Column(Integer, primary_key=True)
    provider_id = Column(String(50), ForeignKey('providers.provider_id'), nullable=False, index=True)
    rating = Column(Float, nullable=False)  # 1-10 scale
    
    # Relationship to provider
    provider = relationship("Provider", back_populates="ratings")
    
    __table_args__ = (
        Index('idx_rating', 'rating'),
    )

