
from pydantic import BaseModel, ConfigDict, Field
from typing import Optional
from app.schemas.content import ContentInput
from app.schemas.destination import PublicDestinationResponse


class CategoryCreate(ContentInput):
    name: str = Field(..., min_length=1, max_length=100)
    slug: str = Field(..., min_length=1, max_length=120, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    description: Optional[str] = None
    image: Optional[str] = None


class CategoryUpdate(ContentInput):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    slug: Optional[str] = Field(None, min_length=1, max_length=120, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    description: Optional[str] = None
    image: Optional[str] = None
    is_active: Optional[bool] = None


class CategoryResponse(BaseModel):
    id: int
    name: str
    slug: str
    description: Optional[str] = None
    image: Optional[str] = None
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


class PublicCategoryResponse(BaseModel):
    id: int
    name: str
    slug: str
    description: Optional[str] = None
    image: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class CategoryDetailResponse(PublicCategoryResponse):
    destinations: list[PublicDestinationResponse]
