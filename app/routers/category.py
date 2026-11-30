from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.exc import IntegrityError

from app.database import get_db
from app.models.category import Category
from app.models.destination import Destination
from app.schemas.category import (
    CategoryCreate,
    CategoryUpdate,
    CategoryResponse,
    CategoryDetailResponse,
    PublicCategoryResponse,
)
from app.routers.auth import get_current_admin
from app.schemas.pagination import PageResponse
from app.services.pagination import PageNumber, PageSize, Search, search_query, paginate

router = APIRouter()


@router.get("/categories", response_model=list[PublicCategoryResponse])
def get_categories(db: Session = Depends(get_db)):
    categories = (
        db.query(Category)
        .filter(Category.is_active == True)
        .order_by(Category.id.asc())
        .all()
    )

    return [
        {
            "id": category.id,
            "name": category.name,
            "slug": category.slug,
            "description": category.description,
            "image": category.image
        }
        for category in categories
    ]


@router.get("/categories/{slug}", response_model=CategoryDetailResponse)
def get_category_detail(slug: str, db: Session = Depends(get_db)):
    # Keep links to the merged category usable without exposing a duplicate row.
    if slug == "danh-muc-sinh-thai":
        slug = "sinh-thai"
    category = db.query(Category).filter(
        Category.slug == slug, Category.is_active.is_(True)
    ).first()
    if category is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy danh mục du lịch")

    destinations = (
        db.query(Destination)
        .join(Category, Destination.category_id == Category.id)
        .options(joinedload(Destination.category), joinedload(Destination.province))
        .filter(Destination.category_id == category.id, Destination.is_active.is_(True), Category.is_active.is_(True))
        .order_by(Destination.is_featured.desc(), Destination.id.asc())
        .all()
    )
    return {
        "id": category.id,
        "name": category.name,
        "slug": category.slug,
        "description": category.description,
        "image": category.image,
        "destinations": destinations,
    }


@router.get(
    "/admin/categories",
    response_model=PageResponse[CategoryResponse]
)
def admin_get_categories(
    db: Session = Depends(get_db),
    current_admin=Depends(get_current_admin),
    page: PageNumber = 1, page_size: PageSize = 10, search: Search = "",
    is_active: bool | None = None,
):
    query = search_query(db.query(Category), search, Category.name, Category.slug)
    if is_active is not None:
        query = query.filter(Category.is_active == is_active)
    return paginate(query.order_by(Category.id.desc()), page, page_size)


@router.get("/admin/category-options")
def admin_category_options(db: Session = Depends(get_db), current_admin=Depends(get_current_admin)):
    # Form choices are independent of the current list page and include hidden categories.
    return [{"id": row.id, "name": row.name, "is_active": row.is_active}
            for row in db.query(Category.id, Category.name, Category.is_active).order_by(Category.name, Category.id).all()]

@router.post(
    "/admin/categories",
    response_model=CategoryResponse,
    status_code=status.HTTP_201_CREATED
)
def create_category(
    category_data: CategoryCreate,
    db: Session = Depends(get_db),
    current_admin=Depends(get_current_admin)
):
    existing_category = (
        db.query(Category)
        .filter(Category.slug == category_data.slug)
        .first()
    )

    if existing_category:
        raise HTTPException(
            status_code=400,
            detail="Slug danh mục đã tồn tại"
        )

    new_category = Category(
        name=category_data.name,
        slug=category_data.slug,
        description=category_data.description,
        image=category_data.image,
        is_active=True
    )

    try:
        db.add(new_category)
        db.commit()
        db.refresh(new_category)
        return new_category

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail="Không thể thêm danh mục. Vui lòng kiểm tra lại dữ liệu."
        )

@router.put(
    "/admin/categories/{category_id}",
    response_model=CategoryResponse
)
def update_category(
    category_id: int,
    category_data: CategoryUpdate,
    db: Session = Depends(get_db),
    current_admin=Depends(get_current_admin)
):
    category = (
        db.query(Category)
        .filter(Category.id == category_id)
        .first()
    )

    if not category:
        raise HTTPException(
            status_code=404,
            detail="Không tìm thấy danh mục"
        )

    update_data = category_data.model_dump(exclude_unset=True)

    if "name" in update_data and update_data["name"] is None:
        raise HTTPException(status_code=400, detail="Tên danh mục không được để trống")

    if "slug" in update_data and update_data["slug"] is None:
        raise HTTPException(status_code=400, detail="Slug không được để trống")

    if "slug" in update_data:
        existing_category = (
            db.query(Category)
            .filter(
                Category.slug == update_data["slug"],
                Category.id != category_id
            )
            .first()
        )

        if existing_category:
            raise HTTPException(
                status_code=400,
                detail="Slug danh mục đã tồn tại"
            )

    for field, value in update_data.items():
        setattr(category, field, value)

    category.updated_at = datetime.now()

    try:
        db.commit()
        db.refresh(category)
        return category

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail="Không thể cập nhật danh mục. Vui lòng kiểm tra lại dữ liệu."
        )

@router.delete("/admin/categories/{category_id}")
def delete_category(
    category_id: int,
    db: Session = Depends(get_db),
    current_admin=Depends(get_current_admin)
):
    category = (
        db.query(Category)
        .filter(Category.id == category_id)
        .first()
    )

    if not category:
        raise HTTPException(
            status_code=404,
            detail="Không tìm thấy danh mục"
        )

    category.is_active = False
    category.updated_at = datetime.now()

    db.commit()

    return {
        "message": "Đã ẩn danh mục thành công",
        "id": category.id
    }
