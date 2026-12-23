# Đặc tả từng file

Tài liệu này do AI (Claude) soạn để hướng dẫn. Code trong các file bên dưới do bạn tự viết.

## Bức tranh chung

```
objective -> harness -> LLM trả lời
                 ^          |
                 |          +-- không có tool call -> completed
                 |          +-- có tool call
                 |                 |
                 |                 +-- create_incident -> dừng, chờ người duyệt
                 |                 +-- tool khác -> executor chạy
                 +---- thêm kết quả vào messages
```

| Bước | File | Phụ thuộc | Ước lượng |
|---|---|---|---|
| 1 | `types_schemas/llm.py` | không | ~50 dòng |
| 2 | `fake_llm.py` | 1 | ~20 dòng |
| 3 | `executor.py` | 1, `mock_tools.py` | ~90 dòng |
| 4 | `harness.py`, chưa có duyệt | 1, 2, 3 | ~70 dòng |
| 5 | `harness.py`, thêm duyệt | 4 | +40 dòng |
| 6 | `store.py` | 5 | ~70 dòng |
| 7 | `api.py` và LLM theo luật | 6 | ~80 dòng |

Mỗi bước: viết code, viết test, chạy `uv run pytest`, commit. Test chưa xanh thì chưa sang bước sau.

Tất cả viết kiểu đồng bộ (`def`, không `async`) cho dễ hiểu.

---

## Bước 1. `types_schemas/llm.py`

Mục đích: định nghĩa dữ liệu đi qua lại giữa LLM, harness và tool. Mọi model kế thừa `Base`.

**ToolCall**

| Field | Kiểu | Ràng buộc |
|---|---|---|
| `id` | str | không rỗng |
| `name` | str | không rỗng |
| `arguments` | `dict[str, Any]` | bắt buộc có, được phép là `{}` |

**LLMReply**

| Field | Kiểu | Mặc định |
|---|---|---|
| `text` | str | `""` |
| `tool_calls` | `list[ToolCall]` | `[]` |

Dùng `@model_validator(mode="after")` để báo lỗi khi:
- `text` rỗng và `tool_calls` cũng rỗng
- hai call trong cùng phản hồi có `id` trùng nhau

**ToolResult**

| Field | Kiểu | Ý nghĩa |
|---|---|---|
| `call_id` | str | kết quả này của call nào |
| `ok` | bool | |
| `content` | str | JSON của output, hoặc thông báo lỗi |
| `error_code` | `str \| None` | mặc định `None` |
| `attempts` | int | số lần đã chạy tool; 0 nếu chưa chạy |

**Message**

| Field | Kiểu | Ghi chú |
|---|---|---|
| `role` | `Literal["user", "assistant", "tool"]` | |
| `content` | str | |
| `tool_calls` | `list[ToolCall]` | mặc định `[]`, chỉ assistant dùng |
| `tool_call_id` | `str \| None` | mặc định `None`, chỉ tool dùng |

**RunStatus** (`StrEnum`): `running`, `waiting_approval`, `completed`, `failed`, `limit_exceeded`.

**Run**

| Field | Kiểu | Mặc định |
|---|---|---|
| `id` | str | |
| `objective` | str | không rỗng, tối đa 5000 ký tự |
| `status` | RunStatus | `running` |
| `messages` | `list[Message]` | `[]` |
| `steps` | int | 0, là số lần đã gọi LLM |
| `active_seconds` | float | 0 |
| `answer` | `str \| None` | `None` |
| `reason` | `str \| None` | `None`, lý do khi thất bại hoặc chạm giới hạn |

**Dễ sai**
- Trong `model_validator(mode="after")` phải `return self`.
- Báo lỗi bằng `raise ValueError(...)`; pydantic tự đổi thành `ValidationError`.

**Test** (`tests/test_llm_schemas.py`)
- [ ] chỉ có text: nhận
- [ ] chỉ có tool call: nhận
- [ ] có cả hai: nhận
- [ ] cả hai rỗng: từ chối
- [ ] text toàn dấu cách, không có call: từ chối
- [ ] hai call trùng id: từ chối
- [ ] `arguments` là chuỗi: từ chối
- [ ] `Run` lưu ra JSON rồi đọc lại thì bằng nhau

---

## Bước 2. `fake_llm.py`

Mục đích: đóng vai LLM, trả lần lượt những gì đã soạn sẵn.

- `LLMClient`: một `Protocol` có hàm `complete(messages: list[Message]) -> Any`. Harness chỉ biết interface này, nên sau này thay LLM thật được.
- `ScriptedLLM(replies)`:
  - lần gọi thứ n trả về phần tử thứ n
  - phần tử là một `Exception` thì `raise` nó, để giả lập LLM bị lỗi
  - hết kịch bản thì `raise RuntimeError`, không trả `None`
  - lưu lại `messages` của mỗi lần gọi vào `self.seen` để test kiểm tra được LLM đã thấy gì

