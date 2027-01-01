# 🚀 Antigravity Cloud Hub

Trung tâm Điều hành **Đa Dự án & Đa Tài khoản Antigravity** chạy **100% trên đám mây** (Streamlit Community Cloud), sử dụng được mượt mà trên máy tính, điện thoại và máy tính bảng.

## Tính năng chính
- **Khóa mật khẩu quản trị** & giao diện hoàn toàn bằng **tiếng Việt**.
- **Tab 1 — Điều hành & Bàn giao ca:** Chống chạy trùng tài khoản, xem commit GitHub mới nhất (giờ VN UTC+7), mở nhanh Antigravity Web / GitHub / web live, tạo lệnh **Bắt đầu ca** & **Gọi nick chi viện** (copy 1-click).
- **Tab 2 — Bảng việc Kanban & `PLAN.md`:** Quản lý việc theo 3 cột (`Cần làm`, `Đang làm`, `Đã xong`), đẩy bảng việc thành `PLAN.md` lên GitHub và xem/sửa trực tiếp `PLAN.md`.
- **Tab 3 — Kho Tài khoản & Đồng hồ hồi Token:** Tự động mở khóa tài khoản khi hết giờ `ready_at`, đặt nhanh mốc 30/60/90 phút/3 giờ hoặc tùy chỉnh.
- **Tab 4 — Phòng Giám đốc AI:** Dùng SDK mới **`google-genai`**, tự đọc `PLAN.md` + cây thư mục GitHub, tự xoay vòng nhiều Gemini API Key khi gặp lỗi hạn mức, có nút **Tách thành thẻ việc Kanban** và **Ghi nối vào `PLAN.md`**.

## Cấu trúc thư mục
| Tệp | Chức năng |
| --- | --- |
| `app.py` | Giao diện chính Streamlit (đăng nhập, Sidebar, 4 Tab) |
| `db.py` | Kết nối Supabase & xử lý múi giờ UTC / giờ VN (UTC+7) |
| `github_sync.py` | Đồng bộ GitHub REST API (commit, cây thư mục, `PLAN.md` UTF-8) |
| `ai_director.py` | Kết nối Gemini (`google-genai`), xoay vòng API Key, trích xuất JSON Kanban |
| `requirements.txt` | Danh sách thư viện chạy sạch trên Cloud |
| `setup_supabase.sql` | Script SQL tạo 3 bảng `projects`, `accounts`, `tasks` & bật RLS |
| `.streamlit/secrets.toml.example` | Mẫu khai báo khóa cấu hình cho Streamlit Secrets |

---

## Hướng dẫn triển khai lên Streamlit Cloud (3 bước)

### Bước 1: Khởi tạo cơ sở dữ liệu Supabase
1. Đăng nhập [Supabase](https://supabase.com), tạo một project miễn phí.
2. Vào **SQL Editor** → dán toàn bộ nội dung file `setup_supabase.sql` → nhấn **Run**.
3. Vào **Settings → API** để lấy:
   - `SUPABASE_URL` (Project URL)
   - `SUPABASE_KEY` (chọn khóa **`service_role`**, không chọn `anon`).

### Bước 2: Đẩy mã nguồn lên GitHub & Tạo app trên Streamlit Cloud
1. Đẩy toàn bộ thư mục dự án lên một kho GitHub mới (đảm bảo file `.streamlit/secrets.toml` đã được `.gitignore` bỏ qua).
2. Vào [Streamlit Community Cloud](https://share.streamlit.io) → nhấn **New app** → chọn kho GitHub vừa tạo, nhánh `main`, file chính `app.py` → nhấn **Deploy**.

### Bước 3: Dán Secrets & Kiểm tra kết nối
1. Trong Streamlit Cloud, mở app → **Settings → Secrets**.
2. Sao chép nội dung từ `.streamlit/secrets.toml.example`, điền đủ 5 khóa (`APP_PASSWORD`, `SUPABASE_URL`, `SUPABASE_KEY`, `GITHUB_TOKEN`, `GEMINI_API_KEYS`) rồi nhấn **Save**.
   - `GITHUB_TOKEN`: Tạo Personal Access Token có quyền đọc/ghi **Contents** (và Metadata) trên các repo dự án.
   - `GEMINI_API_KEYS`: Dán 1 hoặc nhiều key (mỗi dòng 1 key hoặc cách nhau dấu phẩy) để tự xoay vòng.
3. Đăng nhập ứng dụng → mở mục **Kiểm tra kết nối** ở thanh Sidebar → bấm **Chạy kiểm tra ngay** để xác nhận cả 3 kết nối đều báo xanh.

---

## Chạy thử trên máy cá nhân (tùy chọn)
```bash
pip install -r requirements.txt
# Sao chép .streamlit/secrets.toml.example thành .streamlit/secrets.toml và điền khóa thật
streamlit run app.py
```
