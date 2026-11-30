from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.favorite import Favorite
from app.models.destination import Destination
from app.models.user import User
from app.routers.auth import get_current_user
from app.routers.destination import public_destinations_query
from app.schemas.destination import DestinationSearchResponse

router = APIRouter()


class FavoriteState(BaseModel):
    is_favorite: bool


def require_public_destination(db, destination_id):
    if public_destinations_query(db).filter(Destination.id == destination_id).first() is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy địa điểm du lịch")


def own_favorite(db, user_id, destination_id):
    return db.query(Favorite).filter(
        Favorite.user_id == user_id, Favorite.destination_id == destination_id,
    )


@router.get("/favorites", response_model=DestinationSearchResponse)
def list_favorites(
    db: Session = Depends(get_db), current_user: User = Depends(get_current_user),
    page: Annotated[int, Query(ge=1, le=1000000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=48)] = 8,
):
    query = public_destinations_query(db).join(
        Favorite, Favorite.destination_id == Destination.id,
    ).filter(Favorite.user_id == current_user.id)
    total = query.count()
    total_pages = (total + page_size - 1) // page_size
    page = min(page, max(total_pages, 1))
    items = query.order_by(Favorite.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return {"items": items, "total": total, "page": page,
            "page_size": page_size, "total_pages": total_pages}


@router.get("/favorites/{destination_id}", response_model=FavoriteState)
def favorite_status(destination_id: int, db: Session = Depends(get_db),
                    current_user: User = Depends(get_current_user)):
    require_public_destination(db, destination_id)
    return {"is_favorite": own_favorite(db, current_user.id, destination_id).first() is not None}


@router.put("/favorites/{destination_id}", response_model=FavoriteState)
def save_favorite(destination_id: int, db: Session = Depends(get_db),
                  current_user: User = Depends(get_current_user)):
    require_public_destination(db, destination_id)
    if own_favorite(db, current_user.id, destination_id).first() is None:
        db.add(Favorite(user_id=current_user.id, destination_id=destination_id))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            # Concurrent saves are successful only when the same favorite now exists.
            if own_favorite(db, current_user.id, destination_id).first() is None:
                raise
    return {"is_favorite": True}


@router.delete("/favorites/{destination_id}", status_code=204)
def remove_favorite(destination_id: int, db: Session = Depends(get_db),
                    current_user: User = Depends(get_current_user)):
    # Allow removing a saved place even after it has been hidden.
    own_favorite(db, current_user.id, destination_id).delete(synchronize_session=False)
    db.commit()
    return Response(status_code=204)
