
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.destination import Destination

router = APIRouter()


@router.get("/destinations")
def get_destinations(db: Session = Depends(get_db)):
    destinations = (
        db.query(Destination)
        .filter(Destination.is_active == True)
        .order_by(Destination.id.asc())
        .all()
    )

    return [
        {
            "id": destination.id,
            "name": destination.name,
            "slug": destination.slug,
            "address": destination.address,
            "description": destination.description,
            "content": destination.content,
            "image": destination.image,
            "is_featured": destination.is_featured,
            "category": {
                "id": destination.category.id,
                "name": destination.category.name
            },
            "province": {
                "id": destination.province.id,
                "name": destination.province.name
            }
        }
        for destination in destinations
    ]
