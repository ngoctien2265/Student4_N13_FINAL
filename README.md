# Student 4 - N13 - Track C (FINAL)

Trần Ngọc Tiến - N23DCCN062

Agent giám sát và tự phục hồi node (health check, metrics, tự động restart/isolate) viết bằng Python 3.10+, không cần cài thêm thư viện.

## Chạy demo

```bash
# Terminal 1: khởi động agent + các node demo
python monitor.py

# Terminal 2: menu điều khiển demo
python demo_control.py
```

Chi tiết các kịch bản demo (tải cao, latency, lỗi HTTP, crash node, timeout metrics) xem tại [HUONG_DAN_CHAY.md](HUONG_DAN_CHAY.md).

## Kiểm thử

```bash
python -m unittest -v
```

Kết quả tham khảo: `TEST_OUTPUT.txt`.

## Thành phần

| Tệp | Mô tả |
|---|---|
| `monitor.py` | Agent giám sát, phát hiện lỗi và tự phục hồi |
| `demo_node.py` | Node giả lập phục vụ metrics và các endpoint điều khiển |
| `demo_control.py` | Menu tương tác để tạo kịch bản demo |
| `demo_load.py` | Sinh tải hữu hạn (V2) |
| `demo.json` | Cấu hình 3 node demo (A/B/C) |
| `INTEGRATION.md` | Hợp đồng tích hợp metrics/command với hệ thống Track C |
