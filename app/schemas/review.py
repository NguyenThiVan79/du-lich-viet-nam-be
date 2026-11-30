from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, BeforeValidator


def trim_comment(value):
    if isinstance(value, str):
        return value.strip() or None
    return value


class ReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rating: int = Field(ge=1, le=5, strict=True)
    comment: Annotated[str | None, BeforeValidator(trim_comment)] = Field(default=None, max_length=2000)


class ReviewResponse(BaseModel):
    id: int
    rating: int
    comment: str | None
    author_name: str
    created_at: datetime
    updated_at: datetime


class OwnReviewResponse(ReviewResponse):
    is_active: bool


class ReviewPage(BaseModel):
    items: list[ReviewResponse]
    total: int
    average_rating: float | None
    page: int
    page_size: int
    total_pages: int


class AdminReviewResponse(OwnReviewResponse):
    destination_id: int
    destination_name: str
    destination_slug: str


class AdminReviewPage(BaseModel):
    items: list[AdminReviewResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class ReviewStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_active: bool