**Dễ sai**
- `complete` trả dữ liệu **thô** (dict hoặc chuỗi), không phải `LLMReply`. LLM thật có thể trả sai, và việc kiểm tra là của harness.
- Lưu bản sao `list(messages)`. Nếu lưu thẳng, danh sách sẽ thay đổi theo khi harness thêm tin nhắn.

**Test**
- [ ] trả đúng thứ tự
- [ ] phần tử Exception thì raise
- [ ] hết kịch bản thì raise

---

## Bước 3. `executor.py`

Mục đích: nhận một `ToolCall`, luôn trả về một `ToolResult`. **Lỗi của tool không bao giờ làm crash harness.**

**ToolSpec** (dataclass): `name`, `func`, `input_model`, `output_model`, `needs_approval`.

Chỉ `create_incident` có `needs_approval=True`.

**TransientToolError**: exception cho lỗi tạm thời, tool ném ra khi muốn được thử lại.

**Executor(specs, timeout=5, max_attempts=3, sleep=time.sleep)**

`check(call) -> ToolResult | None`
- Tool không tồn tại: trả lỗi `unknown_tool`
- `arguments` sai schema: trả lỗi `invalid_input`
- Hợp lệ: trả `None`

`execute(call, approved=False) -> ToolResult`
1. Gọi `check`; có lỗi thì trả về luôn, `attempts=0`.
2. Tool cần duyệt mà `approved=False`: trả lỗi `approval_required`, không chạy. Đây là lớp chặn thứ hai, phòng khi harness có bug.
3. Chạy tool trong giới hạn thời gian.
4. Kiểm tra output bằng `output_model`.
5. Trả `ok=True`, `content` là JSON của output.

**Bảng lỗi**

| Chuyện gì xảy ra | `error_code` | Thử lại? | LLM thấy gì |
|---|---|---|---|
| Tool lạ | `unknown_tool` | không | tên các tool có thật |
| Input sai | `invalid_input` | không | field nào sai, vì sao |
| Chưa duyệt | `approval_required` | không | cần duyệt |
| `UnknownServiceError` | `tool_error` | không | thông báo của lỗi |
| Timeout hoặc `TransientToolError`, tool chỉ đọc | `timeout` / `temporary_error` | có, tối đa 3 lần | đã thử mấy lần |
| Timeout hoặc `TransientToolError`, `create_incident` | `outcome_unknown` | **không** | có thể đã tạo rồi, hãy kiểm tra |
| Output sai schema | `invalid_output` | không | chỉ báo output sai, không kèm nội dung |
| Exception khác | `internal_error` | không | thông báo chung, không kèm chi tiết |

Thời gian chờ giữa các lần thử: 0,2 giây rồi 0,4 giây.

Vì sao `create_incident` không được thử lại: timeout không có nghĩa là chưa tạo. Có thể incident đã được lưu nhưng phản hồi bị mất, thử lại sẽ tạo hai cái.

**Gợi ý chạy có timeout**

```python
pool = ThreadPoolExecutor(max_workers=1)
try:
    return pool.submit(work).result(timeout=1)
finally:
    pool.shutdown(wait=False)
```

**Dễ sai**
- Đừng dùng `with ThreadPoolExecutor()`: khi thoát khối `with`, nó chờ tool chạy xong, nên timeout mất tác dụng.
- Timeout chỉ khiến mình ngừng chờ. Thread vẫn chạy tiếp ở nền; ghi điều này vào phần hạn chế.
- `output_model.model_validate(x)` không kiểm tra lại nếu `x` đã là một model. Hãy đổi sang dict bằng `x.model_dump()` trước.
- Nhận `sleep` qua tham số, để test không phải chờ thật.

**Test** (`tests/test_executor.py`), dùng tool giả viết ngay trong test:
- [ ] chạy thành công, `attempts=1`
- [ ] tool lạ và input sai: tool không chạy lần nào
- [ ] lỗi tạm thời 2 lần rồi thành công: `attempts=3`, đã chờ `[0.2, 0.4]`
- [ ] lỗi tạm thời mãi: dừng sau 3 lần
- [ ] tool chạy quá lâu: `timeout`
- [ ] tool trả output sai: `invalid_output`
- [ ] tool ném `KeyError`: `internal_error`, `content` không chứa chi tiết
- [ ] `create_incident` chưa duyệt: không chạy
- [ ] `create_incident` timeout: chỉ chạy 1 lần, `outcome_unknown`

