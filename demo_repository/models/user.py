from sqlalchemy import Column, String, Integer, DateTime
from datetime import datetime
from database import Base

class User(Base):
    """Persistent user entity representing registered accounts."""
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(50), unique=True, index=True, nullable=False)
    email = Column(String(120), unique=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
