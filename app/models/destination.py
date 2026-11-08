from sqlalchemy import Column, Integer, String, Text, Boolean, DateTime, ForeignKey
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from app.database import Base


class Destination(Base):
    __tablename__ = "destinations"

    id = Column(Integer, primary_key=True, index=True)
    category_id = Column(Integer, ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False)
    province_id = Column(Integer, ForeignKey("provinces.id", ondelete="RESTRICT"), nullable=False)
    name = Column(String(200), nullable=False)
    slug = Column(String(220), unique=True, nullable=False)
    address = Column(Text, nullable=True)
    description = Column(Text, nullable=True)
    content = Column(Text, nullable=True)
    image = Column(Text, nullable=True)
    is_featured = Column(Boolean, nullable=False, default=False)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now())

    category = relationship("Category")
    province = relationship("Province")
    images = relationship(
        "DestinationImage",
        back_populates="destination",
        cascade="all, delete-orphan"
    )
