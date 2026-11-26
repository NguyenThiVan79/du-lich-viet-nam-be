
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import or_

from pydantic import BaseModel

from app.database import get_db
from app.models.user import User
from app.models.role import Role
from app.schemas.user import UserResponse
from app.routers.auth import get_current_admin


router = APIRouter()


# Schema cập nhật trạng thái tài khoản
class UserStatusUpdate(BaseModel):
    is_active: bool


# ==========================================
# 1. API LẤY DANH SÁCH NGƯỜI DÙNG
# ==========================================
@router.get(
    "/admin/users",
    response_model=list[UserResponse]
)
def get_users(
    search: str = Query(default="", description="Tìm theo tên, username hoặc email"),
    db: Session = Depends(get_db),
    current_admin: User = Depends(get_current_admin)
):
    query = db.query(User)

    if search.strip():
        keyword = f"%{search.strip()}%"

        query = query.filter(
            or_(
                User.full_name.ilike(keyword),
                User.username.ilike(keyword),
                User.email.ilike(keyword)
            )
        )

    users = query.order_by(User.id.desc()).all()

    return users


# ==========================================
# 2. API XEM CHI TIẾT NGƯỜI DÙNG
# ==========================================
@router.get(
    "/admin/users/{user_id}",
    response_model=UserResponse
)
def get_user_detail(
    user_id: int,
    db: Session = Depends(get_db),
    current_admin: User = Depends(get_current_admin)
):
    user = db.query(User).filter(
        User.id == user_id
    ).first()

    if user is None:
        raise HTTPException(
            status_code=404,
            detail="Không tìm thấy người dùng"
        )

    return user


# ==========================================
# 3. API KHÓA / MỞ KHÓA TÀI KHOẢN
# ==========================================
@router.patch(
    "/admin/users/{user_id}/status",
    response_model=UserResponse
)
def update_user_status(
    user_id: int,
    request: UserStatusUpdate,
    db: Session = Depends(get_db),
    current_admin: User = Depends(get_current_admin)
):
    user = db.query(User).filter(
        User.id == user_id
    ).first()

    if user is None:
        raise HTTPException(
            status_code=404,
            detail="Không tìm thấy người dùng"
        )

    # Không cho Admin tự khóa tài khoản của mình
    if user.id == current_admin.id and not request.is_active:
        raise HTTPException(
            status_code=400,
            detail="Bạn không thể tự khóa tài khoản của mình"
        )

    # Không cho khóa Admin cuối cùng còn hoạt động
    if (
        user.role_info
        and user.role_info.name == "admin"
        and user.is_active
        and not request.is_active
    ):
        active_admin_count = (
            db.query(User)
            .join(Role, User.role_id == Role.id)
            .filter(
                Role.name == "admin",
                User.is_active == True
            )
            .count()
        )

        if active_admin_count <= 1:
            raise HTTPException(
                status_code=400,
                detail="Không thể khóa Admin cuối cùng đang hoạt động"
            )

    user.is_active = request.is_active

    db.commit()
    db.refresh(user)

    return user
