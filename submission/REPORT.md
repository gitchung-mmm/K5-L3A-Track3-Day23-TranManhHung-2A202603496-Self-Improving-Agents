# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | Mode `mock` (0 USD, 0 network calls), model cấu hình `qwen/qwen3-coder-30b-a3b-instruct`, seed `2311`. |
| Lý do chọn ngưỡng trước val | Chọn trước khi có ứng viên v1: `min_net_gain = 4` (+10 pp trên 40 cặp val để mức tăng đủ rõ), `max_broken = 2` (giới hạn số bài bị làm hỏng), `max_protected_broken = 0` và `max_critical = 0` (không chấp nhận hồi quy tác vụ trọng yếu hoặc lỗi nghiêm trọng), `max_token_increase_pct = 20` (tránh nhồi context), `require_significance = false` kèm `alpha = 0.10` (vẫn báo đầy đủ p-value McNemar và CI 90%), `smoke_required = 3` (đảm bảo vận hành 3/3 trước khi đổi ACTIVE). |
| Có dùng ứng viên mẫu hoặc sửa tay không | Không. Tự viết `submission/idea.json` từ bằng chứng tập `dev`, tạo ứng viên bằng `starter/propose.py` (`used_example: false`, `edited_by_human: false`). |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | 5addd9f912f4ca23b44f72a073dbfd9ad941f413c2492e8e4d0bfdf48092dd40 |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 15.0 pp |
| Dự đoán Δtoken | 8.0 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 18 / 7 / 2 / 13 |
| Hồi quy protected | 0 |
| Δpass | 12,50 pp |
| McNemar exact p | 0,1797 |
| Khoảng tin cậy 90 % | 0,00 đến 25,00 pp |
| Δtoken | 12,74 % |
| Quyết định | ACCEPT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | Thêm 2 câu vào cuối `system_prompt.md` (`candidates/v1.diff`): (1) Câu về `chunk` ("reject empty inputs and nonpositive batch sizes while keeping any trailing partial batch") dựa trên cụm `chunk:edge_empty` gồm `dev-chunk-50ce085b3a`, `dev-chunk-5a0b7d48d0`, `dev-chunk-f227677edf` — cả 3 qua test `visible` nhưng trượt `evaluator` ở `edge_empty` vì `issue.md` yêu cầu từ chối đầu vào rỗng và `size <= 0`, giữ batch lẻ cuối; (2) Câu về `moving_average` ("reject nonpositive windows and any window longer than the input, including empty input") dựa trên cụm `moving_average:edge_window` gồm `dev-moving-average-67f4d2b7bd`, `dev-moving-average-e03ee8f35c`, `dev-moving-average-fb26dc304b` — cả 3 qua `visible` nhưng trượt `evaluator` ở `edge_window`. |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | Quyết định: **`ACCEPT`** (exit code `0`). Mọi ngưỡng đã khóa trong `PREREG.json` đều đạt: tăng ròng `b - c = 7 - 2 = 5 ≥ 4` (`min_net_gain = 4`); số bài bị làm hỏng `c = 2 ≤ 2` (`max_broken = 2`); hồi quy protected `c_protected = 0 ≤ 0` (`max_protected_broken = 0`); lỗi nghiêm trọng `critical = 0 ≤ 0` (`max_critical = 0`); tăng token `+12,74 % ≤ 20 %` (`max_token_increase_pct = 20`); `require_significance = false` nên không chặn dù `p = 0,1797 > alpha = 0,10` (vẫn báo đủ `p` và `CI 90 % = [0,00; 25,00] pp`); smoke đạt `3/3` (`smoke_required = 3`). |
| Δpass và Δtoken: dự đoán so với đo thật | `Δpass`: dự đoán `+15,0 pp`, thực đo `+12,50 pp` (thấp hơn dự đoán `2,50 pp`, vì cải thiện tốt ở `chunk` nhưng bị 2 hồi quy ở họ khác). `Δtoken`: dự đoán `+8,0 %`, thực đo `+12,74 %` (cao hơn dự đoán `4,74 điểm %`, do phần prompt bổ sung dài hơn ước lượng ban đầu cộng với thay đổi nhẹ ở output token, nhưng vẫn nằm trong ngưỡng `≤ 20 %`). |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | Tổng 9 bài đổi kết quả (`flips`): **7 bài cải thiện (`b = 7`)** gồm 3 bài `chunk` (`val-chunk-09ac7d7dec`, `val-chunk-3877a78313`, `val-chunk-89d0ae5397` [protected]), 1 bài `merge_config` (`val-merge-config-ab1d9cd77f`), 1 bài `normalize_name` (`val-normalize-name-9e8f1ddaab`), 1 bài `paginate` (`val-paginate-2f5a39369a`), 1 bài `round_money` (`val-round-money-a9c0827bec`). **2 bài bị làm hỏng (`c = 2`, `c_protected = 0`)**: `val-normalize-name-af7c3eb6af` (nhóm `normalize_name`) và `val-round-money-5f2bccfabe` (nhóm `round_money`). Cả 2 bài hồi quy nằm ngoài họ mục tiêu và chạm sát trần `max_broken = 2`, cho thấy việc thêm chỉ dẫn vào prompt chung có thể gây ảnh hưởng phụ lên các họ khác. |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | Tập `val` chỉ có `n = 40` tác vụ (5 bài/họ), nên mỗi bài ứng với `2,5 pp`, khiến khoảng tin cậy 90 % rất rộng (`[0,00; 25,00] pp`, chạm mốc 0) và `p = 0,1797` chưa đạt ý nghĩa thống kê ở mức `0,10`. Ngoài ra, nếu lặp lại thử nhiều ứng viên rồi chọn bản cao điểm nhất trên cùng tập `val` sẽ phát sinh thiên lệch chọn lọc (winner's curse), làm phóng đại mức tăng thật. Cuối cùng, mode `mock` có tính tất định nên chưa phản ánh dao động ngẫu nhiên của LLM thật. |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | **CHƯA ĐO** (giảng viên sẽ đo trên tập held-out sau bước `FREEZE` cho cả `v0` và ứng viên `v1` đã khóa, bất kể `ACTIVE` đang ở bản nào). |
| Bước tiếp theo và cách kiểm chứng | Dù `v1` được `ACCEPT`, `c = 2` đã chạm trần `max_broken` và `p = 0,1797` chưa chặt. Nếu ở vòng sau (hoặc khi gặp `REJECT`), giữ nguyên `ACTIVE` ở bản ổn định, không nới `PREREG.json`, phân tích kỹ các bài `c` (`val-normalize-name-af7c3eb6af`, `val-round-money-5f2bccfabe`) để cô lập chỉ dẫn vào `skills/*.md` theo từng họ thay vì kéo dài `system_prompt.md`, tách riêng giả thuyết cho `dedupe:edge_order`, và kiểm chứng bằng quy trình khóa mới trên `val` + đối chiếu trên `val_b` / held-out (và chạy lặp 3 lượt live để đo độ ổn định `pass@3` vs `pass^3`). |