---

## Bước 4. `harness.py`, chưa có duyệt

Mục đích: vòng lặp chính.

**Harness(llm, executor, max_steps=10, max_seconds=60, clock=time.monotonic)**

Tạm lưu các run trong `self.runs: dict[str, Run]`. Bước 6 sẽ thay bằng SQLite.

`start(objective) -> Run`: tạo run có `id` ngẫu nhiên (`uuid4().hex`), thêm message `user`, rồi gọi `_advance(run)`.

`_outstanding(run) -> list[ToolCall]`: các call trong message assistant cuối cùng mà chưa có message `tool` nào sau nó trả lời. Nhờ hàm này, chỉ cần nhìn `messages` là biết đang làm dở việc gì.

`_advance(run) -> Run`, lặp:

1. Với từng call trong `_outstanding(run)`: chạy executor, thêm một message `tool` có `tool_call_id`.
2. `steps >= max_steps`: kết thúc `limit_exceeded`, ghi `reason`.
3. Hết `max_seconds`: kết thúc `limit_exceeded`, ghi `reason`. Kiểm tra trước mỗi lần gọi LLM **và** trước mỗi tool.
4. `steps += 1`, gọi `llm.complete(messages)`. LLM ném exception: kết thúc `failed`.
5. Kiểm tra phản hồi:
   - là chuỗi thì dùng `LLMReply.model_validate_json`, còn lại dùng `LLMReply.model_validate`
   - sai: thêm message `user` nói rõ sai gì và yêu cầu trả lại, rồi quay lại đầu vòng lặp
   - sai 3 lần **liên tiếp**: kết thúc `failed`
6. Thêm message `assistant`.
7. Không có tool call: `answer = text`, kết thúc `completed`.

**Dễ sai**
- Phản hồi sai vẫn phải tính vào `steps`, nếu không LLM hỏng có thể lặp mãi.
- Bộ đếm lỗi liên tiếp về 0 sau một phản hồi đúng.
- Không đưa nguyên văn exception của LLM vào `reason`, vì có thể lộ thông tin nội bộ.
- `messages` thô của LLM có thể sai kiểu bất kỳ, kể cả `None`; `model_validate` ném `ValidationError` cho trường hợp đó.

**Test** (`tests/test_harness.py`)
- [ ] status, rồi search, rồi trả lời: `completed`, `steps=3`
- [ ] hai call trong một phản hồi: LLM thấy đủ hai kết quả, đúng `tool_call_id`
- [ ] tool lỗi: LLM nhận được lỗi, run vẫn `completed`
- [ ] LLM gọi tool mãi: `limit_exceeded`, `steps == max_steps`
- [ ] hết thời gian (dùng `clock` giả): `limit_exceeded`
- [ ] JSON hỏng một lần rồi đúng: `completed`
- [ ] hỏng mãi: `failed`
- [ ] LLM ném exception: `failed`, chương trình không crash

---

## Bước 5. Thêm duyệt vào `harness.py`

**Đổi trong `_advance`**, khi gặp một call cần duyệt:
1. Gọi `executor.check(call)` trước. Input sai thì trả lỗi cho LLM luôn, không làm phiền người duyệt.
2. Hợp lệ: đặt `status = waiting_approval`, lưu lại, rồi **`return`**.

`pending_call(run) -> ToolCall | None`: khi run đang `waiting_approval`, trả call đầu tiên trong `_outstanding(run)`; ngược lại trả `None`.

`decide(run_id, call_id, approved) -> Run`:
1. Run không tồn tại: ném `RunNotFound`.
2. Run không chờ duyệt, hoặc `call_id` khác với call đang chờ: ném `ApprovalError`.
3. Đặt `status = running`.
4. Duyệt: `executor.execute(call, approved=True)`. Từ chối: tạo `ToolResult` lỗi `user_denied`.
5. Thêm message `tool`, rồi gọi `_advance(run)`.

**Dễ sai**
- Không gọi `input()` trong harness. Hàm phải dừng và trả về, API mới dùng được.
- Không lưu kiểu "call_id này đã duyệt". LLM có thể dùng lại `id` cũ ở bước sau và được duyệt nhầm. Duyệt call nào thì chạy ngay call đó, một lần.
- `call_id` là bắt buộc, để người bấm hai lần không duyệt nhầm hành động kế tiếp.
- Thời gian chờ người không tính vào `max_seconds`: chỉ cộng `active_seconds` khi `_advance` đang chạy.

