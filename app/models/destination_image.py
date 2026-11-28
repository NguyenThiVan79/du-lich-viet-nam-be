from sqlalchemy import Column, Integer, Text, Boolean, DateTime, ForeignKey, false, text
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from app.database import Base


class DestinationImage(Base):
    __tablename__ = "destination_images"

    id = Column(Integer, primary_key=True)
    destination_id = Column(Integer, ForeignKey("destinations.id", ondelete="CASCADE"), nullable=False)
    image_url = Column(Text, nullable=False)
    is_thumbnail = Column(Boolean, nullable=False, default=False, server_default=false())
    display_order = Column(Integer, default=0, server_default=text("0"))
    created_at = Column(DateTime, server_default=func.now())

    destination = relationship("Destination", back_populates="images")
