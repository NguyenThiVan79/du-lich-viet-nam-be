
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy.orm import joinedload
from typing import Literal
from sqlalchemy.exc import IntegrityError

from pydantic import BaseModel

from app.database import get_db
from app.models.user import User
from app.models.role import Role
from app.schemas.user import UserResponse, UserProfileUpdate
from app.routers.auth import get_current_admin, get_current_user
from app.schemas.pagination import PageResponse
from app.services.pagination import PageNumber, PageSize, Search, search_query, paginate


router = APIRouter()


@router.patch("/users/me", response_model=UserResponse)
def update_profile(request: UserProfileUpdate, db: Session = Depends(get_db),
                   current_user: User = Depends(get_current_user)):
    changes = request.model_dump(exclude_unset=True)
    if "username" in changes and db.query(User).filter(
        User.username == changes["username"], User.id != current_user.id,
    ).first() is not None:
        raise HTTPException(status_code=409, detail="Tên đăng nhập đã tồn tại")
    for key, value in changes.items():
        setattr(current_user, key, value)
    try:
        db.commit()
        db.refresh(current_user)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Tên đăng nhập đã tồn tại")
    return current_user


# Schema cập nhật trạng thái tài khoản
class UserStatusUpdate(BaseModel):
    is_active: bool


# ==========================================
# 1. API LẤY DANH SÁCH NGƯỜI DÙNG
# ==========================================
@router.get(
    "/admin/users",
    response_model=PageResponse[UserResponse]
)
def get_users(
    search: Search = "",
    db: Session = Depends(get_db),
    current_admin: User = Depends(get_current_admin),
    page: PageNumber = 1, page_size: PageSize = 10,
    is_active: bool | None = None, role: Literal["user", "admin"] | None = None,
):
    query = search_query(db.query(User).options(joinedload(User.role_info)), search,
                         User.full_name, User.username, User.email)
    if is_active is not None:
        query = query.filter(User.is_active == is_active)
    if role is not None:
        query = query.join(Role, User.role_id == Role.id).filter(Role.name == role)
    return paginate(query.order_by(User.id.desc()), page, page_size)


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
