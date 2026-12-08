# Báo cáo chỉnh giao diện responsive NauVi

Nhánh: `feature/responsive-ui` (chưa đẩy lên GitHub, chưa gộp vào `main`).
Điểm ngắt: điện thoại < 768px, máy tính bảng 768–1023px, máy tính ≥ 1024px (`lg:`).
Ảnh trước/sau: `docs/ui/truoc/` và `docs/ui/sau/`, tên `<trang>_<dt|tb|pc>.jpg` (dt = 375x812, tb = 768x1024, pc = 1440x900). Kết quả đo cuộn ngang: `overflow_truoc.json`, `overflow_sau.json`.

## 1. Tệp đã sửa và lý do

| Tệp | Lý do |
|---|---|
| `Views/Shared/_Layout.cshtml` | Sidebar thành ngăn kéo dưới `lg` (nút ☰, lớp phủ, Esc, khoá cuộn nền, `aria-*`); header/main không còn cứng theo sidebar; thanh điều hướng dưới 5 mục; nút trợ lý AI chuyển lên header trên điện thoại; liên kết "Bỏ qua điều hướng". |
| `wwwroot/home/shared.css` | Quy tắc responsive dùng chung: thanh điều hướng dưới, vùng chạm 44px, chat dạng bottom sheet (`dvh`), thông báo nổi, ô nhập 16px, `focus-visible`, `prefers-reduced-motion`, `safe-area-inset-bottom`. |
| `Views/Home/FoodRecognition.cshtml` | Ưu tiên cao nhất: nút chụp + nút chọn từ thư viện, thu nhỏ ảnh trước khi tải lên, chống bấm hai lần, cuộn tới kết quả, nút "Chụp lại" (không chắc) và "Thử lại" (lỗi), kết quả xếp dọc, `inputmode="email"`. |
| `Views/Home/Index.cshtml` | Lưới hương vị/gợi ý theo breakpoint, banner hero co lại, panel kết quả không bị cắt (`max-height`), `col-span-full` thay `col-span-3` để không sinh cột thừa. |
| `Views/Home/ListFood.cshtml` | Bộ lọc thu thành nút "Bộ lọc" trên điện thoại, banner một cột, nút sắp xếp xuống dòng. |
| `Views/Home/FoodDetail.cshtml` | Hero, lưới thông số, cột chính/phụ xếp dọc, modal vừa màn hình. |
| `Views/Home/CookMode.cshtml`, `wwwroot/js/cookingSteps.js` | Hero, các bước, thanh điều khiển cố định nằm trên thanh điều hướng dưới; nút "Mua nhanh" không còn chỉ hiện khi hover; Wake Lock (có kiểm tra hỗ trợ). |
| `Views/Home/Community.cshtml`, `CreatePost.cshtml`, `Favorites.cshtml` | Tăng vùng chạm (xoá, thích, bình luận, liên kết). |
| `Views/Account/register.cshtml` | Thiếu thẻ `viewport` nên điện thoại hiển thị như bản máy tính thu nhỏ (981px). |
| `Views/Account/profile.cshtml` | Sidebar riêng đè lên nội dung trên điện thoại; thay bằng thanh điều hướng dưới có liên kết thật (trước đây chỉ là chữ, bấm không được). |
| `wwwroot/Account/style.css` | Đăng nhập/đăng ký cuộn được trên màn hình nhỏ (trước đây `overflow:hidden`), ô nhập 16px, vùng chạm nút "Hiện". |
| `Views/Admin/AddFood.cshtml`, `ManagePosts.cshtml` | Dùng chung `shared.css` (ô nhập 16px, ảnh không tràn). |

Không đổi: Controller, Model, API, `tests/`, `ai_service/`, bảng màu `tailwind-config.js`, id/class mà JavaScript đang dùng.

## 2. Cuộn ngang theo trang (đo bằng Chromium giả lập, so với chiều rộng thiết kế)

| Trang | 375px trước | 375px sau | 768px sau | 1440px sau | Ghi chú còn tồn |
|---|---|---|---|---|---|
| Index | tràn 460 | đạt | đạt | đạt | |
| ListFood | tràn 984 | đạt | đạt | đạt | |
| FoodDetail | tràn 935 | đạt | đạt | đạt | |
| CookMode | tràn 496 | đạt | đạt | đạt | |
| IngredSuggestion | tràn 483 | đạt | đạt | đạt | |
| FoodRecognition | tràn 419 | đạt | đạt | đạt | |
| Community | tràn 377 | đạt | đạt | đạt | |
| CreatePost | tràn 395 | đạt | đạt | đạt | |
| Favorites | tràn 377 | đạt | đạt | đạt | |
| History | tràn 401 | đạt | đạt | đạt | |
| TasteProfile | tràn 451 | đạt | đạt | đạt | |
| Admin/ManagePosts | đạt | đạt | đạt | đạt | Chưa xem được danh sách bài thật (xem mục 4). |
| Admin/AddFood | đạt | đạt | đạt | đạt | |
| Login | đạt | đạt | đạt | đạt | 4 emoji nền trang trí lấn 2px ra mép trái, bị cắt, không gây cuộn. |
| Register | tràn 981 | đạt | đạt | đạt | Như Login. |
| Profile | đạt* | đạt | đạt | đạt | *Trước đây đạt về cuộn ngang nhưng sidebar đè nội dung. |

