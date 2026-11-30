from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.review import Review
from app.models.user import User
from app.models.destination import Destination
from app.routers.auth import get_current_user, get_current_admin
from app.routers.favorite import require_public_destination
from app.schemas.review import (
    ReviewInput, OwnReviewResponse, ReviewPage,
    AdminReviewResponse, AdminReviewPage, ReviewStatusUpdate,
)

router = APIRouter()
Page = Annotated[int, Query(ge=1, le=1000000)]
PageSize = Annotated[int, Query(ge=1, le=48)]


def serialize_review(review, author):
    return {"id": review.id, "rating": review.rating, "comment": review.comment,
            "author_name": author.full_name, "created_at": review.created_at,
            "updated_at": review.updated_at, "is_active": review.is_active}


def paginate(query, page, page_size):
    total = query.count()
    pages = (total + page_size - 1) // page_size
    page = min(page, max(1, pages))
    return {"total": total, "page": page, "page_size": page_size, "total_pages": pages}


def own_review(db, user_id, destination_id):
    return db.query(Review).filter(Review.user_id == user_id, Review.destination_id == destination_id)


@router.get("/destinations/{destination_id}/reviews", response_model=ReviewPage)
def list_reviews(destination_id: int, page: Page = 1, page_size: PageSize = 5,
                 db: Session = Depends(get_db)):
    require_public_destination(db, destination_id)
    query = db.query(Review, User).join(User, User.id == Review.user_id).filter(
        Review.destination_id == destination_id, Review.is_active.is_(True),
    )
    result = paginate(query, page, page_size)
    average = db.query(func.avg(Review.rating)).filter(
        Review.destination_id == destination_id, Review.is_active.is_(True),
    ).scalar()
    rows = query.order_by(Review.created_at.desc(), Review.id.desc()).offset(
        (result["page"] - 1) * page_size).limit(page_size).all()
    return {**result, "average_rating": round(float(average), 2) if average is not None else None,
            "items": [serialize_review(review, author) for review, author in rows]}


@router.get("/destinations/{destination_id}/reviews/me", response_model=OwnReviewResponse | None)
def get_own_review(destination_id: int, db: Session = Depends(get_db),
                   current_user: User = Depends(get_current_user)):
    require_public_destination(db, destination_id)
    review = own_review(db, current_user.id, destination_id).first()
    return serialize_review(review, current_user) if review else None


@router.put("/destinations/{destination_id}/reviews/me", response_model=OwnReviewResponse)
def save_review(destination_id: int, request: ReviewInput, db: Session = Depends(get_db),
                current_user: User = Depends(get_current_user)):
    require_public_destination(db, destination_id)
    review = own_review(db, current_user.id, destination_id).first()
    if review is None:
        review = Review(user_id=current_user.id, destination_id=destination_id,
                        **request.model_dump())
        db.add(review)
    else:
        review.rating = request.rating
        review.comment = request.comment
        review.updated_at = datetime.now(timezone.utc)
        # Editing never bypasses an administrator's moderation decision.
    try:
        db.commit()
        db.refresh(review)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Đánh giá đã thay đổi. Vui lòng tải lại và thử lại.")
    return serialize_review(review, current_user)


@router.delete("/destinations/{destination_id}/reviews/me", status_code=204)
def delete_review(destination_id: int, db: Session = Depends(get_db),
                  current_user: User = Depends(get_current_user)):
    own_review(db, current_user.id, destination_id).delete(synchronize_session=False)
    db.commit()
    return Response(status_code=204)


@router.get("/admin/reviews", response_model=AdminReviewPage)
def admin_list_reviews(page: Page = 1, page_size: PageSize = 10,
                       is_active: bool | None = None,
                       db: Session = Depends(get_db), current_admin=Depends(get_current_admin)):
    query = db.query(Review, User, Destination).join(User, User.id == Review.user_id).join(
        Destination, Destination.id == Review.destination_id)
    if is_active is not None:
        query = query.filter(Review.is_active == is_active)
    result = paginate(query, page, page_size)
    rows = query.order_by(Review.created_at.desc(), Review.id.desc()).offset(
        (result["page"] - 1) * page_size).limit(page_size).all()
    return {**result, "items": [
        {**serialize_review(review, author), "destination_id": destination.id,
         "destination_name": destination.name, "destination_slug": destination.slug}
        for review, author, destination in rows]}


@router.patch("/admin/reviews/{review_id}/status", response_model=AdminReviewResponse)
def moderate_review(review_id: int, request: ReviewStatusUpdate, db: Session = Depends(get_db),
                    current_admin=Depends(get_current_admin)):
    row = db.query(Review, User, Destination).join(User, User.id == Review.user_id).join(
        Destination, Destination.id == Review.destination_id).filter(Review.id == review_id).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy đánh giá")
    review, author, destination = row
    review.is_active = request.is_active
    review.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(review)
    return {**serialize_review(review, author), "destination_id": destination.id,
            "destination_name": destination.name, "destination_slug": destination.slug}
