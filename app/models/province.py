from sqlalchemy import Column, Integer, VARCHAR, DateTime
from sqlalchemy.sql import func
from app.database import Base


class Province(Base):
    __tablename__ = "provinces"

    id = Column(Integer, primary_key=True)
    name = Column(VARCHAR(100), nullable=False)
    slug = Column(VARCHAR(120), unique=True, nullable=False)
    region = Column(VARCHAR(50), nullable=True)
    created_at = Column(DateTime, server_default=func.now())
