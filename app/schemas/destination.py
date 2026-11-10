
from pydantic import BaseModel, ConfigDict, Field
from typing import Optional


class DestinationCreate(BaseModel):
    category_id: int = Field(..., gt=0)
    province_id: int = Field(..., gt=0)

    name: str = Field(..., min_length=1, max_length=200)
    slug: str = Field(..., min_length=1, max_length=220)

    address: Optional[str] = None
    description: Optional[str] = None
    content: Optional[str] = None
    image: Optional[str] = None

    is_featured: bool = False


class DestinationUpdate(BaseModel):
    category_id: Optional[int] = Field(None, gt=0)
    province_id: Optional[int] = Field(None, gt=0)

    name: Optional[str] = Field(None, min_length=1, max_length=200)
    slug: Optional[str] = Field(None, min_length=1, max_length=220)

    address: Optional[str] = None
    description: Optional[str] = None
    content: Optional[str] = None
    image: Optional[str] = None

    is_featured: Optional[bool] = None
    is_active: Optional[bool] = None


class DestinationResponse(BaseModel):
    id: int
    category_id: int
    province_id: int

    name: str
    slug: str

    address: Optional[str] = None
    description: Optional[str] = None
    content: Optional[str] = None
    image: Optional[str] = None

    is_featured: bool
    is_active: bool

    model_config = ConfigDict(from_attributes=True)
