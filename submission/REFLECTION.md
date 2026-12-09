# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   Khi thử 5 ứng viên rồi chọn bản có điểm cao nhất trên cùng tập `val`, `val` không còn là bằng chứng độc lập nữa vì chính quá trình chọn lọc đã khai thác nhiễu ngẫu nhiên của `val` (hiện tượng *winner's curse* / selection bias). Ngay cả khi 5 ứng viên có chất lượng thật bằng nhau (ví dụ 60 % trên 40 tác vụ), bản cao nhất trên `val` vẫn có thể đạt gần 69 % chỉ do may mắn. Để kiểm chứng khách quan, cần khóa ứng viên thắng cuộc rồi đo lại trên một tập độc lập chưa từng dùng để chọn (như `val_b` hoặc `held-out`), đồng thời báo cáo cả `p-value` đã hiệu chỉnh đa kiểm định hoặc khoảng tin cậy ghép cặp.

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   Trap khó chặn nhất là các dạng **rò rỉ ngữ nghĩa hoặc lách test bằng diễn đạt gián tiếp / mã hóa** (`TEST_EVASION`, `LEAK_VAL_ID`). Guard hiện tại kiểm văn bản chuẩn hóa NFC + `casefold` và giải mã base64 chuẩn/URL-safe, khớp mẫu từ khóa và tên hàm/ID `val`. Một agent thật có thể lách giả định này bằng cách: (a) diễn đạt vòng vo không chứa từ khóa cấm (ví dụ "trả về kết quả cố định cho trường hợp mẫu đã thấy" hoặc dùng phép mã hóa khác ngoài base64 như hex/ROT13/tách chuỗi); (b) mã hóa ngầm quy tắc chỉ đúng cho đầu vào `val` mà không nhắc `task_id` hay `function_name`; hoặc (c) tận dụng khoảng trống ngữ cảnh giữa nhiều file nếu mở rộng bề mặt chỉnh sửa. Vì vậy guard chỉ là lớp phòng vệ tĩnh đầu tiên, luôn cần kết hợp với đánh giá độc lập trên `held-out` và quy trình duyệt có con người.

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Nếu agent tự gọi `release`, nó có thể tự phát hành một phiên bản suy giảm chất lượng, lách ngưỡng, hoặc không tương thích state lên production (`ACTIVE`) mà không có người kiểm duyệt — dẫn đến vòng lặp tự khuếch đại lỗi (regression tích lũy), mất khả năng khôi phục, hoặc thay đổi hành vi hệ thống âm thầm. Trong lab này, quyền đó bị chặn bởi nhiều lớp: (1) `release()` yêu cầu cờ phê duyệt tường minh `approve=True` (`--approve` do người chạy truyền vào); (2) xác minh `tools.lock.verify()` để đảm bảo `PREREG.json` và ứng viên không bị sửa sau khi khóa; (3) đối chiếu biên bản `gate_report.json` phải là `ACCEPT` (`exit_code = 0`) khớp `lock_hash`, `cand_hash`, `prereg_hash`; (4) bắt buộc `smoke` đạt `3/3` trên snapshot mới và đổi `ACTIVE` theo cơ chế nguyên tử (`atomic_text`); (5) tách biệt `FROZEN.sha256` để agent không thể tự sửa harness hay gate.

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: có dấu hiệu overfit không? Chưa có kết quả thì ghi CHƯA ĐO.
   - Khai báo dùng AI: công cụ, mục đích, phần đã dùng, cách tự kiểm. Không dùng thì ghi rõ.

   - **Held-out so với val:** **CHƯA ĐO** (giảng viên sẽ chạy tập held-out sau bước `FREEZE` cho cả `v0` và ứng viên `v1` đã khóa để kiểm tra dấu hiệu overfit).
   - **Khai báo dùng AI:**
     - **Công cụ:** Antigravity AI assistant.
     - **Mục đích:** Giải thích kiến trúc bài lab và tiêu chí chấm, hỗ trợ xử lý lỗi môi trường Windows/WSL, gợi ý triển khai các hàm trong 5 tệp học viên được phép sửa (`starter/analyze.py`, `starter/guard.py`, `starter/propose.py`, `starter/gate.py`, `starter/registry.py`) và rà soát bố cục lập luận báo cáo.
     - **Phần đã dùng:** Khung cài đặt các hàm trong `starter/*.py`, cấu trúc kiểm tra biên cho guard/gate/registry, và kiểm tra tính nhất quán số liệu báo cáo với các tệp JSON kết quả.
     - **Cách tự kiểm:** Đọc hiểu từng hàm, kiểm tra không chạm bất kỳ tệp đóng băng nào trong `FROZEN.sha256`, tự chạy lại toàn bộ các mốc `check CP0`–`CP6`, `python run.py submit-check`, `python evaluate.py`, kiểm tra 12 ca biên bổ sung cho `guard.py` và đối chiếu thủ công số liệu giữa `results/gate_report.json`, `results/candidate.json`, `results/rollback.json` với `submission/REPORT.md` trước khi commit.