Đã kiểm tra thêm ở 360px và 320px: không còn phần tử tràn (trừ emoji trang trí ở Login/Register).
Kiểm tra mức phần tử (không chỉ `scrollWidth`) vì `overflow-x-hidden` ở `body` có thể che việc nội dung bị cắt.

## 3. Các kiểm tra khác đã chạy thật

- Tương tác (Playwright, 18/18 đạt): drawer mở bằng nút ☰, đóng bằng Esc / chạm lớp phủ / bấm liên kết, `aria-expanded` đổi đúng, khoá cuộn nền; chat dạng bottom sheet ở 375px (rộng 375, cao ≥ 85dvh) gửi/nhận được tin nhắn và đóng được; ở 1440px sidebar cố định, không có thanh dưới/hamburger, chat giữ 400x560; ở 768px sidebar là drawer và có thanh dưới.
- Luồng nhận diện ảnh trên giả lập điện thoại (AI ở chế độ `mock`): chọn ảnh từ thư viện, xem trước, nhận diện, ra 3 thẻ kết quả, không tràn ngang; nút chính cao 56px.
- Vùng chạm và cỡ chữ ô nhập: đo lại sau khi sửa; các nút còn nhỏ là liên kết chữ nằm trong câu hoặc liên kết "Bỏ qua điều hướng" (ẩn cho đến khi focus).
- Máy tính ≥ 1024px: so ảnh trước/sau (độ lệch trung bình trên thang 255): hầu hết trang ≤ 0,31; ListFood 0,14; FoodDetail 1,52 (nguyên nhân chưa xác định được, cần xem lại bằng mắt, chưa chạy lại sau lần sửa line-height vì server dev đã dừng); Community 3,18 (do dữ liệu bài đăng khác nhau giữa hai lần chụp); Index ≈14 (banner món nổi bật chọn ngẫu nhiên mỗi lần tải).
- `dotnet test tests/FoodWiseAi.Tests`: 34/34 đạt.

## 4. Chưa làm được / chưa chắc (nói thật)

- **Lighthouse (Accessibility, Performance) chưa chạy**: máy chưa có Node và không cài được qua `winget` (không có bản cài tương thích), nên không có điểm trước/sau. Cần chạy Lighthouse di động cho FoodRecognition và Index bằng Chrome DevTools khi có điều kiện.
- **Chưa thử trên điện thoại thật**: chỉ dùng giả lập cảm ứng của Chromium (Playwright). Camera thật (`capture="environment"`), iOS Safari, Wake Lock và `safe-area-inset-bottom` trên máy có tai thỏ chưa được kiểm chứng.
- **Dữ liệu cần đăng nhập chưa xem bằng dữ liệu thật**: ảnh chụp dùng trạng thái đăng nhập giả lập trong trình duyệt (token giả, hồ sơ giả) để không ghi dữ liệu thử vào cơ sở dữ liệu. Vì vậy Favorites, History, TasteProfile và Admin/ManagePosts hiện thông báo lỗi/403 trong ảnh; các thẻ bài viết, bảng quản trị với dữ liệu thật chưa được rà bằng mắt. Nên đăng nhập bằng tài khoản thử và chụp lại các trang này trước khi nộp.
- **FoodRecognition**: giữ `accept` dạng danh sách JPG/PNG/WEBP (không đổi sang `image/*`) vì máy iOS sẽ tự đổi ảnh HEIC sang JPEG, còn server không nhận HEIC. Đã thêm bước thu nhỏ ảnh ở trình duyệt (cạnh dài ≤ 1600px, JPEG 85%) vì ảnh chụp từ điện thoại thường vượt 5MB; đây là thay đổi hành vi nhỏ phía trình duyệt, không đổi API. Trình duyệt không giải mã được ảnh thì dùng ảnh gốc.
- Các đoạn HTML sinh bằng JavaScript (thẻ món, bài đăng, bước nấu) đã sửa class nhưng chỉ kiểm chứng với dữ liệu hiện có trong cơ sở dữ liệu cục bộ.
- Contrast WCAG AA chưa đo bằng công cụ; màu sắc giữ nguyên theo yêu cầu.
- Trang Admin chủ yếu dùng bằng máy tính, mới chỉ bảo đảm không tràn ngang và ô nhập đủ lớn.
