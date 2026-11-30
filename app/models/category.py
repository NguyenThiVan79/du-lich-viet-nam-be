from sqlalchemy import Column, Integer, VARCHAR, Text, Boolean, DateTime, true
from sqlalchemy.sql import func
from app.database import Base


class Category(Base):
    __tablename__ = "categories"

    id = Column(Integer, primary_key=True)
    name = Column(VARCHAR(100), nullable=False)
    slug = Column(VARCHAR(120), unique=True, nullable=False)
    description = Column(Text, nullable=True)
    image = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True, server_default=true())
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now())
