
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.models.category import Category
from app.models.destination import Destination
from app.routers.auth import get_current_admin

router = APIRouter()


@router.get("/admin/statistics")
def get_admin_statistics(
    db: Session = Depends(get_db),
    current_admin: User = Depends(get_current_admin)
):
    # Thống kê người dùng
    total_users = db.query(User).count()

    active_users = db.query(User).filter(
        User.is_active.is_(True)
    ).count()

    inactive_users = db.query(User).filter(
        User.is_active.is_(False)
    ).count()

    # Thống kê địa điểm
    total_destinations = db.query(Destination).count()

    active_destinations = db.query(Destination).filter(
        Destination.is_active.is_(True)
    ).count()

    inactive_destinations = db.query(Destination).filter(
        Destination.is_active.is_(False)
    ).count()

    # Thống kê danh mục
    total_categories = db.query(Category).count()

    active_categories = db.query(Category).filter(
        Category.is_active.is_(True)
    ).count()

    inactive_categories = db.query(Category).filter(
        Category.is_active.is_(False)
    ).count()

    return {
        "users": {
            "total": total_users,
            "active": active_users,
            "inactive": inactive_users
        },
        "destinations": {
            "total": total_destinations,
            "active": active_destinations,
            "inactive": inactive_destinations
        },
        "categories": {
            "total": total_categories,
            "active": active_categories,
            "inactive": inactive_categories
        }
    }
