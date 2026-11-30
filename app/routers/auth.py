import traceback
import os
import jwt
import hashlib
import secrets
import smtplib
import ssl
import hmac

# from datetime import datetime, timezone
from datetime import datetime, timezone, timedelta
from email.message import EmailMessage

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from dotenv import load_dotenv

from app.database import get_db
from app.models.user import User
from app.models.role import Role
from app.models.password_reset_token import PasswordResetToken

from app.schemas.user import (
    ForgotPasswordRequest,
    ResetPasswordRequest,
    ChangePasswordRequest,
)
from app.schemas.user import (
    UserRegister,
    UserLogin,
    UserResponse,
    TokenResponse
)

from app.services.auth_service import (
    hash_password,
    verify_password,
    create_access_token,
    password_fingerprint,
)

load_dotenv()

router = APIRouter()

security = HTTPBearer()

SECRET_KEY = os.getenv("JWT_SECRET_KEY")
ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")

def send_password_reset_email(to_email: str, reset_link: str):
    smtp_host = os.getenv("SMTP_HOST")
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    smtp_user = os.getenv("SMTP_USER")
    smtp_password = os.getenv("SMTP_PASSWORD")
    from_email = os.getenv("SMTP_FROM", smtp_user)

    if not all([smtp_host, smtp_user, smtp_password, from_email]):
        raise RuntimeError("Chưa cấu hình SMTP trong file .env")

    message = EmailMessage()
    message["Subject"] = "Đặt lại mật khẩu - Du Lịch Việt Nam"
    message["From"] = from_email
    message["To"] = to_email

    message.set_content(
        f"""
Xin chào!

Bạn vừa yêu cầu đặt lại mật khẩu cho tài khoản trên website Du Lịch Việt Nam.

Vui lòng truy cập đường dẫn sau để tạo mật khẩu mới:

{reset_link}

Đường dẫn có hiệu lực trong 30 phút và chỉ sử dụng được một lần.

Nếu bạn không thực hiện yêu cầu này, hãy bỏ qua email.

Trân trọng,
Du Lịch Việt Nam
"""
    )

    if smtp_port == 465:
        with smtplib.SMTP_SSL(
            smtp_host,
            smtp_port,
            context=ssl.create_default_context(),
            timeout=20
        ) as server:
            server.login(smtp_user, smtp_password)
            server.send_message(message)
    else:
        with smtplib.SMTP(
            smtp_host,
            smtp_port,
            timeout=20
        ) as server:
            server.starttls(context=ssl.create_default_context())
            server.login(smtp_user, smtp_password)
            server.send_message(message)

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
        "sub": str(user.id),
        "pwd": password_fingerprint(user.hashed_password),
    })

    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": user
    }


# XÁC THỰC TOKEN
def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db)
):
    credentials_exception = HTTPException(
        status_code=401,
        detail="Token không hợp lệ hoặc đã hết hạn",
        headers={"WWW-Authenticate": "Bearer"}
    )

    try:
        token = credentials.credentials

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

        user_id = int(user_id)
        if user_id <= 0:
            raise credentials_exception

    except (jwt.InvalidTokenError, ValueError, TypeError):
        raise credentials_exception

    user = db.query(User).filter(
        User.id == user_id
    ).first()

    if user is None or not user.is_active:
        raise credentials_exception

    fingerprint = payload.get("pwd")
    if not isinstance(fingerprint, str) or not hmac.compare_digest(
        fingerprint, password_fingerprint(user.hashed_password)
    ):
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


