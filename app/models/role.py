from sqlalchemy import Column, Integer, VARCHAR, Text
from app.database import Base


class Role(Base):
    __tablename__ = "roles"

    id = Column(Integer, primary_key=True)
    name = Column(VARCHAR(20), unique=True, nullable=False)
    description = Column(Text, nullable=True)
