# Student 4 – N13 – Track C (FINAL)

Trần Ngọc Tiến – N23DCCN062. Python 3.10+; không cần pip. Mở hai terminal tại thư mục giải nén. Windows dùng `python` hoặc `py`; macOS dùng `python3`.

## 1. Chạy demo tương tác
Terminal 1: `python monitor.py`

Chờ tất cả node UP. Terminal 2: `python demo_control.py`

| Menu | Thao tác | Quan sát Terminal 1 |
|---|---|---|
| 1 | Normal workload | Threads và latency thực tế |
| 2 | High concurrency | 28 worker/node, cảnh báo THREAD_LIMIT nếu vượt ngưỡng |
| 3 | High latency | Request 1.2s, LATENCY_LIMIT khi trung bình vượt ngưỡng |
| 4 | Generate request errors | HTTP 500, error count tăng, ERROR_INCREASE |
| 5 | Crash selected node | SUSPECT → DOWN → RECOVERING → UP; TRIGGER/REPAIR/VERIFY |
| 6 | Metrics timeout / automatic isolation | Metrics bị trì hoãn 6s; SUSPECT → ISOLATED → UP; REPAIR isolated / RESUME; node từ chối request nghiệp vụ HTTP 503, không restart |
| 7 | Stop workload | Dừng tạo request |
| 0 | Exit | Thoát menu, dừng workload |

Chọn số node hoặc `a` (tất cả, chỉ với workload). Workload chạy liên tục tới khi chọn 7, đổi workload hoặc thoát. Nên chọn một node khi demo tải cao. Sau khi chuyển từ tải chậm sang bình thường, latency có thể còn cao cho tới khi cửa sổ 100 request gần nhất được thay thế. Dừng workload trước khi demo crash/timeout để dễ quan sát. Restart có thể làm error count về 0. Mỗi node có ngân sách restart mặc định 3 lần/phiên. Ctrl+C ở Terminal 1 dừng agent và các tiến trình do agent sở hữu. Không chạy đồng thời hai agent cùng cổng.

## 2. Kiểm thử
`python -m unittest -v`

`TEST_OUTPUT.txt` là kết quả chạy kiểm thử khi đóng gói. `monitor.log` được tạo khi chạy; `--no-clear` giữ các khung dashboard. Có thể demo tự động bằng `python monitor.py --demo-crash` và chạy tải hữu hạn bằng `python demo_load.py` như V2.

## 3. Tích hợp
Node A/B/C là fixture giả lập, không đại diện cho Student 1–3. Menu chỉ dùng với fixture localhost có cờ `--demo-control`; không dùng với node thật. `monitor.py` giữ giao diện metrics cũ và bổ sung tùy chọn điều khiển cô lập. Xem `INTEGRATION.md` để thống nhất metrics, command khởi động và readiness. Chưa kiểm thử với hệ thống Track C thật.

UP = reachable và ready; SUSPECT = chưa đủ số lần mất phản hồi; DOWN = đủ ngưỡng probe thất bại, không nhất thiết crash; RECOVERING = chờ readiness; ISOLATED = node đã xác nhận chặn request nghiệp vụ. `-` nghĩa là chưa có số liệu. Trong lúc thử menu 6 với node B, có thể dùng terminal thứ ba chạy `curl -i http://127.0.0.1:18102/work` (PowerShell: `curl.exe -i http://127.0.0.1:18102/work`), sau khi dashboard báo ISOLATED và trước khi RESUME: HTTP 503. Sau RESUME: HTTP 200. Nếu bỏ lỡ khoảng 6 giây, thử lại menu 6.

Zone tổng hợp các bản ghi hợp lệ hiện tại; latency là trung bình các node có mẫu, error count theo vòng đời tiến trình.
