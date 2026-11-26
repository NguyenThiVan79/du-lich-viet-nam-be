# /
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.database import Base, engine

# Import model để SQLAlchemy nhận diện bảng
from app.models.user import User

# Import routers
from app.routers import hello, auth
from app.routers import category, destination, province, user, statistics

app = FastAPI(
    title="Du Lich Viet Nam API",
    description="Backend website giới thiệu các địa điểm du lịch Việt Nam",
    version="1.0.0"
)


# Cấu hình CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Tạo bảng nếu chưa tồn tại
Base.metadata.create_all(bind=engine)


# Đăng ký router
app.include_router(
    hello.router,
    prefix="/api",
    tags=["Hello"]
)

app.include_router(
    auth.router,
    prefix="/api/auth",
    tags=["Authentication"]
)

app.include_router(
    category.router,
    prefix="/api",
    tags=["Categories"]
)

app.include_router(
    destination.router,
    prefix="/api",
    tags=["Destinations"]
)

app.include_router(
    province.router,
    prefix="/api",
    tags=["Provinces"]
)

app.include_router(
    user.router,
    prefix="/api",
    tags=["User Management"]
)

app.include_router(
    statistics.router,
    prefix="/api",
    tags=["Statistics"]
)

@app.get("/")
def root():
    return {
        "message": "Du Lich Viet Nam API is running"
    }

