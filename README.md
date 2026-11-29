# Backend Du Lịch Việt Nam

Backend dùng FastAPI, SQLAlchemy và PostgreSQL. Alembic là công cụ duy nhất quản lý schema của database ứng dụng; khởi động API không tạo bảng hoặc chạy migration tự động.

Mỗi địa điểm chỉ sử dụng một ảnh đại diện trong `destinations.image`. Không triển khai thư viện nhiều ảnh hoặc ảnh chèn trong bài giới thiệu. Revision `e3b7c9d1f402` xóa bảng `destination_images` không sử dụng; downgrade chỉ tạo lại bảng trống, dữ liệu đã xóa phải khôi phục từ bản sao lưu.

## Khởi động trên PowerShell

Chạy tại thư mục `be`, sau khi đã cấu hình các biến kết nối PostgreSQL và JWT trong `.env`:

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Database mới cần được tạo trước. `upgrade head` tạo các bảng thông qua chuỗi migration, không tạo database PostgreSQL hoặc dữ liệu nghiệp vụ ban đầu.

## Khi thay đổi schema

Sửa model, tạo migration, đọc lại nội dung migration trước khi áp dụng:

```powershell
.\.venv\Scripts\python.exe -m alembic revision --autogenerate -m "describe schema change"
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic check
```

Sao lưu trước khi áp dụng migration lên database có dữ liệu. `alembic stamp` chỉ đánh dấu revision; không dùng thay cho `upgrade` khi database thiếu bảng hoặc cột. Không sửa migration đã áp dụng; thêm revision mới cho các thay đổi tiếp theo.

Các test dùng `Base.metadata.create_all()` chỉ dựng database SQLite trong bộ nhớ, độc lập với database ứng dụng. Không đưa lời gọi này trở lại luồng khởi động API.

## Dữ liệu danh mục và địa điểm

Schema và dữ liệu nội dung được quản lý riêng. Các script trong `scripts` mặc định chỉ xem trước; chỉ ghi khi có `--apply` và lưu bản sao ở `../database-audit`.

Gộp danh mục sinh thái trên database cũ:

```powershell
.\.venv\Scripts\python.exe -B scripts/merge_ecology_categories.py
.\.venv\Scripts\python.exe -B scripts/merge_ecology_categories.py --apply
```

Script giữ danh mục `sinh-thai`, chuyển mọi địa điểm từ `danh-muc-sinh-thai` sang danh mục này rồi xóa bản ghi danh mục trùng. Có thể chạy lại mà không tạo dữ liệu trùng. Các file seed mới sử dụng `sinh-thai`.
