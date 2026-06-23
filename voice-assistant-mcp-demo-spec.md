# Voice Assistant + MCP Demo — Build Spec

> Spec để mang sang **Claude Code** triển khai. Mục tiêu: demo end-to-end chứng minh tính khả thi của việc ra lệnh giọng nói tự nhiên → AI hiểu ý → gọi đúng API qua MCP → đọc kết quả.

---

## 0. Bối cảnh & quyết định nền tảng

**Nhu cầu gốc:** Ra lệnh bằng giọng nói tự nhiên ("OK Máy Chủ, cập nhật công việc hôm nay"), rảnh tay, không chạm máy. AI tự hiểu ý → chọn đúng endpoint trong nhiều endpoint phức tạp → gọi API → tóm tắt kết quả thành câu tự nhiên đọc lại.

**Insight kiến trúc cốt lõi:** Không assistant native nào (Siri / Gemini / Claude app) tự hiểu lệnh tự nhiên rồi gọi thẳng đám endpoint phức tạp. **Bắt buộc có một Gateway (LLM + tool calling) ở giữa.** Lớp trigger (wake-word) và lớp brain (LLM) tách rời — MCP server viết một lần, tái dùng cho mọi lớp trigger.

**Quyết định cho bản demo:**
- Nền tảng app: **Android (APK)** — vì không có Mac, và wake-word nền liên tục khả thi trên Android (iOS siết background mic gần như không làm được).
- Brain: **Gemini API (free tier)** — ưu tiên rẻ/free để chứng minh khả thi.
- Wake-word: **Porcupine (Picovoice, free)** — on-device, nhẹ, không stream mic lên cloud.

---

## 1. Stack chốt

| Mảng | Công nghệ | Lý do |
|---|---|---|
| API server | Python + FastAPI + VENV | Nhẹ, deploy nhanh |
| MCP server | FastMCP wrap FastAPI | Pattern tái dùng được |
| Gateway (brain) | Gemini API free + MCP client | Free tier đủ demo, function calling tốt |
| Deploy | Render / Railway free tier | Public HTTPS miễn phí, không cần thẻ |
| App | Android APK (Kotlin) | Cài được, wake-word nền OK |
| Wake-word | Porcupine (Picovoice free) | On-device, free 3 custom keyword |
| STT / TTS | Android `SpeechRecognizer` + `TextToSpeech` | Built-in, free, hỗ trợ vi-VN |

---

## 2. Kiến trúc tổng thể

```
┌─────────────────────── ĐIỆN THOẠI ANDROID ───────────────────────┐
│  App "Trợ Lý" (Kotlin, APK)                                       │
│                                                                   │
│  ForegroundService (mic, notification thường trực)                │
│    └─ Porcupine ── nghe "OK Máy Chủ" (on-device, không lên mạng) │
│            │ phát hiện wake-word                                  │
│            ▼                                                       │
│       SpeechRecognizer (STT) ── "cập nhật công việc hôm nay"     │
│            │ text                                                 │
│            ▼  HTTPS POST {text}                                  │
└────────────┼──────────────────────────────────────────────────────┘
             │ internet
             ▼
┌─────────────────────── CLOUD (Render free) ──────────────────────┐
│  GATEWAY (FastAPI)          ◄── phần "não"                        │
│    1. nhận text                                                   │
│    2. gọi Gemini API (function calling) ── kèm danh sách tool    │
│    3. Gemini chọn tool + params                                   │
│            │                                                       │
│            ▼  MCP client gọi                                      │
│  MCP SERVER (FastMCP) ── expose các endpoint thành tool          │
│            │                                                       │
│            ▼                                                       │
│  API SERVER (FastAPI) ── logic thật + data mẫu                   │
│            │ JSON kết quả                                         │
│            ▼                                                       │
│    4. Gemini tóm tắt JSON → câu tự nhiên tiếng Việt              │
└────────────┼──────────────────────────────────────────────────────┘
             │ text kết quả
             ▼
       App ── TextToSpeech đọc lên: "Đã cập nhật 3 việc hôm nay..."
```

---

## 3. Component breakdown

```
DEMO SYSTEM
│
├── [1] API SERVER (api_server.py)
│      ├── GET  /tasks/today          → việc hôm nay
│      ├── POST /tasks                 → thêm việc
│      ├── PUT  /tasks/{id}/done       → đánh dấu xong
│      ├── GET  /stats                 → thống kê
│      └── in-memory data (demo, không cần DB)
│
├── [2] MCP SERVER (mcp_server.py · FastMCP)
│      ├── tool: get_today_tasks()
│      ├── tool: add_task(title, due?)
│      ├── tool: complete_task(query)   ← LLM map "task X" → id
│      └── tool: get_stats()
│           (mỗi tool = 1 HTTP call tới API server)
│
├── [3] GATEWAY (gateway.py · FastAPI)
│      ├── POST /command  {text}
│      ├── → Gemini function calling (tools = MCP tool schemas)
│      ├── → thực thi tool Gemini chọn (qua MCP client)
│      ├── → feed kết quả lại Gemini → tóm tắt tiếng Việt
│      └── ← {speech: "..."}
│
└── [4] ANDROID APP (APK)
       ├── MainActivity ── cấu hình URL gateway, wake-word
       ├── WakeWordService (ForegroundService)
       │     ├── Porcupine engine (.ppn "OK Máy Chủ")
       │     ├── battery-exemption request
       │     └── foregroundServiceType=microphone
       ├── SpeechController ── STT (vi-VN) → text
       ├── ApiClient ── POST gateway /command
       └── SpeakController ── TTS đọc {speech}
```

