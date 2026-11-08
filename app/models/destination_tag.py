from sqlalchemy import Column, Integer, ForeignKey
from app.database import Base


class DestinationTag(Base):
    __tablename__ = "destination_tags"

    destination_id = Column(
        Integer,
        ForeignKey("destinations.id", ondelete="CASCADE"),
        primary_key=True
    )
    tag_id = Column(
        Integer,
        ForeignKey("tags.id", ondelete="CASCADE"),
        primary_key=True
    )
