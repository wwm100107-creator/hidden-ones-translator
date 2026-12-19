# The Hidden Ones (`异人之下`) — Real-Time Screen Translator & 3-Star Puzzle Solver

Ứng dụng Windows nhẹ, chạy hoàn toàn bên ngoài game cho **The Hidden Ones / Dị Nhân Chi Hạ (`异人之下`)**:
1. **Dịch trực tiếp màn hình game (In-Place Overlay kiểu LagoFast):** Chụp màn hình bằng `mss`, nhận diện tiếng Trung bằng **RapidOCR tăng tốc GPU DirectML**, phủ chữ tiếng Việt **xuyên chuột (click-through)** khớp đúng tọa độ từng nút menu, chiêu thức, cốt truyện.
2. **Giải 3 sao Thuật Pháp Huấn Luyện (`术法训练`):** Nhấn **`F6`** để tự dò bàn cờ (`4×4` → `10×10`), nhận diện nút màu / nút Bát Quái / vật cản, đọc luật 3 sao (`通关目标` & `进阶目标`) bằng OCR và vẽ đường nối phát sáng đè lên bàn cờ để bạn kéo theo trong vài giây.

---

## Tính năng nổi bật
- **An toàn với AntiCheatExpert (ACE):**
  - Không sửa tệp trong thư mục game (`YiRenZhiXia_Data`).
  - Không tiêm DLL, không đọc bộ nhớ tiến trình game, không chiếm chuột/auto-bot.
  - Phím tắt toàn cục dùng Win32 `RegisterHotKey` chuẩn Windows (không cài keyboard hook).
- **Nhanh & không nhấp nháy:**
  - Tăng tốc OCR bằng GPU **DirectML** (hỗ trợ NVIDIA / AMD / Intel GPU trên Windows 10/11).
  - Chống nhấp nháy bằng Windows `WDA_EXCLUDEFROMCAPTURE` (tự loại bỏ lớp phủ và HUD khỏi ảnh chụp OCR).
  - Tự gộp đoạn văn nhiều dòng trước khi dịch, tự thích nghi nền sáng/tối, chuẩn DPI scaling (100% / 125% / 150%).
- **Dịch chuẩn thuật ngữ *Dị Nhân Chi Hạ* + Cache tức thì:**
  - Tích hợp sẵn **250+ thuật ngữ** (*Trương Sở Lam, Phùng Bảo Bảo, Dương Ngũ Lôi, Bát Kỳ Kỹ, Na Đô Thông, Toàn Tính, Long Hổ Sơn…*) + cho phép tự thêm từ điển riêng trong Cài đặt.
  - Chạy sẵn miễn phí (Google Dịch dạng batch + tự dự phòng MyMemory) và lưu bộ nhớ đệm SQLite (lặp lại < 1 ms).
  - Tùy chọn nâng cấp sang **Gemini AI / OpenAI / DeepSeek / Ollama** ngay trong bảng **⚙ Cài đặt**.

---

## Yêu cầu hệ thống
- Windows 10 / 11 (64-bit)
- Python 3.11 hoặc 3.12 ([tải tại python.org](https://www.python.org/downloads/))
- Trong game *The Hidden Ones*, chọn chế độ hiển thị **无边框窗口 (Cửa sổ không viền)** trong **设置 → 画面** để lớp phủ hiển thị đè lên game.

---

## Cài đặt & chạy nhanh (1-Click)
1. Tải mã nguồn về máy (Clone hoặc Download ZIP rồi giải nén):
   ```powershell
   git clone https://github.com/wwm100107-creator/hidden-ones-translator.git
   cd hidden-ones-translator
   ```
2. Chạy **`setup.bat`** (tự tạo `.venv`, cài thư viện + GPU DirectML và tạo shortcut ngoài Desktop).
3. Mở bằng shortcut **Dịch Game - The Hidden Ones** ngoài Desktop hoặc nháy đúp **`Start_DichGame_Silent.vbs`** *(chạy ẩn không hiện cửa sổ dòng lệnh)*.

---

## Phím tắt mặc định trong game
| Phím | Chức năng |
| --- | --- |
| **`F8`** | **Dịch 1 chạm** toàn màn hình (hoặc vùng đã khoanh) |
| **`F9`** | **Bật / Tắt Tự động dịch liên tục** (tự cập nhật khi hội thoại/chữ thay đổi) |
| **`F6`** | **Giải Thuật Pháp 3 sao (`术法训练`)** — vẽ đường nối 3 sao đè trực tiếp lên bàn cờ |
| **`F10`** | **Khoanh vùng dịch** (kéo chọn khung phụ đề hoặc ô chiêu thức; nhấn `Space` để quay về Toàn màn hình) |
| **`F7`** | **Ẩn / Hiện nhanh** lớp phủ tiếng Việt / đường vẽ giải mê cung |

---

## Cấu trúc mã nguồn
```text
hidden-ones-translator/
├── app/
│   ├── main.py             # Điều phối luồng nền, phím tắt Win32 & System Tray
│   ├── capture.py          # Chụp màn hình mss & phát hiện thay đổi khung hình
│   ├── ocr_engine.py       # RapidOCR DirectML GPU + gộp đoạn văn + lấy mẫu màu nền
│   ├── translator.py       # Bộ dịch hybrid (Google batch, MyMemory, Gemini, OpenAI, Ollama)
│   ├── glossary.py         # Bộ từ điển chuẩn Dị Nhân Chi Hạ & bảo vệ danh từ riêng
│   ├── cache.py            # Bộ nhớ đệm SQLite đa luồng
│   ├── puzzle_solver.py    # Nhận diện bàn cờ CV + đọc luật 3 sao OCR + bộ giải chính xác
│   ├── overlay.py          # Lớp phủ xuyên chuột PySide6 (Đè chữ, Khung phụ đề & Đường giải mê)
│   ├── region_selector.py  # Công cụ kéo khoanh vùng màn hình
│   ├── ui_control.py       # Thanh HUD nổi, Cài đặt & trình sửa Từ điển
│   └── win32_utils.py      # Win32 click-through, WDA_EXCLUDEFROMCAPTURE & RegisterHotKey
├── run.py
├── setup.bat
├── create_desktop_shortcut.py
├── Start_DichGame.bat
├── Start_DichGame_Silent.vbs
├── requirements.txt
├── pyproject.toml
└── LICENSE
```

## Giấy phép
MIT License — xem tệp [`LICENSE`](LICENSE).
