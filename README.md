# Backend Du Lịch Việt Nam

Tài liệu toàn bộ luồng nghiệp vụ: [docs/README.md](../docs/README.md). Hợp đồng API và dữ liệu: [docs/05-api-du-lieu.md](../docs/05-api-du-lieu.md).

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

## Khởi tạo vai trò và admin đầu tiên

Sau khi chạy migration, dùng Git Bash tại thư mục `be`:

```bash
# Xem trước các vai trò còn thiếu, không ghi dữ liệu
./.venv/Scripts/python.exe -B scripts/bootstrap_access.py

# Tạo các vai trò user/admin còn thiếu
./.venv/Scripts/python.exe -B scripts/bootstrap_access.py --apply

# Tạo vai trò và tài khoản admin; thay thông tin ví dụ bằng thông tin của bạn
./.venv/Scripts/python.exe -B scripts/bootstrap_access.py --apply \
  --admin-email admin@example.com --admin-username admin --admin-name "Quản trị viên"
```

Trên PowerShell, thay `./.venv/Scripts/python.exe` bằng `.\.venv\Scripts\python.exe` và viết lệnh trên một dòng.

Lệnh tạo admin hỏi mật khẩu và xác nhận bằng đầu vào ẩn, không nhận mật khẩu qua tham số dòng lệnh. Mật khẩu dài 8–128 ký tự. Bỏ `--apply` để xem trước rồi rollback. Chạy lại giữ nguyên tài khoản admin và mật khẩu hiện có; nếu email/username trùng với tài khoản thường hoặc tài khoản bị khóa, lệnh báo lỗi và rollback, không tự nâng quyền hay mở khóa. Không cần chạy lại migration để dùng lệnh này.

## Kiểm tra tài khoản và khôi phục mật khẩu

```bash
./.venv/Scripts/python.exe -B -m unittest discover -s tests -v
```

`tests/test_auth_flow.py` kiểm tra API đăng ký → đăng nhập → `/api/auth/me` → phân quyền admin → quên mật khẩu → đặt lại mật khẩu → đăng nhập bằng mật khẩu mới. Database SQLite trong bộ nhớ và bộ gửi email giả lập giúp không thay đổi tài khoản hoặc gửi thư tới người dùng thật.

JWT đăng nhập chứa dấu kiểm tra gắn với mật khẩu đã băm. Sau khi đặt lại mật khẩu, JWT cũ bị từ chối; phiên được cấp trước khi triển khai thay đổi này cũng cần đăng nhập lại. Không cần thay đổi schema.

Để nhận email khôi phục thật, cấu hình `.env`:

```dotenv
SMTP_HOST=smtp.example.com
SMTP_PORT=587
SMTP_USER=your-mailbox@example.com
SMTP_PASSWORD=your-smtp-password
SMTP_FROM=your-mailbox@example.com
FRONTEND_URL=http://localhost:5173
```

Port 587 dùng STARTTLS, port 465 dùng TLS trực tiếp. Dùng tài khoản thử nghiệm do bạn quản lý để kiểm tra nhận thư: yêu cầu quên mật khẩu ở FE, mở liên kết trong thư, đặt mật khẩu mới, xác nhận mật khẩu cũ không đăng nhập được và liên kết không dùng lại được. Phản hồi quên mật khẩu luôn giống nhau dù email không tồn tại hoặc gửi thư lỗi; khi không nhận được thư, kiểm tra log BE và thư mục spam. Bộ kiểm thử tự động không xác minh việc giao thư thật.

## Đổi mật khẩu khi đang đăng nhập (không cần email)

Trong **Thông tin tài khoản** (`/profile`), mục **Bảo mật tài khoản**, chọn **Đổi mật khẩu**. Nhập mật khẩu hiện tại, mật khẩu mới (8–128 ký tự, khác mật khẩu hiện tại) và xác nhận. Dùng được cho cả user và admin, kể cả tài khoản sử dụng địa chỉ email giả đúng định dạng. Không gửi email, OTP hoặc yêu cầu xác thực Gmail.

API `POST /api/auth/change-password` yêu cầu JWT và body:

```json
{
  "current_password": "OldPassword123!",
  "new_password": "NewPassword123!",
  "confirm_password": "NewPassword123!"
}
```

