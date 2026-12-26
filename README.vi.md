# Ops agent

[English](README.md)

Trợ lý vận hành nhỏ, viết bằng Python, không dùng framework agent. Bạn đưa một mục tiêu
(objective), LLM chọn tool, harness chạy tool rồi đưa kết quả lại cho LLM, lặp đến khi có câu trả
lời. Riêng `create_incident` luôn phải chờ người duyệt.

LLM hiện tại (`RuleLLM`) là bản giả lập theo vài luật cố định, nên không cần API key.

## Chạy

Cần có [uv](https://docs.astral.sh/uv/).

```sh
uv sync
uv run pytest
uv run python main.py
```

Mở <http://127.0.0.1:8000/docs> để thử trên trình duyệt, hoặc dùng curl:

```sh
# email-worker đang "down", nên run dừng ở waiting_approval
curl -X POST http://127.0.0.1:8000/runs \
  -H 'Content-Type: application/json' -d '{"objective": "Check email-worker"}'

# Lấy "id" và "pending_call.id" ở kết quả trên để duyệt (false là từ chối)
curl -X POST http://127.0.0.1:8000/runs/<id>/approval \
  -H 'Content-Type: application/json' -d '{"call_id": "<pending_call.id>", "approved": true}'

# Xem lại từng bước đã xảy ra
curl http://127.0.0.1:8000/runs/<id>/events
```

## Cấu trúc

```
main.py                    ghép các phần lại và chạy server

api/                       NHẬN YÊU CẦU QUA HTTP
  app.py                   tạo app, đổi lỗi thành mã 404 và 409
  rate_limiter.py          giới hạn số run mới, quá thì trả 429
  controllers/
    run_controller.py      các endpoint: nhận request, gọi service
  services/
    run_service.py         gọi harness và tạo response, không biết gì về HTTP
  schemas/
    run_schemas.py         dạng dữ liệu của request và response

harness/                   ĐIỀU PHỐI: hỏi LLM, chạy tool, lặp lại
  harness.py               cửa vào: start, decide, get_run, get_events
  run_loop.py              vòng lặp chính, 5 bước
  conversation.py          đọc messages: call nào chưa có kết quả, id nào đã dùng
  reply_parser.py          kiểm tra câu trả lời của LLM
  run_timer.py             tính thời gian làm việc, không tính lúc chờ duyệt
  run_recorder.py          sửa run rồi lưu ngay
  errors.py                các loại lỗi

executor/                  CHẠY MỘT TOOL AN TOÀN
  executor.py              kiểm tra, chạy, thử lại
  tool_spec.py             mô tả một tool
  tool_registry.py         danh sách tool; thêm tool mới ở đây
  timeout.py               chạy một hàm với thời gian chờ tối đa
  results.py               tạo kết quả thành công hoặc thất bại
  errors.py                lỗi tạm thời

core_model/                LLM
  llm_client.py            harness cần gì ở một LLM
  rule_llm.py              LLM giả lập theo luật, API đang dùng
  fake_llm.py              LLM trả lời theo kịch bản, dùng trong test

store/                     LƯU VÀO SQLITE
  database.py              mở file, tạo bảng
  run_store.py             lưu và đọc run
  event_store.py           lưu và đọc sự kiện
  errors.py                lỗi không tìm thấy run

tools/mock_tools.py        ba tool giả lập
types_schemas/             dạng dữ liệu dùng chung
  schemas.py               input và output của tool
  llm.py                   tool call, tin nhắn, run
  validation.py            đổi lỗi pydantic thành câu dễ đọc
```

## Đọc code theo thứ tự nào

1. `types_schemas/schemas.py`, `types_schemas/llm.py`: dữ liệu có dạng gì.
2. `tools/mock_tools.py`: ba tool làm gì.
3. `executor/tool_spec.py`, rồi `executor/executor.py`: chạy một tool.
4. `harness/harness.py`: bắt đầu từ hàm `start`.
5. `harness/run_loop.py`: hàm `advance`, phần quan trọng nhất.
6. `harness/harness.py`, hàm `decide`: chuyện gì xảy ra khi có người duyệt.
7. Các file còn lại, khi bạn gặp chúng trong lúc đọc.

Ví dụ sử dụng nằm trong `tests/`: `test_executor.py`, `test_run_loop.py`, `test_approval.py`,
`test_store.py`, `test_api.py`. Thiết kế và các hạn chế nằm trong [docs/REPORT.md](docs/REPORT.md).

## Trạng thái của một run

| Trạng thái | Ý nghĩa |
|---|---|
| `running` | đang chạy |
| `waiting_approval` | chờ người duyệt, xem `pending_call` |
| `completed` | xong, xem `answer` |
| `failed` | LLM lỗi, hoặc trả sai định dạng 3 lần liên tiếp, xem `reason` |
| `limit_exceeded` | quá 10 bước hoặc 60 giây, xem `reason` |

## Hạn chế

- API không có đăng nhập. Chỉ chạy trên máy cá nhân.
- Giới hạn 20 run mới trong 60 giây là dùng chung cho mọi người gọi, tắt chương trình thì đếm lại.
- Incident chỉ nằm trong bộ nhớ, tắt chương trình là mất. Run và sự kiện thì vẫn còn.
- Chương trình chết giữa chừng thì run kẹt ở `running`, chưa có lệnh chạy tiếp.
- Tool bị timeout vẫn chạy nốt ở nền, harness chỉ ngừng chờ nó.
- Giới hạn 60 giây được kiểm tra giữa các bước, không cắt ngang LLM hay tool đang chạy.
  Thời gian chạy hành động vừa được duyệt không tính vào giới hạn này.
- Log và sự kiện ghi nguyên nội dung, nên đừng đưa mật khẩu vào objective.
