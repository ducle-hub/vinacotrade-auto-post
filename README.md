# Vinacotrade – Tự động đăng bài Fanpage

Mỗi ngày tool đăng 2 bài lên fanpage Vinacotrade, bằng tiếng Anh. Tool chạy miễn phí trên GitHub Actions.

| Giờ (VN) | Loại bài | Cách tạo bài |
|---|---|---|
| 14:23 | Tin logistics | Lấy RSS (The Loadstar, Splash247, FreightWaves, Vietnam Briefing, VnExpress International) → Gemini chọn tin phù hợp nhất và tóm tắt lại bằng lời mới, có dòng "Source: …" → tạo ảnh vuông + caption có link bài gốc |
| 20:41 | Nguồn hàng Việt Nam | Xoay vòng 30 ngành hàng trong `config.json` → Gemini viết bài → tạo ảnh vuông + caption |

Ảnh vuông 1080×1080 do `imagegen.py` dựng: ảnh Pixabay phía trên, logo trắng góc trái, khối đỏ với nhãn vàng + tiêu đề trắng, footer có icon liên hệ. Logo/font nằm trong thư mục `assets/`.

Cuối mỗi bài đều có lời kêu gọi liên hệ (CTA): website, WhatsApp và email. Tool lưu lịch sử vào `data/state.json` để không đăng trùng tin.

---

## Bước 1 – Lấy Page Access Token (không hết hạn)

1. Vào https://developers.facebook.com → **My Apps → Create App** → chọn loại **Business** (hoặc "Other → Business").
2. Lấy **App ID** và **App Secret** trong *App settings → Basic*.
3. Mở **Graph API Explorer** (Tools → Graph API Explorer):
   - Chọn App vừa tạo.
   - Bấm *Get Token → Get User Access Token*, rồi tick 3 quyền: `pages_show_list`, `pages_manage_posts`, `pages_read_engagement`.
   - Bấm *Generate*, đăng nhập bằng tài khoản admin fanpage và chọn fanpage Vinacotrade.
4. Đổi token vừa nhận sang **token dài hạn** bằng cách dán URL sau vào trình duyệt:
   ```
   https://graph.facebook.com/v24.0/oauth/access_token?grant_type=fb_exchange_token&client_id=APP_ID&client_secret=APP_SECRET&fb_exchange_token=TOKEN_NGAN_HAN
   ```
5. Dùng token dài hạn đó để lấy **Page Token**:
   ```
   https://graph.facebook.com/v24.0/me/accounts?access_token=TOKEN_DAI_HAN
   ```
   Tìm dòng có `"name": "Vinacotrade"`, chép lại `id` (đây là **FB_PAGE_ID**) và `access_token` (đây là **FB_PAGE_TOKEN**).
   Kiểm tra token tại https://developers.facebook.com/tools/debug/accesstoken: dòng *Expires* phải ghi **Never**.

> App chỉ đăng lên fanpage do chính bạn quản lý nên để ở chế độ Development là được, **không cần App Review**.

## Bước 2 – Lấy Gemini API key

Vào https://aistudio.google.com/apikey → **Create API key**.
Gói miễn phí đủ dùng cho 2 bài/ngày.

## Bước 3 – (Tuỳ chọn) Pixabay API key

Đăng nhập Pixabay, rồi lấy key tại https://pixabay.com/api/docs/.
Có key thì bài nguồn hàng sẽ kèm ảnh, nên tương tác tốt hơn nhiều.

## Bước 4 – Đưa lên GitHub

1. Tạo repo **Private** mới trên GitHub, ví dụ `vinacotrade-fb-autopost`.
2. Upload toàn bộ thư mục này lên repo (giữ nguyên thư mục `.github/workflows`).
3. Vào **Settings → Secrets and variables → Actions → New repository secret** và thêm:
   - `FB_PAGE_ID`
   - `FB_PAGE_TOKEN`
   - `GEMINI_API_KEY`
   - `PIXABAY_API_KEY` (không bắt buộc)
4. Vào **Settings → Actions → General → Workflow permissions** → chọn **Read and write permissions** → Save.

## Bước 5 – Chạy thử

Vào tab **Actions** → chọn **Vinacotrade FB Auto Post** → **Run workflow**:
- Chọn `mode = news` và tick **dry_run** → xem log: tool in ra bài viết nhưng **không đăng**. Log cũng cho biết nguồn RSS nào đang hoạt động.
- Thấy ổn thì chạy lại, bỏ tick dry_run → bài sẽ lên fanpage thật.
- Làm tương tự với `mode = sourcing`.

Sau đó tool tự chạy theo lịch, bạn không cần làm gì thêm.

---

## Tuỳ chỉnh

- **Nguồn RSS, chủ đề ngành hàng, từ khoá ưu tiên, thông tin liên hệ:** sửa trong `config.json`.
- **Giờ đăng:** sửa 2 dòng `cron` trong `.github/workflows/autopost.yml` (giờ UTC = giờ VN − 7).
  Nếu đổi cron thì sửa luôn chuỗi `"23 7 * * *"` ở bước "Chon che do" cho khớp.
- **Văn phong, cấu trúc bài:** sửa prompt trong `autopost.py`, ở các hàm `make_news_post` và `make_sourcing_post`.
- **Model Gemini:** thêm secret/biến `GEMINI_MODEL` (để trống = tool tự chọn model Flash mới nhất mà key dùng được).

## Lưu ý

- Bài tin tức chỉ **tóm tắt bằng lời mới và dẫn nguồn kèm link**, không chép nguyên văn. Facebook tự lấy ảnh preview từ link bài gốc.
- GitHub có thể chạy trễ lịch 5–30 phút; điều này bình thường.
- Nếu repo không có hoạt động nào trong 60 ngày, GitHub sẽ tạm tắt lịch chạy. Tool tự commit `state.json` sau mỗi lần đăng nên sẽ không bị tắt.
- Nếu Facebook báo lỗi token (code 190), làm lại Bước 1 và cập nhật secret `FB_PAGE_TOKEN`.
- Nguồn RSS nào lỗi sẽ tự bị bỏ qua (xem log). Có thể thay URL khác trong `config.json`.
