# STLab04 – API & REST API Testing: EduCanteen API

**Sinh viên:** Trần Trọng Trí – 23110216 – 23TTH · Môn Kiểm thử phần mềm (MTH10332), GV TS. Trần Anh Tuấn

Bộ API test tự động (requests + pytest + jsonschema) cho EduCanteen API: 12 requirement, Test Report v1/v2, 10 defect, regression và mutant.

## Kết quả

| | Executed | PASS | FAIL | BLOCKED | Pass rate | REQ covered |
|---|---|---|---|---|---|---|
| v1 (API gốc) | 201 | 172 | 29 | 0 | 85.6% | 12/12 |
| v2 (đã sửa) | 201 | 201 | 0 | 0 | 100.0% | 12/12 |

- Loại test: 31 positive, 131 negative, 39 edge; 21 auth test (401, 403, đơn của sinh viên khác).
- Defect: DEF-01 limit sai kiểu → 500 · DEF-02 available sai khi hết hàng · DEF-03 STUDENT xóa được món · DEF-04 trừ kho khi đơn bị từ chối · DEF-05 hủy được đơn của người khác (BOLA) · DEF-06 đổi trạng thái đơn DONE → 500 / status null · DEF-07 id, page dạng `²` hoặc quá dài → 500 · DEF-08 body có ký tự Unicode hỏng hoặc lồng quá sâu → 500, hỏng cả thực đơn · DEF-09 PATCH lưu tên món còn khoảng trắng, dài quá 60 ký tự · DEF-10 body có `NaN` (JSON hỏng) vẫn được nhận.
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

Cần Python 3.10 trở lên. Chép `.env.example` thành `.env` rồi điền tài khoản STAFF, SV1, SV2, SV3 (tài khoản mẫu ở đầu file `canteen_api.py`).

**Linux, macOS, Colab**

```bash
pip install -r requirements.txt
set -a; . ./.env; set +a
python -m uvicorn canteen_api:app --port 8000 &
sleep 3
python -m pytest -q test_dishes.py test_staff.py test_orders.py
```

**Windows PowerShell**

```powershell
pip install -r requirements.txt
Get-Content .env | Where-Object { $_ -match "=" } | ForEach-Object { $k, $v = $_ -split "=", 2; Set-Item "env:$k" $v }
$api = Start-Process python "-m uvicorn canteen_api:app --port 8000" -PassThru
Start-Sleep 3
python -m pytest -q test_dishes.py test_staff.py test_orders.py
Stop-Process $api.Id
```

- Muốn thấy các test FAIL của v1 thì đổi `canteen_api` thành `canteen_api_v1`.
- Phần 3: `python -m pytest -q test_part3.py`; chạy với `canteen_api_v3` thì đặt thêm `API_FEATURES=v3`.
- Report, mutant và Phần 4 chạy trong notebook.

Tắt rồi bật lại API trước mỗi lượt chạy, vì có một test cố tình khóa tài khoản SV3. File test không chứa mật khẩu, token hay địa chỉ API, tất cả đọc từ biến môi trường. Tài khoản trong `canteen_api.py` là tài khoản mẫu đề cho sẵn.
