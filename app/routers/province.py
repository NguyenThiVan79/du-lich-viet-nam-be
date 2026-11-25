
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.province import Province

router = APIRouter()


@router.get("/provinces")
def get_provinces(db: Session = Depends(get_db)):
    provinces = (
        db.query(Province)
        .order_by(Province.id.asc())
        .all()
    )

    return [
        {
            "id": province.id,
            "name": province.name
        }
        for province in provinces
    ]
