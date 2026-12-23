# STLab04 – API & REST API Testing: EduCanteen API

**Sinh viên:** Trần Trọng Trí – 23110216 – 23TTH · Môn Kiểm thử phần mềm (MTH10332), GV TS. Trần Anh Tuấn

Bộ API test tự động (requests + pytest + jsonschema) cho EduCanteen API: 12 requirement, Test Report v1/v2, 6 defect, regression và mutant.

## Kết quả

| | Executed | PASS | FAIL | BLOCKED | Pass rate | REQ covered |
|---|---|---|---|---|---|---|
| v1 (API gốc) | 175 | 160 | 15 | 0 | 91.4% | 12/12 |
| v2 (đã sửa) | 175 | 175 | 0 | 0 | 100.0% | 12/12 |

- Loại test: 35 positive, 107 negative, 33 edge; 18 auth test (401, 403, đơn của sinh viên khác).
- Defect: DEF-01 limit sai kiểu → 500 · DEF-02 available sai khi hết hàng · DEF-03 STUDENT xóa được món · DEF-04 trừ kho khi đơn bị từ chối · DEF-05 hủy được đơn của người khác (BOLA) · DEF-06 đổi trạng thái đơn DONE → 500 / status null.
- Mutant trên v2: bộ test đầy đủ KILLED 14/14, bộ chỉ kiểm tra status KILLED 1/14 (M15 là mutant tương đương).

## Cấu trúc

| File | Nội dung |
|---|---|
| `canteen_api_v1.py`, `canteen_api.py`, `canteen_api_v3.py` | API gốc, bản đã sửa (v2), bản đề xuất Phần 3 |
| `api_server.py`, `test_report.py` | Giữ nguyên từ notebook khung |
| `schemas.py`, `conftest.py` | JSON Schema; base URL, timeout, token session, factory có `yield` dọn dữ liệu |
| `test_dishes.py`, `test_staff.py`, `test_orders.py` | API test REQ-01 → REQ-12 |
| `test_part3.py`, `demo_review.py`, `demo_status_only.py` | Phần 3, Phần 4, bộ test chỉ kiểm tra status |
| `reports/v1`, `reports/v2` | Excel, HTML, CSV, JUnit XML, biểu đồ |
| `reports/test_data.*`, `reports/mutants_v2.csv`, `reports/part3_results.csv`, `reports/review_demo.csv` | Bảng test data, mutant, Phần 3, Phần 4 |
| `23110216_TranTrongTri_STLab04.ipynb` | Notebook đã chạy, còn output |

## Chạy lại từ môi trường sạch

```bash
pip install -r requirements.txt
cp .env.example .env          # điền tài khoản test, rồi nạp: set -a; . ./.env; set +a
python -m uvicorn canteen_api:app --port 8000 &
pytest -q test_dishes.py test_staff.py test_orders.py
```

Bật lại API trước mỗi lượt chạy (test khóa tài khoản dùng SV3). Không có mật khẩu, token hay địa chỉ API nào viết cứng trong file test:
mọi giá trị đọc từ biến môi trường. Tài khoản trong `canteen_api.py` là dữ liệu mẫu của API học tập chạy trong bộ nhớ, không phải tài khoản thật.
