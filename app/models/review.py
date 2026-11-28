from sqlalchemy import (
    Column, Integer, Text, Boolean, DateTime, ForeignKey,
    CheckConstraint, UniqueConstraint, Index, true,
)
from sqlalchemy.sql import func
from app.database import Base


class Review(Base):
    __tablename__ = "reviews"

    __table_args__ = (
        Index("idx_reviews_destination", "destination_id"),
        CheckConstraint("rating BETWEEN 1 AND 5", name="reviews_rating_check"),
        UniqueConstraint("user_id", "destination_id", name="uq_reviews_user_destination"),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    destination_id = Column(Integer, ForeignKey("destinations.id", ondelete="CASCADE"), nullable=False)
    rating = Column(Integer, nullable=False)
    comment = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True, server_default=true())
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now())
