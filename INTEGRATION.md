# Giao diện tích hợp đề xuất – Student 4 FINAL

Không áp đặt số lượng node, vai trò, ngôn ngữ hoặc giao thức nghiệp vụ. Giao diện giám sát hiện tại là HTTP/JSON; nếu nhóm chọn giao thức khác, cần adapter tại `probe()` hoặc một HTTP bridge. Đây là hợp đồng đề xuất, chưa được nhóm xác nhận.

## 1. Metrics endpoint
Mỗi node đang chạy cần cung cấp endpoint `GET /metrics` (đổi được qua `metrics_path` trong cấu hình), HTTP 200 với JSON:
```json
{"active_threads": 3, "request_latency_ms": 12.5, "error_count": 2, "ready": true}
```
- active_threads: số nguyên không âm; quy ước đề xuất là số worker thread đang xử lý request nghiệp vụ đồng thời, không đếm probe. Nếu nhóm dùng total live threads, phải thống nhất ngữ nghĩa tất cả node.
- request_latency_ms: số thực hữu hạn không âm, trung bình thời gian xử lý request nghiệp vụ đã kết thúc (demo: 100 request gần nhất, gồm request lỗi); null nếu chưa có mẫu. Không thay bằng RTT của probe.
- error_count: số nguyên không âm, lỗi nghiệp vụ tích lũy trong vòng đời tiến trình (demo: HTTP 500); không tính lỗi probe vào bộ đếm node.
- ready: boolean; true chỉ khi node đủ điều kiện phục vụ. Backup phải hoàn tất quy trình catch-up theo chính sách Student 2; Primary phải có quyền ghi hợp lệ theo Student 1. Node phải tự chặn nghiệp vụ khi chưa ready. Agent không tự quyết định quyền ghi hay trạng thái sao chép.

## 2. Cấu hình
Sao chép integration.example.json thành integration.json, thêm mọi node chạy thực tế vào nodes, đặt id duy nhất, url, metrics_path nếu cần. Chạy `python monitor.py --config integration.json`. Mặc định node bên ngoài chỉ được giám sát, không tự restart. Muốn agent quản lý tiến trình cùng máy, thống nhất lệnh khởi động và thư mục làm việc (hiện là thư mục chứa monitor.py; dùng đường dẫn tuyệt đối nếu code ở nơi khác). Đặt launch=true, auto_restart=true, command là danh sách đối số, `{python}` dùng interpreter hiện tại. Không dùng shell; chỉ điều khiển tiến trình agent sở hữu. Không chạy đồng thời một node theo cách thủ công và bằng agent. Cấu hình chỉ dùng từ nguồn tin cậy. Với tiến trình từ xa/container, cần adapter quản lý riêng; không tuyên bố đã hỗ trợ.

Reference input mặc định: interval 1s, timeout .5s, failure_threshold 2 lần liên tiếp, startup_grace 3s, cooldown 2s, max_restarts 3 lần/node/phiên chạy, latency_limit_ms 250, threads_limit 20, error_increase_limit 3 lỗi tăng giữa hai mẫu hợp lệ. Có thể ghi đè các khóa này tại cấp gốc JSON. Ngưỡng là lựa chọn demo, không phải số liệu bắt buộc của thầy.

## 3. Phục hồi
Chỉ restart khi đủ số probe thất bại và có bằng chứng tiến trình do agent sở hữu đã thoát. Timeout của tiến trình vẫn sống không gây restart, tránh duplicate primary; nếu node hỗ trợ isolation, agent yêu cầu chặn request nghiệp vụ. Restart giữ nguyên command; không xóa dữ liệu. Kiểm tra ready sau restart; không tự xác nhận nhất quán dữ liệu. Giới hạn số lần thử kể cả khởi động lỗi. Isolation là tùy chọn theo node (xem mục 3a). Nếu không thể liên hệ endpoint điều khiển, agent giữ DOWN và báo ISOLATION_FAILED, không tuyên bố đã cô lập. Cần thống nhất chính sách phục hồi và quyền ghi trước khi bật restart trên Primary thật.

## 3a. Isolation (tùy chọn)
Để tích hợp, node hỗ trợ hai endpoint POST được cấu hình bằng `isolate_path` và `resume_path`, bật `auto_isolate: true` (mặc định false). Ví dụ `/control/isolate` và `/control/resume`. Hai endpoint phải idempotent; phản hồi HTTP 200 với JSON `{"isolated": true}` hoặc `{"isolated": false}` tương ứng, chỉ xác nhận sau khi hành động đã thực hiện. Node cô lập phải từ chối request nghiệp vụ mới (ví dụ HTTP 503) nhưng vẫn cho phép metrics và control. Request đang chạy trước khi cô lập có thể hoàn tất; đây không phải cô lập mạng. Metrics nên trả thêm `isolated` (boolean) và `ready` thể hiện đủ điều kiện phục vụ nếu gỡ cô lập, gồm catch-up/quyền ghi nếu cần. Resume phải tự kiểm tra điều kiện an toàn trước khi mở lại nghiệp vụ. Chỉ bật trên node tin cậy và được nhóm thống nhất; node thật cần bảo vệ các endpoint điều khiển bằng mạng quản trị riêng hoặc adapter xác thực phù hợp. Demo chỉ chạy loopback, không triển khai xác thực sản xuất. Nếu cả metrics và control đều mất liên lạc thì không đảm bảo cô lập từ xa; không tự đánh dấu thành công. Không tự can thiệp cơ chế leader election/replication.

## 4. Đối chiếu giáo trình (không phải rubric)
- Figure 2-16 / Sec 2.4.1: `probe` (metric estimation), `FeedbackAnalysis` (reference comparison), `RepairPolicy` (trigger), `NodeManager` (adjustment), `Monitor.cycle` (đo lại và VERIFY). Cảnh báo threads/latency/error không tự gây restart.
- Figure 2-17 / Sec 2.4.2: `metric_record`, `aggregate`, `dashboard`: bản ghi tại node, tổng hợp một Zone. Không triển khai gossip và phân cấp nhiều tầng; đây là Astrolabe-style, không phải Astrolabe đầy đủ.
- Sec 2.4.4: phát hiện lỗi, repair policy rõ ràng, node manager, kiểm tra readiness. Phục hồi trạng thái dữ liệu là trách nhiệm node thực, chưa kiểm thử tích hợp. Monitoring agent là điểm giám sát tập trung, không tự phục hồi chính nó.

## 5. Demo FINAL
`demo_control.py` là công cụ kiểm thử riêng, không thuộc giao diện nghiệp vụ. Các endpoint `/demo/info`, `/demo/crash`, `/demo/timeout` chỉ có trong fixture loopback khi bật `--demo-control` (info trả 404 nếu tắt). Không đưa các endpoint tiêm lỗi vào node thật. Crash được tạo bằng việc fixture tự kết thúc tiến trình; monitor độc lập phát hiện và restart theo RepairPolicy. Timeout trì hoãn phản hồi metrics 6 giây, không tắt tiến trình; agent sử dụng endpoint điều khiển độc lập để cô lập và gỡ cô lập sau khi metrics báo ready. Các workload tạo HTTP request thực, không thay đổi metrics trực tiếp. Giao diện metrics HTTP/JSON tương thích V2; isolation được bật riêng bằng cấu hình.