---

## 4. Domain demo: Quản lý công việc (Task)

Chọn domain **task management** vì khớp lệnh mẫu ("cập nhật công việc hôm nay"). Dữ liệu in-memory, không cần DB cho demo.

**Model `Task`:** `id`, `title`, `due` (ISO date, optional), `done` (bool), `created_at`.

**Lệnh giọng nói mẫu → tool tương ứng:**
| Câu nói | Tool | Params |
|---|---|---|
| "Việc hôm nay có gì" | `get_today_tasks` | — |
| "Thêm việc gọi khách hàng lúc 3 giờ" | `add_task` | title, due |
| "Đánh dấu xong việc gọi khách hàng" | `complete_task` | query="gọi khách hàng" |
| "Thống kê công việc" | `get_stats` | — |

---

## 5. Kế hoạch triển khai theo phase (BUILD LÕI TRƯỚC)

### Phase 1 — Lõi cloud, test bằng curl (KHÔNG cần app)
- [ ] `api_server.py` — 4 endpoint, data mẫu in-memory
- [ ] `mcp_server.py` — FastMCP, 4 tool, mỗi tool gọi HTTP tới API server
- [ ] `gateway.py` — FastAPI `POST /command`, Gemini function calling + MCP client, tóm tắt tiếng Việt
- [ ] Deploy Render free → test:
      `curl -X POST .../command -d '{"text":"việc hôm nay có gì"}'`
      → nhận `{"speech":"Hôm nay bạn có 3 việc..."}`
- **Mốc chứng minh khả thi:** hết Phase 1 đã xong toàn bộ "não", chưa đụng Android.

### Phase 2 — App khung, push-to-talk
- [ ] App Android tối giản: 1 nút "Nói" → `SpeechRecognizer` (vi-VN) → POST gateway → `TextToSpeech` đọc kết quả
- **Mốc:** validate luồng giọng nói end-to-end, chưa cần wake-word.

### Phase 3 — Wake-word nền
- [ ] Tích hợp Porcupine + `ForegroundService` (`foregroundServiceType=microphone`)
- [ ] Custom keyword "OK Máy Chủ" (.ppn từ Picovoice Console)
- [ ] Request battery-optimization exemption, notification thường trực
- **Mốc:** "OK Máy Chủ" nghe được mọi lúc, kể cả màn hình tắt.

### Phase 4 — Hoàn thiện
- [ ] Đóng APK release, cài lên máy
- [ ] Quay video demo

---

## 6. Ràng buộc Android phải xử lý (Phase 3)

1. **Lắng nghe nền** → bắt buộc `ForegroundService` + notification thường trực ("App đang nghe"). Không có cách nghe mic ngầm không thông báo.
2. **Doze / battery** → xin battery-optimization exemption; wake-word engine on-device (Porcupine) để không tốn mạng/pin khi idle.
3. **Android 14+** → khai báo `android:foregroundServiceType="microphone"` + permission tương ứng trong manifest.
4. **Privacy** → wake-word nhận diện on-device; CHỈ sau khi nghe đúng wake-word mới gửi câu lệnh lên cloud. Không stream mic 24/7.

---

## 7. Biến môi trường / secrets cần chuẩn bị

| Biến | Dùng ở | Lấy từ |
|---|---|---|
| `GEMINI_API_KEY` | gateway | Google AI Studio (free) |
| `API_BASE_URL` | mcp_server | URL API server sau deploy |
| `MCP_BASE_URL` | gateway | URL MCP server sau deploy |
| `GATEWAY_SHARED_TOKEN` | gateway + app | tự sinh, chống lạm dụng endpoint public |
| `PICOVOICE_ACCESS_KEY` | app (Phase 3) | Picovoice Console (free) |

> Bảo mật demo: gateway public phải check `GATEWAY_SHARED_TOKEN` trong header. App giữ token này, KHÔNG giữ key API thật.

---

## 8. Tiêu chí "demo thành công"

- [ ] Nói "OK Máy Chủ" (màn hình tắt) → app thức dậy
- [ ] Nói "việc hôm nay có gì" → app đọc lại danh sách bằng giọng tiếng Việt tự nhiên
- [ ] Nói "thêm việc X" → API cập nhật, app xác nhận bằng giọng
- [ ] Toàn bộ chạy trên hạ tầng free, APK cài được trên máy thật

---

## 9. Câu hỏi mở / quyết định còn treo

1. **Domain demo:** mặc định là task management (khớp lệnh mẫu). Đổi nếu muốn domain khác (vd tra cứu số liệu hệ thống).
2. **Porcupine access key:** đăng ký Picovoice Console (free cá nhân) — làm ở Phase 3.
3. **Render vs Railway:** cả hai free tier OK; Render đề xuất vì HTTPS sẵn, không cần thẻ. Lưu ý free tier có cold-start (~30s ngủ sau khi idle) — chấp nhận được cho demo.
4. **STT ngôn ngữ:** mặc định `vi-VN`. Cân nhắc thêm fallback `en-US` nếu cần.

---

## 10. Gợi ý thứ tự làm trong Claude Code

1. Bắt đầu repo: 3 file Python (`api_server.py`, `mcp_server.py`, `gateway.py`) + `requirements.txt` + `README` deploy.
2. Chạy local, test bằng curl trước khi deploy.
3. Deploy từng service lên Render, nối URL qua biến môi trường.
4. Sang module Android: khởi tạo project Kotlin, làm Phase 2 (push-to-talk) trước, Phase 3 (wake-word) sau.
5. Mỗi phase có mốc test riêng — không nhảy phase khi mốc trước chưa pass.
