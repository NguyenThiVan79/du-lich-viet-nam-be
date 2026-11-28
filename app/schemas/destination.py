
from pydantic import BaseModel, ConfigDict, Field
from typing import Optional
from app.schemas.content import ContentInput


class DestinationCreate(ContentInput):
    category_id: int = Field(..., gt=0)
    province_id: int = Field(..., gt=0)

    name: str = Field(..., min_length=1, max_length=200)
    slug: str = Field(..., min_length=1, max_length=220, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")

    address: Optional[str] = None
    description: Optional[str] = None
    content: Optional[str] = None
    image: Optional[str] = None

    is_featured: bool = False


class DestinationUpdate(ContentInput):
    category_id: Optional[int] = Field(None, gt=0)
    province_id: Optional[int] = Field(None, gt=0)

    name: Optional[str] = Field(None, min_length=1, max_length=200)
    slug: Optional[str] = Field(None, min_length=1, max_length=220, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")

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


class PublicLocation(BaseModel):
    id: int
    name: str
    slug: str

    model_config = ConfigDict(from_attributes=True)


class PublicDestinationResponse(BaseModel):
    id: int
    name: str
    slug: str
    address: Optional[str] = None
    description: Optional[str] = None
    content: Optional[str] = None
    image: Optional[str] = None
    is_featured: bool
    category: PublicLocation
    province: PublicLocation

    model_config = ConfigDict(from_attributes=True)


class DestinationSearchResponse(BaseModel):
    items: list[PublicDestinationResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
