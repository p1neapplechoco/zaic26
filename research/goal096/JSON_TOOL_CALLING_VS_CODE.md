# JSON tool calling vs language-to-code: có train được không?

Ghi chú kỹ thuật cho Zalo AI Challenge 2026 – DataMate (model ≤15B, offline, Penalized Accuracy); cập nhật theo frozen V45 và các thí nghiệm goal096.

## Kết luận

Train được trên kiến trúc V45 hiện tại, không cần chuyển sang sinh code trước. Mục tiêu là đưa khả năng lập plan vào weights để giảm phụ thuộc few-shot; target SFT có thể đơn giản là `question + business context + tool schema → JSON plan đúng`.

V45 được chọn vẫn dùng checkpoint Gemma gốc và few-shot, không gắn adapter của dự án. Các pilot LoRA bên dưới thuộc những bản nghiên cứu sau V45. Xem [model và dữ liệu của bản được chọn](../../training_code/README.md).

## Bộ tool thực tế của V45

V45 có **52 measure trong catalog, tối đa 51 được đưa cho model**; `cash_in` luôn bị ẩn. Số measure được bật còn phụ thuộc rulebook và dữ liệu của từng business. Riêng `delivered_qty` cần profile xác nhận khả năng đọc dữ liệu giao hàng và đơn vị hợp lệ.

Có thể nhóm 51 measure được phép xuất hiện như sau:

| Nhóm | Số measure | Ví dụ |
| --- | ---: | --- |
| Bán hàng, đơn, khách, nhân viên | 15 | `revenue`, `order_count`, `gross_profit`, `active_days` |
| Nhập hàng, tồn kho, hạn dùng | 11 | `import_qty`, `stock`, `expiring_lots` |
| Công nợ, trả góp | 9 | `debt_left`, `debt_age`, `instalments_due` |
| Giao hàng | 3 | `delivery_batches`, `delivery_orders`, `delivered_qty` |
| Ưu đãi, phí, tiền phải trả | 5 | `voucher_total`, `ship_total`, `tradein_total`, `customer_pays` |
| Sửa chữa, bảo hành | 6 | `warranty_rate`, `repeat_plates`, `commission` |
| Sự kiện giá | 2 | `price_effect`, `price_change_date` |

Nguồn frozen V45: [catalog](frozen-v45/src/plan/schema.py), [lọc surface cho model](frozen-v45/src/plan/json_schema.py), [gates theo rulebook](frozen-v45/src/plan/rules.py). Các nhóm trong bảng là cách phân loại để giải thích; không phải bảy registry riêng trong code.

## Đây là ngôn ngữ truy vấn JSON, không phải 51 function call độc lập

Model sinh một plan: measure kết hợp với filter, thời gian, grouping, ranking và 6 phép so sánh (`pct_change`, `diff`, `share`, `pct_vs`, `trend`, `gt`). Code compile plan thành SQL rồi thực thi trên DuckDB. Model gửi structured output qua `response_format=json_schema`; nhánh planner V45 không cho model tự viết SQL hay Python tùy ý. Xem [pipeline](frozen-v45/src/plan/pipeline.py) và [compiler](frozen-v45/src/plan/compiler.py).

DSL có khả năng kết hợp các phép toán đã hỗ trợ, nhưng không có biểu thức tổng quát. Ví dụ, phép trừ giữa hai measure hiện chỉ hỗ trợ `import_qty - qty`, với các ràng buộc về đơn vị và phạm vi mặt hàng trong [schema](frozen-v45/src/plan/schema.py).

Vì vậy SFT ban đầu không bắt buộc phải có trajectory nhiều lượt. Trajectory `lỗi → observation → sửa` cần khi muốn dạy recovery.

## Dữ liệu và thử nghiệm đã có trong repo

- **Dữ liệu:** V45 có **1.779 DEV case với 3.496 initial-plan sample** khớp đáp án được chọn, tương ứng 1.932 cặp `(case, plan)` khác nhau. Đây là ứng viên chưa chứng nhận ngữ nghĩa, chưa thể đưa hết vào train, vì đáp án số đúng có thể đến từ plan sai. Xem [V45 DEV teacher inventory](V45_DEV_TEACHER_INVENTORY.md).
- **LoRA pilot:** một bản nghiên cứu sau V45 đã train **25 mẫu, 4 optimizer update** và đánh giá trên **394 context validation** với cùng điều kiện giữa hai nhánh. PA của base **0.941624 → adapter 0.931472**; adapter bị loại. Điểm này thuộc source/config của pilot, không phải phép đo trực tiếp fine-tuning frozen V45. Kết quả chưa đủ để kết luận fine-tuning không hiệu quả nói chung. Xem [paired394 result](TRAIN25_PAIRED394_RESULT.md).

Khớp gold là bộ lọc ban đầu, không chứng nhận được measure, entity, điều kiện lọc, đơn vị, kỳ thời gian, mẫu số và output shape. Các chiều này cần được kiểm tra trước khi dùng plan làm supervision.

## Ba điểm cần phân biệt

1. **Tool JSON không đồng nghĩa phải học từ đầu.** Model hiện có đã sinh được DSL này bằng prompting; SFT học thêm ánh xạ vào DSL cụ thể.
2. **Constrained decoding chỉ bảo vệ cấu trúc.** Plan hợp schema vẫn có thể chọn sai measure, kỳ thời gian hoặc mẫu số. Đặt SQL trong một trường string của JSON cũng không tự kiểm chứng nội dung SQL.
3. **Sinh SQL không bắt buộc viết lại rulebook mỗi lần.** SQL có thể truy vấn các semantic view đã áp nghiệp vụ; hướng lai có thể tận dụng lớp này.

## Hướng đề xuất

Giữ executor hiện tại, chứng nhận thêm dữ liệu question→plan, rồi so sánh **base/LoRA × 0/2 few-shot** dưới cùng tools, rules và ngân sách inference. Chẩn đoán cần phân biệt lỗi chọn plan, lỗi chuẩn bị dữ liệu và câu hỏi không biểu diễn được bằng DSL. Nếu nhóm cuối chiếm tỷ trọng đáng kể, việc mở thêm `run_sql` trên semantic views có cơ sở rõ hơn. Hiện chưa có so sánh trực tiếp đủ để chọn hướng lai thay V45.

Với thí nghiệm **SFT chỉ sinh plan**, tính loss trên JSON plan và token kết thúc lượt của assistant; mask phần prompt, few-shot và observation. Pilot153 dùng mục tiêu JSON/EOT; pilot25 sau đó dùng toàn bộ continuation gốc đã duyệt, gồm phần suy luận và plan, nên không phải plan-only. Nếu train recovery, phải giữ đúng context tương ứng; không ghép plan đã sửa với prompt ban đầu thiếu phản hồi lỗi. Xem [initial-plan export](finetuning/current-export/README.md) và [raw-continuation export](runs/clean-train128-raw-id-export/README.md).

Tách `business_id` của validation khỏi cả target huấn luyện lẫn pool few-shot để đo khả năng chuyển sang business không có trong tập tối ưu; bổ sung kiểm tra theo template hoặc tổ hợp phép toán khi cần. Bộ394 validation hiện có từng được đánh giá trước đây, nên kết quả trên đó chưa chứng minh generalization trên tập kiểm thử chưa từng được quan sát. Xem [phân chia dữ liệu hiện có](CLEAN_TEACHER_INPUTS.md).