Sai mật khẩu hiện tại trả 400, giữ phiên đăng nhập để thử lại. Dữ liệu không hợp lệ trả 422. Đổi thành công trả 200, băm mật khẩu mới, vô hiệu hóa các liên kết khôi phục còn chờ và các JWT cũ thông qua dấu kiểm tra mật khẩu. FE xóa phiên hiện tại và chuyển về đăng nhập, hiển thị thông báo thành công. Mật khẩu không bị cắt khoảng trắng. Không cần migration mới.

Chức năng này yêu cầu nhớ mật khẩu hiện tại và đang đăng nhập. Luồng **quên mật khẩu** qua email là chức năng riêng, không được sử dụng trong thao tác đổi mật khẩu này.

Các test trong `tests/test_auth_flow.py` kiểm tra đổi mật khẩu không gọi bộ gửi email, mật khẩu cũ/mới, token cũ, liên kết khôi phục, tài khoản admin, validation, rollback khi database lỗi và bảo toàn khoảng trắng. Test FE kiểm tra chỉ đăng xuất sau thành công, giữ phiên khi mật khẩu sai và không đăng xuất nhầm tài khoản mới khi có phản hồi trễ.

## Địa điểm yêu thích

Người dùng đăng nhập mở trang chi tiết địa điểm, chọn **Lưu địa điểm**; chọn lại để bỏ lưu. Trong **Thông tin tài khoản** (`/profile`), mục **Địa điểm yêu thích** hiển thị địa điểm đã lưu theo thứ tự mới nhất, phân trang 8 địa điểm, liên kết xem chi tiết và nút bỏ lưu.

Các API đều yêu cầu JWT và chỉ thao tác trên dữ liệu của người đang đăng nhập:

| Method | Đường dẫn | Chức năng |
| --- | --- | --- |
| GET | `/api/favorites?page=1&page_size=8` | Danh sách phân trang |
| GET | `/api/favorites/{destination_id}` | Trạng thái đã lưu |
| PUT | `/api/favorites/{destination_id}` | Lưu địa điểm, không cần body |
| DELETE | `/api/favorites/{destination_id}` | Bỏ lưu, trả 204 |

Lưu/bỏ lưu có thể gọi lại mà không tạo bản ghi trùng hoặc báo lỗi vì đã bỏ lưu. Địa điểm hoặc danh mục bị ẩn không xuất hiện trong danh sách và không được lưu thêm; bản ghi yêu thích được giữ để xuất hiện lại khi địa điểm và danh mục được hiển thị. Vẫn có thể bỏ lưu địa điểm bị ẩn qua API. Tận dụng bảng `favorites` có trong migration ban đầu, không cần migration mới. `tests/test_favorites.py` kiểm tra API, quyền sở hữu, lưu/bỏ lưu, dữ liệu bị ẩn và phân trang trên SQLite trong bộ nhớ.

## Đánh giá địa điểm và cập nhật hồ sơ

Trang chi tiết địa điểm hiển thị điểm trung bình, số đánh giá và nhận xét có phân trang. User và admin đăng nhập đều có thể chấm 1–5 sao, nhận xét tối đa 2000 ký tự, cập nhật hoặc xóa đánh giá của chính mình. Mỗi tài khoản có một đánh giá cho mỗi địa điểm. Nhận xét được hiển thị dưới dạng văn bản, không thực thi HTML.

Admin truy cập **Quản lý đánh giá** (`/admin/reviews`) từ trang quản trị để xem, lọc theo trạng thái, ẩn hoặc hiển thị lại đánh giá. Điểm trung bình và danh sách công khai chỉ tính đánh giá đang hiển thị. Tác giả vẫn xem được đánh giá của mình đã bị ẩn; chỉnh sửa không tự khôi phục trạng thái hiển thị. Không đọc hoặc thêm/sửa đánh giá cho địa điểm hoặc danh mục bị ẩn.

Trong **Thông tin tài khoản** (`/profile`), chọn **Chỉnh sửa hồ sơ** để sửa họ tên và tên đăng nhập. Họ tên dài 2–100 ký tự, tên đăng nhập dài 3–50 ký tự sau khi bỏ khoảng trắng hai đầu. Tên đăng nhập phải duy nhất. Thông tin mới được cập nhật ngay trong phiên đăng nhập hiện tại. Email và quyền tài khoản không được thay đổi qua API hồ sơ này.

