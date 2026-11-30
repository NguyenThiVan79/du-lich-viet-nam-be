from datetime import datetime
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.exc import IntegrityError

from app.database import get_db
from app.models.destination import Destination
from app.models.category import Category
from app.models.province import Province

from app.schemas.destination import (
    DestinationCreate,
    DestinationUpdate,
    DestinationResponse,
    PublicDestinationResponse,
    DestinationSearchResponse,
)
from app.services.destination_search import filter_destination_query
from app.schemas.pagination import PageResponse
from app.services.pagination import PageNumber, PageSize, Search, search_query, paginate

from app.routers.auth import get_current_admin

router = APIRouter()


def public_destinations_query(db: Session):
    return (
        db.query(Destination)
        .join(Category, Destination.category_id == Category.id)
        .options(joinedload(Destination.category), joinedload(Destination.province))
        .filter(Destination.is_active.is_(True), Category.is_active.is_(True))
    )


@router.get("/search/destinations", response_model=DestinationSearchResponse)
def search_destinations(
    db: Session = Depends(get_db),
    search: Annotated[str, Query(max_length=200)] = "",
    category_id: Annotated[int | None, Query(gt=0, le=2147483647)] = None,
    province_id: Annotated[int | None, Query(gt=0, le=2147483647)] = None,
    is_featured: bool | None = None,
    page: Annotated[int, Query(ge=1, le=1000000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=48)] = 8,
):
    query = filter_destination_query(
        public_destinations_query(db), search, category_id, province_id, is_featured
    )
    total = query.count()
    total_pages = (total + page_size - 1) // page_size
    page = min(page, max(total_pages, 1))
    items = (
        query.order_by(Destination.is_featured.desc(), Destination.id.asc())
        .offset((page - 1) * page_size).limit(page_size).all()
    )
    return {"items": items, "total": total, "page": page, "page_size": page_size, "total_pages": total_pages}


@router.get("/destinations", response_model=list[PublicDestinationResponse])
def get_destinations(db: Session = Depends(get_db)):
    destinations = public_destinations_query(db).order_by(Destination.id.asc()).all()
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
                "name": destination.category.name,
                "slug": destination.category.slug,
            },
            "province": {
                "id": destination.province.id,
                "name": destination.province.name,
                "slug": destination.province.slug,
            }
        }
        for destination in destinations
    ]


@router.get("/destinations/{slug}", response_model=PublicDestinationResponse)
def get_destination_detail(slug: str, db: Session = Depends(get_db)):
    destination = public_destinations_query(db).filter(Destination.slug == slug).first()
    if destination is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy địa điểm du lịch")
    return destination

@router.get(
    "/admin/destinations",
    response_model=PageResponse[DestinationResponse]
)
def admin_get_destinations(
    db: Session = Depends(get_db),
    current_admin=Depends(get_current_admin),
    page: PageNumber = 1, page_size: PageSize = 10, search: Search = "",
    is_active: bool | None = None, is_featured: bool | None = None,
    category_id: Annotated[int | None, Query(gt=0, le=2147483647)] = None,
    province_id: Annotated[int | None, Query(gt=0, le=2147483647)] = None,
):
    query = search_query(db.query(Destination), search, Destination.name, Destination.slug, Destination.address)
    for column, value in ((Destination.is_active, is_active), (Destination.is_featured, is_featured),
                          (Destination.category_id, category_id), (Destination.province_id, province_id)):
        if value is not None:
            query = query.filter(column == value)
    return paginate(query.order_by(Destination.id.desc()), page, page_size)

@router.post(
    "/admin/destinations",
    response_model=DestinationResponse,
    status_code=status.HTTP_201_CREATED
)
def create_destination(
    destination_data: DestinationCreate,
    db: Session = Depends(get_db),
    current_admin=Depends(get_current_admin)
):
    # Kiểm tra danh mục
    category = db.query(Category).filter(
        Category.id == destination_data.category_id
    ).first()

    if category is None:
        raise HTTPException(
            status_code=404,
            detail="Danh mục không tồn tại"
        )

    # Kiểm tra tỉnh/thành phố
    province = db.query(Province).filter(
        Province.id == destination_data.province_id
    ).first()

    if province is None:
        raise HTTPException(
            status_code=404,
            detail="Tỉnh/thành phố không tồn tại"
        )

    # Kiểm tra slug đã tồn tại
    existing_slug = db.query(Destination).filter(
        Destination.slug == destination_data.slug
    ).first()

    if existing_slug:
        raise HTTPException(
            status_code=400,
            detail="Đường dẫn slug đã tồn tại"
        )

    new_destination = Destination(
        **destination_data.model_dump()
    )

    try:
        db.add(new_destination)
        db.commit()
        db.refresh(new_destination)

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail="Không thể thêm địa điểm. Hãy kiểm tra lại dữ liệu."
        )

    return new_destination
@router.put(
    "/admin/destinations/{destination_id}",
    response_model=DestinationResponse
)
def update_destination(
    destination_id: int,
    destination_data: DestinationUpdate,
    db: Session = Depends(get_db),
    current_admin=Depends(get_current_admin)
):
    destination = db.query(Destination).filter(
        Destination.id == destination_id
    ).first()

    if destination is None:
        raise HTTPException(
            status_code=404,
            detail="Không tìm thấy địa điểm"
        )

    update_data = destination_data.model_dump(
        exclude_unset=True
    )

    # Không cho phép xóa rỗng các trường bắt buộc
    required_fields = [
        "category_id",
        "province_id",
        "name",
        "slug"
    ]

    for field in required_fields:
        if field in update_data and update_data[field] is None:
            raise HTTPException(
                status_code=400,
                detail=f"Trường {field} không được để trống"
            )

    # Kiểm tra danh mục nếu có thay đổi
    if "category_id" in update_data:
        category = db.query(Category).filter(
            Category.id == update_data["category_id"]
        ).first()

        if category is None:
            raise HTTPException(
                status_code=404,
                detail="Danh mục không tồn tại"
            )

    # Kiểm tra tỉnh/thành phố nếu có thay đổi
    if "province_id" in update_data:
        province = db.query(Province).filter(
            Province.id == update_data["province_id"]
        ).first()

        if province is None:
            raise HTTPException(
                status_code=404,
                detail="Tỉnh/thành phố không tồn tại"
            )

    # Kiểm tra slug trùng với địa điểm khác
    if "slug" in update_data:
        existing_slug = db.query(Destination).filter(
            Destination.slug == update_data["slug"],
            Destination.id != destination_id
        ).first()

        if existing_slug:
            raise HTTPException(
                status_code=400,
                detail="Đường dẫn slug đã được sử dụng"
            )

    # Cập nhật dữ liệu
    for field, value in update_data.items():
        setattr(destination, field, value)

    destination.updated_at = datetime.now()

    try:
        db.commit()
        db.refresh(destination)

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail="Không thể cập nhật địa điểm"
        )

    return destination

@router.delete("/admin/destinations/{destination_id}")
def delete_destination(
    destination_id: int,
    db: Session = Depends(get_db),
    current_admin=Depends(get_current_admin)
):
    destination = db.query(Destination).filter(
        Destination.id == destination_id
    ).first()

    if destination is None:
        raise HTTPException(
            status_code=404,
            detail="Không tìm thấy địa điểm"
        )

    destination.is_active = False
    destination.updated_at = datetime.now()

    db.commit()

    return {
        "message": "Đã ẩn địa điểm thành công",
        "id": destination.id
    }
