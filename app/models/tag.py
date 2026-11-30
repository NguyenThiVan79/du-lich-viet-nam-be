from sqlalchemy import Column, Integer, VARCHAR
from app.database import Base


class Tag(Base):
    __tablename__ = "tags"

    id = Column(Integer, primary_key=True)
    name = Column(VARCHAR(100), nullable=False)
    slug = Column(VARCHAR(120), unique=True, nullable=False)