**Test**
- [ ] gặp `create_incident`: `waiting_approval`, 0 incident
- [ ] duyệt: `completed`, đúng 1 incident
- [ ] từ chối: 0 incident, LLM thấy `user_denied`
- [ ] duyệt lần hai cùng call: `ApprovalError`, vẫn 1 incident
- [ ] sai `call_id`: `ApprovalError`, vẫn đang chờ
- [ ] hai incident trong một phản hồi: phải duyệt hai lần
- [ ] severity sai: không hỏi người duyệt

---

## Bước 6. `store.py`

Mục đích: tắt chương trình rồi mở lại vẫn duyệt tiếp được, và có lịch sử để xem lại.

**Bảng**

```
runs:   id (khoá chính), status, data (JSON của Run), created_at, updated_at
events: id (tự tăng), run_id, type, data (JSON), created_at
```

**Store(path)**

| Hàm | Việc |
|---|---|
| `save(run)` | thêm mới hoặc cập nhật |
| `load(run_id)` | trả `Run`, không có thì ném `RunNotFound` |
| `claim(run_id) -> bool` | đổi `waiting_approval` thành `running` bằng **một** câu `UPDATE ... WHERE id=? AND status='waiting_approval'`; trả `True` nếu `rowcount == 1` |
| `add_event(run_id, type, data)` | ghi một sự kiện, đồng thời in một dòng log JSON |
| `events(run_id)` | theo thứ tự `id` |

**Sự kiện:** `run_started`, `llm_replied`, `llm_malformed`, `tool_finished`, `approval_requested`, `approval_decided`, `run_finished`.

**Đổi trong harness**
- Thay `self.runs` bằng store; lưu sau mỗi message mới.
- Trong `decide`: kiểm tra `call_id` xong thì gọi `claim`; trả `False` thì ném `ApprovalError`. Nhờ vậy hai người duyệt cùng lúc chỉ một người thắng.

**Dễ sai**
- Luôn dùng `?` cho giá trị, không ghép chuỗi SQL.
- `with sqlite3.connect(...)` chỉ commit, không đóng kết nối. Dùng thêm `contextlib.closing`.
- `MockTools` giữ incident trong bộ nhớ, nên tắt chương trình là mất. Ghi vào phần hạn chế.
- Nếu chương trình chết đúng lúc đang tạo incident, run sẽ kẹt ở `running`. Cũng ghi vào phần hạn chế.

**Test**
- [ ] lưu rồi đọc lại bằng một `Store` khác, cùng file
- [ ] tạo harness mới với cùng file rồi duyệt tiếp được
- [ ] `claim` hai lần: `True` rồi `False`
- [ ] thứ tự sự kiện của một run có duyệt

---

## Bước 7. `api.py`

Cài: `uv add fastapi uvicorn` và `uv add --dev httpx`.

| Endpoint | Body | Trả về |
|---|---|---|
| `POST /runs` | `{"objective": "..."}` | 201 và run |
| `GET /runs/{id}` | | 200, hoặc 404 |
| `POST /runs/{id}/approval` | `{"call_id": "...", "approved": true}` | 200, 404, hoặc 409 nếu `ApprovalError` |
| `GET /runs/{id}/events` | | 200, hoặc 404 |

Phản hồi của run nên kèm `pending_call`, để người duyệt thấy title, description và severity.

**LLM cho API:** `ScriptedLLM` chỉ trả kịch bản cố định, còn API nhận objective bất kỳ. Cần thêm `RuleLLM` đơn giản, chỉ nhìn vào `messages`:
1. Chưa có kết quả tool nào: objective có tên service thì gọi `get_service_status`, không thì gọi `search_knowledge_base`.
2. Service `down` và chưa xin tạo incident: gọi `create_incident`.
3. Còn lại: tóm tắt kết quả và trả lời.

**Dễ sai**
- Viết endpoint bằng `def`, không phải `async def`, vì harness là đồng bộ và sẽ chặn cả server.
- Tách hàm `create_app(harness)` để test truyền harness giả vào được.

**Test** (dùng `TestClient`)
- [ ] tạo run rồi đọc lại
- [ ] duyệt, từ chối, duyệt lần hai (409)
- [ ] objective rỗng (422), run lạ (404)

---

## Đối chiếu với đề

| Yêu cầu | Bước |
|---|---|
| Nhận objective qua API hoặc CLI | 7 |
| Vòng lặp LLM và tool | 4 |
| Kiểm tra input và output của tool | 3 |
| State và lịch sử | 1, 6 |
| Lỗi tool, timeout, retry | 3 |
| LLM trả sai định dạng | 4 |
| Chống lặp vô hạn | 4 |
| Duyệt trước `create_incident` | 5, và lớp chặn ở 3 |
| Log hoặc trace | 6 |
| Test | mọi bước |
