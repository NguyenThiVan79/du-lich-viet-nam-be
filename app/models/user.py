
from sqlalchemy import (
    Column, Integer, VARCHAR, Boolean, DateTime, ForeignKey
)
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship

from app.database import Base
from app.models.role import Role

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)

    full_name = Column(VARCHAR(100), nullable=False)

    username = Column(
        VARCHAR(50),
        unique=True,
        nullable=False,
        index=True
    )

    email = Column(
        VARCHAR(150),
        unique=True,
        nullable=False,
        index=True
    )

    hashed_password = Column(VARCHAR(), nullable=False)

    # Phân quyền: user hoặc admin
    role_id = Column(
        Integer,
        ForeignKey("roles.id"),
        nullable=False
    )

    role_info = relationship("Role")

    is_active = Column(Boolean, default=True, nullable=False)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )
