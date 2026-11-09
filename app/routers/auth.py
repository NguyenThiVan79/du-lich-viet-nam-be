import traceback
import os
import jwt

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from dotenv import load_dotenv

from app.database import get_db
from app.models.user import User
from app.models.role import Role
from app.schemas.user import (
    UserRegister,
    UserLogin,
    UserResponse,
    TokenResponse
)

from app.services.auth_service import (
    hash_password,
    verify_password,
    create_access_token
)

load_dotenv()

router = APIRouter()

oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="/api/auth/login"
)

SECRET_KEY = os.getenv("JWT_SECRET_KEY")
ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")


# API ĐĂNG KÝ
@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED
)
def register(
    user_data: UserRegister,
    db: Session = Depends(get_db)
):
    # 1. Kiểm tra tài khoản đã tồn tại
    existing_user = db.query(User).filter(
        (User.email == user_data.email) |
        (User.username == user_data.username)
    ).first()

    if existing_user:
        raise HTTPException(
            status_code=400,
            detail="Email hoặc tên đăng nhập đã tồn tại"
        )

    # 2. Tìm vai trò user trong bảng roles
    default_role = db.query(Role).filter(
        Role.name == "user"
    ).first()

    if default_role is None:
        raise HTTPException(
            status_code=500,
            detail="Không tìm thấy vai trò user trong bảng roles"
        )

    # 3. Kiểm tra ID vai trò
    if default_role.id is None:
        raise HTTPException(
            status_code=500,
            detail="ID vai trò user không hợp lệ"
        )

    print("ROLE USER ID:", default_role.id)

    # 4. Tạo tài khoản mới
    new_user = User(
        full_name=user_data.full_name,
        username=user_data.username,
        email=str(user_data.email),
        hashed_password=hash_password(user_data.password),
        role_id=default_role.id
    )

    try:
        db.add(new_user)
        db.commit()
        db.refresh(new_user)

    except IntegrityError as e:
        db.rollback()

        print("REGISTER ERROR:", repr(e.orig))

        raise HTTPException(
            status_code=400,
            detail="Không thể lưu tài khoản. Hãy kiểm tra lỗi Backend."
        )

    return new_user



# API ĐĂNG NHẬP
@router.post(
    "/login",
    response_model=TokenResponse
)
def login(
    login_data: UserLogin,
    db: Session = Depends(get_db)
):
    user = db.query(User).filter(
        User.email == login_data.email
    ).first()

    if not user or not verify_password(
        login_data.password,
        user.hashed_password
    ):
        raise HTTPException(
            status_code=401,
            detail="Email hoặc mật khẩu không chính xác"
        )

    if not user.is_active:
        raise HTTPException(
            status_code=403,
            detail="Tài khoản đã bị khóa"
        )

    access_token = create_access_token({
        "sub": str(user.id)
    })

    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": user
    }


# XÁC THỰC TOKEN
def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db)
):
    credentials_exception = HTTPException(
        status_code=401,
        detail="Token không hợp lệ hoặc đã hết hạn",
        headers={"WWW-Authenticate": "Bearer"}
    )

    try:
        if not SECRET_KEY:
            raise credentials_exception

        payload = jwt.decode(
            token,
            SECRET_KEY,
            algorithms=[ALGORITHM]
        )

        user_id = payload.get("sub")

        if user_id is None:
            raise credentials_exception

    except jwt.InvalidTokenError:
        raise credentials_exception

    user = db.query(User).filter(
        User.id == int(user_id)
    ).first()

    if user is None or not user.is_active:
        raise credentials_exception

    return user


# API LẤY THÔNG TIN NGƯỜI ĐANG ĐĂNG NHẬP
@router.get(
    "/me",
    response_model=UserResponse
)
def get_me(
    current_user: User = Depends(get_current_user)
):
    return current_user

# KIỂM TRA QUYỀN ADMIN
def get_current_admin(current_user: User = Depends(get_current_user)):
    if current_user.role_info is None or current_user.role_info.name != "admin":
        raise HTTPException(
            status_code=403,
            detail="Bạn không có quyền truy cập chức năng này"
        )
    return current_user