@router.post("/change-password")
def change_password(
    request: ChangePasswordRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # Reload after acquiring the lock so simultaneous requests cannot reuse an old password.
    user = db.query(User).filter(User.id == current_user.id).populate_existing().with_for_update().first()
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Vui lòng đăng nhập lại")
    if not verify_password(request.current_password, user.hashed_password):
        # A wrong current password must not invalidate the user's valid login session.
        raise HTTPException(status_code=400, detail="Mật khẩu hiện tại không chính xác")
    try:
        user.hashed_password = hash_password(request.new_password)
        db.query(PasswordResetToken).filter(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.used_at.is_(None),
        ).update({"used_at": datetime.now(timezone.utc)}, synchronize_session=False)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Không thể đổi mật khẩu. Vui lòng thử lại.")
    return {"message": "Đổi mật khẩu thành công. Vui lòng đăng nhập lại bằng mật khẩu mới."}

# API QUÊN MẬT KHẨU
@router.post("/forgot-password")
def forgot_password(
    request: ForgotPasswordRequest,
    db: Session = Depends(get_db)
):
    message = (
        "Nếu email tồn tại trong hệ thống, "
        "bạn sẽ nhận được hướng dẫn đặt lại mật khẩu."
    )

    user = db.query(User).filter(
        User.email == str(request.email),
        User.is_active == True
    ).first()

    # Không tiết lộ email có tồn tại hay không
    if user is None:
        return {"message": message}

    # Tạo token ngẫu nhiên
    raw_token = secrets.token_urlsafe(32)

    # Chỉ lưu token đã băm vào database
    token_hash = hashlib.sha256(
        raw_token.encode("utf-8")
    ).hexdigest()

    now = datetime.now(timezone.utc)

    try:
        # Vô hiệu hóa các token cũ chưa sử dụng
        db.query(PasswordResetToken).filter(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.used_at.is_(None)
        ).update(
            {"used_at": now},
            synchronize_session=False
        )

        reset_token = PasswordResetToken(
            user_id=user.id,
            token_hash=token_hash,
            expires_at=now + timedelta(minutes=30)
        )

        db.add(reset_token)
        db.commit()

    except Exception:
        db.rollback()
        traceback.print_exc()
        raise HTTPException(
            status_code=500,
            detail="Không thể tạo yêu cầu đặt lại mật khẩu"
        )

    # Tạo đường dẫn gửi đến email
    frontend_url = os.getenv(
        "FRONTEND_URL",
        "http://localhost:5173"
    ).rstrip("/")

    reset_link = (
        f"{frontend_url}/reset-password?token={raw_token}"
    )

    try:
        send_password_reset_email(
            str(request.email),
            reset_link
        )
    except Exception:
        # Không tiết lộ lỗi gửi email hoặc sự tồn tại của tài khoản
        traceback.print_exc()

    return {"message": message}


# API ĐẶT LẠI MẬT KHẨU
@router.post("/reset-password")
def reset_password(
    request: ResetPasswordRequest,
    db: Session = Depends(get_db)
):
    now = datetime.now(timezone.utc)

    # Băm token nhận được từ đường dẫn
    token_hash = hashlib.sha256(
        request.token.encode("utf-8")
    ).hexdigest()

    # Kiểm tra token, thời hạn và trạng thái sử dụng
    reset_record = db.query(PasswordResetToken).filter(
        PasswordResetToken.token_hash == token_hash,
        PasswordResetToken.used_at.is_(None),
        PasswordResetToken.expires_at > now
    ).first()

    if reset_record is None:
        raise HTTPException(
            status_code=400,
            detail="Liên kết đặt lại mật khẩu không hợp lệ hoặc đã hết hạn"
        )

    user = db.query(User).filter(
        User.id == reset_record.user_id
    ).first()

    if user is None or not user.is_active:
        raise HTTPException(
            status_code=400,
            detail="Không thể đặt lại mật khẩu cho tài khoản này"
        )

    try:
        # Cập nhật mật khẩu mới
        user.hashed_password = hash_password(
            request.new_password
        )

        # Đánh dấu token đã sử dụng
        reset_record.used_at = now

        # Vô hiệu hóa các token còn lại của tài khoản
        db.query(PasswordResetToken).filter(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.used_at.is_(None)
        ).update(
            {"used_at": now},
            synchronize_session=False
        )

        db.commit()

    except Exception:
        db.rollback()
        traceback.print_exc()
        raise HTTPException(
            status_code=500,
            detail="Không thể cập nhật mật khẩu"
        )

    return {
        "message": "Đặt lại mật khẩu thành công. Bạn có thể đăng nhập bằng mật khẩu mới."
    }