| Method | Đường dẫn | Chức năng |
| --- | --- | --- |
| GET | `/api/destinations/{destination_id}/reviews` | Đánh giá công khai và điểm trung bình; hỗ trợ `page`, `page_size` |
| GET | `/api/destinations/{destination_id}/reviews/me` | Đánh giá của mình hoặc `null` |
| PUT | `/api/destinations/{destination_id}/reviews/me` | Tạo/cập nhật đánh giá với `rating`, `comment` |
| DELETE | `/api/destinations/{destination_id}/reviews/me` | Xóa đánh giá của mình |
| GET | `/api/admin/reviews` | Danh sách quản trị; hỗ trợ `page`, `page_size`, `is_active` |
| PATCH | `/api/admin/reviews/{review_id}/status` | Ẩn/hiện với `is_active` |
| PATCH | `/api/users/me` | Cập nhật `full_name`, `username` của người đang đăng nhập |

Không cần migration mới: sử dụng các bảng `reviews`, `users` hiện có. `tests/test_reviews_profile.py` kiểm tra quyền truy cập, quyền sở hữu, validation, kiểm duyệt, điểm trung bình, phân trang và cập nhật hồ sơ. Các test FE về phiên đăng nhập kiểm tra cập nhật hồ sơ thành công, xung đột username và phản hồi đến sau khi đăng xuất.

## Phân trang danh sách quản trị

Các trang **Quản lý địa điểm**, **Quản lý danh mục**, **Quản lý người dùng** phân trang tại BE. Mặc định 10 dòng/trang; FE cho chọn 10, 20, 50 hoặc 100 dòng. Nút trang trước/sau, số trang và khoảng bản ghi hiển thị dựa trên tổng số kết quả sau tìm kiếm/lọc. Đổi từ khóa, bộ lọc hoặc số dòng sẽ về trang đầu. Sau khi ẩn/khôi phục bản ghi, danh sách tải lại theo bộ lọc hiện tại; BE tự đưa về trang cuối còn tồn tại nếu số trang giảm.

Ba API `GET /api/admin/destinations`, `GET /api/admin/categories`, `GET /api/admin/users` đều yêu cầu quyền admin, hỗ trợ `page` (1–1000000), `page_size` (1–100), `search` (tối đa 200 ký tự), `is_active` và trả dạng:

```json
{
  "items": [],
  "total": 0,
  "page": 1,
  "page_size": 10,
  "total_pages": 0
}
```

Đây là thay đổi response từ mảng sang đối tượng phân trang; cập nhật BE và FE cùng nhau. Kết quả sắp theo ID giảm dần. Tìm kiếm không phân biệt hoa/thường, bỏ khoảng trắng hai đầu; ký tự `%` và `_` được tìm như văn bản thông thường, không đóng vai trò wildcard.

| Danh sách | Tìm theo | Bộ lọc thêm |
| --- | --- | --- |
| Địa điểm | Tên, slug, địa chỉ | `category_id`, `province_id`, `is_featured` |
| Danh mục | Tên, slug | Không |
| Người dùng | Họ tên, username, email | `role=user` hoặc `role=admin` |

`GET /api/admin/category-options` trả danh sách nhẹ gồm `id`, `name`, `is_active` của mọi danh mục, bao gồm danh mục ẩn, dành cho form và bộ lọc địa điểm; độc lập với phân trang danh mục. Không cần migration. Các test API trong `tests/test_reviews_profile.py` kiểm tra tổng số, thứ tự, trang vượt giới hạn, bộ lọc, quyền admin, ký tự wildcard và trang cuối sau khôi phục. Luồng quên mật khẩu giữ nguyên.

## Kiểu dữ liệu chuỗi trên PostgreSQL

Database dùng UTF-8. `VARCHAR` và `TEXT` lưu được tiếng Việt; không cần dùng kiểu riêng `NVARCHAR`/`NCHAR` như SQL Server. PostgreSQL hiển thị `VARCHAR(n)` dưới tên chuẩn `character varying(n)`: hai cách viết là cùng một kiểu. `CHAR(n)` dành cho chuỗi độ dài cố định và tự đệm khoảng trắng, không phù hợp với họ tên, tên địa điểm, email hay slug có độ dài thay đổi.

