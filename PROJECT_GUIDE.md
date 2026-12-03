# Project Open-J Guide

Tài liệu chính thức mô tả kiến trúc, cấu trúc source và cơ chế âm thanh của Project Open-J.

## Tổng quan

Project Open-J là ứng dụng game show Jeopardy! chạy bằng Python và PySide6 trên Windows. `main.py` tạo hai cửa sổ chính:

- `HostControllerWindow` trong `ui/host_controller.py`: điều khiển trận đấu, scoreboard, timer, import câu hỏi và Final Jeopardy.
- `TVDisplayWindow` trong `ui/tv_display.py`: hiển thị board, clue, Daily Double, category reveal và màn hình cuối.

Với nhiều màn hình, màn hình TV được đặt trên màn hình thứ hai khi có thể.

## Kiến trúc

```mermaid
flowchart TD
    A[main.py] --> B[DatabaseManager]
    A --> C[QuestionEngine]
    A --> D[ScoreEngine]
    A --> E[BuzzerCoordinator]
    A --> F[GameEngine]
    A --> G[AudioManager]
    A --> H[HostControllerWindow]
    A --> I[TVDisplayWindow]
    B --> J[data/questions.db]
    B --> K[data/seeds/sample_questions.json]
    F --> L[EventBus]
    G --> L
    H --> L
    I --> L
```

## Cấu trúc source

- `main.py`: entry point, khởi tạo Qt, SQLite, engines, audio, UI và định tuyến màn hình.
- `core/engine.py`: `GameEngine`, state machine, vòng chơi, Final Jeopardy và tiebreaker.
- `core/questions.py`: `QuestionEngine`, board, clue, round, category và trạng thái đã dùng.
- `core/scoring.py`: `ScoreEngine`, điểm, wager, phrasing và lịch sử undo.
- `core/buzzer.py`: `BuzzerCoordinator`, lockout và timeout cho buzzer.
- `core/event_bus.py`: Qt signals dùng làm cầu nối event giữa UI, logic và audio.
- `data/db.py`: SQLite schema, migration và seed dữ liệu.
- `data/history.py`: lịch sử trận đấu, thống kê và winner record.
- `data/models.py`: model dữ liệu của round, category, clue và player.
- `data/seeds/sample_questions.json`: dữ liệu seed JSON.
- `data/questions.db`: database runtime.
- `ui/host_controller.py`: console điều khiển host.
- `ui/tv_display.py`: màn hình trình chiếu.
- `ui/audio_manager.py`: singleton phát sound và music theo event.
- `ui/theme_manager.py`: theme XML, asset rendering và caching.
- `ui/settings_dialog.py`: cài đặt theme, font, animation và âm thanh.
- `ui/board_controller.py`, `ui/score_overlay.py`: thành phần điều khiển board và overlay.
- `localization/i18n.py`: implementation của localization manager.
- `localization/resources/*.json`: translation resources theo locale.
- `network/`: tài liệu kiến trúc buzzer/network dự kiến; chưa là phần chạy chính.

### Compatibility

`core/i18n.py` là compatibility shim cho `core.i18n.I18nManager` và `core.i18n.i18n`. Code mới nên import từ `localization`.

## Luồng hoạt động

1. `main.py` khởi tạo `QApplication`, database, engines, history manager và audio.
2. `GameEngine` điều phối vòng chơi thông qua `QuestionEngine` và `ScoreEngine`.
3. Host gửi lệnh chọn clue, cập nhật điểm, timer và Final Jeopardy.
4. TV hiển thị board, clue, Daily Double, category reveal và trạng thái cuối.
5. `EventBus` phát tín hiệu để các cửa sổ, board, scoring và audio phản ứng.

## Cài đặt và chạy

```bat
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

Ứng dụng dùng PySide6 và openpyxl; openpyxl phục vụ import question bank XLSX. Database được khởi tạo và seed tự động nếu cần.

## Localization

- Implementation: `localization/i18n.py`
- Resources: `localization/resources/en.json`, `localization/resources/vi.json`
- Import mới:

```python
from localization.i18n import i18n
text = i18n.t("daily_double")
```

`I18nManager` fallback sang English rồi fallback về key nếu không tìm thấy translation.

## Hệ thống âm thanh

`AudioManager` là singleton kế thừa `QObject`. Nó kết nối `event_bus.play_sound_event = Signal(str)`, tìm file theo key trong `sound_files`, dùng `QSoundEffect` cho WAV và `QMediaPlayer` cho media dài hoặc nén.

UI phát sự kiện bằng:

```python
event_bus.play_sound_event.emit("board_fill")
```

### Trigger thực tế

| Trigger key | Nơi phát | Hành vi |
|---|---|---|
| `board_fill` | `start_board_fill()` trong `ui/tv_display.py` | phát khi board fill được kích hoạt |
| `daily_double` | `_on_zoom_animation_finished()` trong `ui/tv_display.py` | phát hiệu ứng Daily Double |
| `think_30s` | `_on_start_30s()` trong host controller | bắt đầu timer 30 giây Final |
| `timeout` | `_on_host_timer_5s_tick()` trong host controller | phát khi timer trả lời 5 giây hết |
| `wrong` | `_adjust_score()` và Final resolve trong host controller | phát khi đáp án sai |
| `round_category_intro` | `handle_final_step(step=1)` trong TV display | giới thiệu chủ đề vòng cuối |
| `final_category_intro` | `handle_final_step(step=2)` trong TV display | mời nhập wager và reveal chủ đề |
| `outro_music` | `handle_standby_outro_music()` trong TV display | phát nhạc kết thúc/standby |

### Mapping tương thích

`AudioManager.play_sound()` chuyển các tên cũ sang key chuẩn:

- `fill` -> `board_fill`
- `think_music` -> `think_30s`
- `time_out` -> `timeout`
- `category_intro` -> `final_category_intro`

Code mới nên dùng key chuẩn.

### Quản lý file

- File âm thanh nằm trong `ui/assets/sounds/`.
- `_resolve_sound_path()` tìm và chuẩn hóa đường dẫn.
- `set_sound_file()` gán file cho một event key.
- `load_from_dict()` đồng bộ binding từ theme.
- `play_file()` dùng để preview trong settings.
- `stop_all()` dừng SFX/music đang phát.

Khi âm thanh không phát, kiểm tra key emit, file trong `ui/assets/sounds/`, và kết nối `event_bus.play_sound_event.connect(self.play_sound)`.

## Standalone Question Database

The question manager is a separate application window implemented in
`ui/question_database.py`, with its standalone launcher at
`data/question_database.py`. Launch it with `python data/question_database.py`,
or open it from the controller. Both applications use the same SQLite database,
so managed rounds, categories, and questions remain available to the game engine.
The manager presents the current database as one game, with nested rounds,
categories, and questions. XLSX import supports previewed Merge and scope-limited
Replace operations.

The controller's Advertising overlay checkbox toggles the standby promo graphic
without changing the standby background or switching display modes.

The live controller intentionally retains its existing broadcast format: two
6-by-5 board rounds, followed by Final Jeopardy and tiebreaker handling. The
database manager can store other round/category sizes, but adding those rounds as
new live controller stages is outside this refactor.

## Assets

- Ảnh runtime dùng thư mục `ui/assets/image/`.
- Nhạc và hiệu ứng nằm trong `ui/assets/sounds/`.
- Cấu hình theme nằm trong `ui/assets/theme.xml`.
- Script tạo logo nằm trong `ui/assets/make_logo.py`.