Các model khai báo tường minh `VARCHAR` theo bảng sau:

| Bảng | Cột | Kiểu |
| --- | --- | --- |
| `users` | `full_name` | `VARCHAR(100)` |
| `users` | `username` | `VARCHAR(50)` |
| `users` | `email` | `VARCHAR(150)` |
| `users` | `hashed_password` | `VARCHAR` không giới hạn độ dài, vì định dạng hash có thể thay đổi |
| `roles` | `name` | `VARCHAR(20)` |
| `categories` | `name`, `slug` | `VARCHAR(100)`, `VARCHAR(120)` |
| `destinations` | `name`, `slug` | `VARCHAR(200)`, `VARCHAR(220)` |
| `provinces` | `name`, `slug`, `region` | `VARCHAR(100)`, `VARCHAR(120)`, `VARCHAR(50)` |
| `tags` | `name`, `slug` | `VARCHAR(100)`, `VARCHAR(120)` |
| `activity_logs` | `action` | `VARCHAR(100)` |

Các cột `TEXT` hiện có giữ nguyên, gồm nội dung, mô tả, địa chỉ, URL ảnh, nhận xét và hash token khôi phục. Cột `alembic_version.version_num` do Alembic quản lý, không chỉnh sửa. Việc đổi khai báo model từ `String` sang `VARCHAR` không đổi kiểu vật lý, độ dài, ràng buộc hoặc dữ liệu đã lưu; không cần migration và pgAdmin vẫn có thể hiển thị `character varying`.

Tài liệu PostgreSQL: https://www.postgresql.org/docs/current/datatype-character.html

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

Địa chỉ chi tiết của 36 địa điểm hiện có được đối chiếu ngày 30/11/2026 trong `data/destination_addresses.json`, kèm nguồn vị trí và đơn vị hành chính. Với đảo, thành phố, vùng cao nguyên hoặc quần thể rộng, địa chỉ ghi rõ phạm vi và điểm tiếp cận tham khảo; không coi quảng trường, cổng hoặc bến tàu là địa chỉ duy nhất của toàn bộ điểm đến. Một số tên khu vực/thôn cũ được giữ trong ngoặc để hỗ trợ tìm đường. Các địa chỉ của địa điểm bổ sung cũng được đồng bộ vào `data/additional_destinations.json`.

Xem trước và áp dụng bằng Git Bash tại `be`:

```bash
./.venv/Scripts/python.exe -B scripts/seed_destination_addresses.py
./.venv/Scripts/python.exe -B scripts/seed_destination_addresses.py --apply
```

Script yêu cầu manifest bao phủ toàn bộ các slug hiện có, không có slug lạ/trùng và mỗi địa chỉ phải có nguồn. Khi áp dụng, script khóa bảng trong transaction, sao lưu dữ liệu địa điểm trước khi cập nhật vào `../database-audit/addresses_<timestamp>/address_changes.json`, chỉ sửa `address`, `updated_at` và đối chiếu toàn bộ bản ghi trước commit. Chạy lại khi dữ liệu đã khớp không tạo thay đổi. Nếu có thêm địa điểm hoặc sửa địa chỉ thủ công sau này, cần rà soát lại manifest trước khi áp dụng để không ghi đè nội dung mới bằng bản tra cứu cũ. Không cần migration.

Schema và dữ liệu nội dung được quản lý riêng. Các script trong `scripts` mặc định chỉ xem trước; chỉ ghi khi có `--apply` và lưu bản sao ở `../database-audit`.

Gộp danh mục sinh thái trên database cũ:

```powershell
.\.venv\Scripts\python.exe -B scripts/merge_ecology_categories.py
.\.venv\Scripts\python.exe -B scripts/merge_ecology_categories.py --apply
```

Script giữ danh mục `sinh-thai`, chuyển mọi địa điểm từ `danh-muc-sinh-thai` sang danh mục này rồi xóa bản ghi danh mục trùng. Có thể chạy lại mà không tạo dữ liệu trùng. Các file seed mới sử dụng `sinh-thai`.
