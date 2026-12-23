"""Phần 3 – Problem Solving: test cho 8 tình huống của EduCanteen.

Chạy trên API v2. Test của thay đổi đề xuất (3.1 Idempotency-Key, 3.8 giảm giá) đánh dấu xfail(strict=True)
trên v2 và phải PASS trên canteen_api_v3.py (đặt API_FEATURES=v3).
"""
import os
import re
import subprocess
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from jsonschema import validate

from conftest import ApiClient, account
from schemas import ORDER

V3 = os.environ.get("API_FEATURES") == "v3"
proposal = pytest.mark.xfail(not V3, strict=True, reason="thay đổi đề xuất, chỉ có trên canteen_api_v3.py")

ORDER_V3 = {**ORDER, "required": ORDER["required"] + ["subtotal", "discount"],
            "properties": {**ORDER["properties"], "subtotal": {"type": "integer", "minimum": 1000},
                           "discount": {"type": "integer", "minimum": 0}}}


def stock(api, dish_id):
    return api.get(f"/dishes/{dish_id}").json()["stock"]


@pytest.fixture
def track_orders(api, staff_headers, create_dish):
    """Ghi id đơn tạo ngoài factory (gửi song song); sau test STAFF hủy, trước khi xóa món."""
    ids = []
    yield ids
    for order_id in ids:
        api.post(f"/orders/{order_id}/cancel", headers=staff_headers)


def post_in_thread(headers, items):
    with ApiClient() as client:                          # mỗi luồng một session riêng
        return client.post("/orders", json={"items": items}, headers=headers)


class TestP31DoubleClick:
    def test_risk_without_key_double_click_creates_two_orders(self, api, new_dish, order, sv1_headers):
        first, second = order(sv1_headers), order(sv1_headers)       # bấm "Đặt món" hai lần
        assert (first.status_code, second.status_code) == (201, 201)
        assert first.json()["id"] != second.json()["id"]
        assert stock(api, new_dish["id"]) == 8                       # kho bị trừ hai lần: đây là rủi ro

    @proposal
    def test_same_key_returns_same_order_and_deducts_once(self, api, new_dish, order, sv1_headers):
        headers = {**sv1_headers, "Idempotency-Key": str(uuid.uuid4())}
        first, retry = order(headers), order(headers)
        assert (first.status_code, retry.status_code) == (201, 201)
        assert retry.json()["id"] == first.json()["id"]               # cùng một đơn
        assert retry.headers.get("Idempotent-Replayed") == "true"
        assert stock(api, new_dish["id"]) == 9                       # chỉ trừ kho một lần

    @proposal
    def test_same_key_with_different_body_returns_422(self, api, new_dish, order, sv1_headers):
        headers = {**sv1_headers, "Idempotency-Key": str(uuid.uuid4())}
        order(headers, [{"dish_id": new_dish["id"], "quantity": 1}])
        r = order(headers, [{"dish_id": new_dish["id"], "quantity": 2}])
        assert (r.status_code, r.json()["error"]["code"]) == (422, "IDEMPOTENCY_KEY_REUSED")
        assert stock(api, new_dish["id"]) == 9

    def test_different_keys_are_two_orders(self, api, new_dish, order, sv1_headers):
        a = order({**sv1_headers, "Idempotency-Key": str(uuid.uuid4())})
        b = order({**sv1_headers, "Idempotency-Key": str(uuid.uuid4())})
        assert a.json()["id"] != b.json()["id"]
        assert stock(api, new_dish["id"]) == 8


class TestP32LastPortion:
    def test_two_students_race_for_last_portion(self, api, create_dish, track_orders, sv1_headers, sv2_headers):
        dish = create_dish(name="Bánh flan QA", stock=1, price=10000).json()
        items = [{"dish_id": dish["id"], "quantity": 1}]
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda h: post_in_thread(h, items), [sv1_headers, sv2_headers]))
        track_orders.extend(r.json()["id"] for r in results if r.status_code == 201)
        assert sorted(r.status_code for r in results) == [201, 409]   # đúng một người có suất cuối
        loser = next(r for r in results if r.status_code == 409)
        assert (loser.json()["error"]["code"], loser.json()["error"]["dish_id"]) == ("OUT_OF_STOCK", dish["id"])
        assert stock(api, dish["id"]) == 0                           # không âm

    def test_burst_of_10_orders_never_oversells(self, api, create_dish, track_orders, sv1_headers, sv2_headers):
        dish = create_dish(stock=3).json()
        items = [{"dish_id": dish["id"], "quantity": 1}]
        with ThreadPoolExecutor(10) as pool:
            results = list(pool.map(lambda i: post_in_thread([sv1_headers, sv2_headers][i % 2], items), range(10)))
        track_orders.extend(r.json()["id"] for r in results if r.status_code == 201)
        codes = [r.status_code for r in results]
        assert (codes.count(201), codes.count(409)) == (3, 7)
        assert stock(api, dish["id"]) == 0


class TestP33ChangeIdInUrl:
    def test_other_student_cannot_view_order(self, api, order, sv1_headers, sv2_headers):
        created = order(sv1_headers).json()
        assert api.get(f"/orders/{created['id']}", headers=sv2_headers).status_code == 403

    def test_other_student_cannot_cancel_order(self, api, new_dish, order, sv1_headers, sv2_headers):
        created = order(sv1_headers).json()
        r = api.post(f"/orders/{created['id']}/cancel", headers=sv2_headers)
        assert r.status_code == 403
        assert api.get(f"/orders/{created['id']}", headers=sv1_headers).json()["status"] == "PENDING"
        assert stock(api, new_dish["id"]) == 9

    def test_student_cannot_change_status(self, api, order, sv1_headers, sv2_headers):
        created = order(sv1_headers).json()
        for headers in (sv1_headers, sv2_headers):                    # kể cả chủ đơn
            r = api.patch(f"/orders/{created['id']}/status", json={"status": "PREPARING"}, headers=headers)
            assert r.status_code == 403

    def test_owner_and_staff_still_allowed(self, api, order, sv1_headers, staff_headers):
        created = order(sv1_headers).json()
        assert api.get(f"/orders/{created['id']}", headers=sv1_headers).status_code == 200
        assert api.get(f"/orders/{created['id']}", headers=staff_headers).status_code == 200


class TestP34Production500:
    @pytest.mark.parametrize("value", ["", "abc", "1.5", " "], ids=["empty", "abc", "decimal", "space"])
    def test_limit_empty_or_text_returns_422(self, api, value):
        r = api.get("/dishes", params={"limit": value})
        assert r.status_code == 422
        assert (r.json()["error"]["code"], r.json()["error"]["field"]) == ("INVALID_PARAM", "limit")

    @pytest.mark.parametrize("param", ["page", "limit", "category", "available"])
    @pytest.mark.parametrize("value", ["", "abc", "-1", "1e9", "9" * 30, "%00", "x" * 1000, "²"],
                             ids=["empty", "abc", "minus_1", "1e9", "30_digits", "pct00", "1000_chars", "superscript_2"])
    def test_any_query_param_never_returns_5xx(self, api, param, value):
        r = api.get("/dishes", params={param: value})
        assert r.status_code < 500, f"{param}={value[:20]} -> {r.status_code}"


class TestP35TotalIsChecked:
    def test_total_is_sum_of_quantity_times_current_price(self, api, order, sv1_headers):
        prices = {i: api.get(f"/dishes/{i}").json()["price"] for i in (1, 6)}    # giá lấy từ GET món
        r = order(sv1_headers, [{"dish_id": 1, "quantity": 2}, {"dish_id": 6, "quantity": 1}])
        assert r.status_code == 201
        assert [x["unit_price"] for x in r.json()["items"]] == [prices[1], prices[6]]
        assert r.json()["total"] == 2 * prices[1] + 1 * prices[6] == 85000

    def test_each_line_total_uses_quantity(self, create_dish, order, sv1_headers):
        dish = create_dish(price=37000, stock=10).json()
        r = order(sv1_headers, [{"dish_id": dish["id"], "quantity": 2}])
        assert (r.json()["items"][0]["line_total"], r.json()["total"]) == (74000, 74000)


# Đoạn code SAI trích từ đề (Phần 4.1 B): địa chỉ và token GIẢ, chỉ dùng làm đối chứng cho máy quét bí mật
BAD_EXAMPLE = '''BASE = "https://canteen.example.edu.vn/api"
TOKEN = "Bearer 9f2c41d0e7b8a6c5"'''


def find_secrets(text):
    """Quét chuỗi: mật khẩu của các tài khoản test, token Bearer viết cứng, địa chỉ http(s)."""
    passwords = [os.environ.get(f"{r}_PASSWORD", "") for r in ("STAFF", "SV1", "SV2", "SV3")]
    found = [p for p in passwords if p and p in text]
    found += re.findall(r"Bearer [0-9a-f]{12,}", text)
    found += re.findall(r"https?://[^\s\"']+", text)
    return found


class TestP36SecretsInRepo:
    def test_scanner_catches_the_bad_example(self):
        assert find_secrets(BAD_EXAMPLE) == ["Bearer 9f2c41d0e7b8a6c5", "https://canteen.example.edu.vn/api"]

    @pytest.mark.parametrize("name", ["conftest.py", "schemas.py", "test_dishes.py", "test_staff.py", "test_orders.py"])
    def test_test_files_have_no_secret(self, name):
        assert find_secrets(Path(name).read_text(encoding="utf-8")) == []

    def test_suite_refuses_to_run_without_api_base(self):
        env = {k: v for k, v in os.environ.items() if k != "API_BASE"}
        done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "test_dishes.py"],
                              capture_output=True, text=True, env=env)
        assert done.returncode != 0
        assert "Chưa đặt biến môi trường API_BASE" in done.stdout + done.stderr


class TestP37IsolationAndLockout:
    def test_delete_own_dish_keeps_seed_intact(self, api, staff_headers, new_dish):
        assert api.delete(f"/dishes/{new_dish['id']}", headers=staff_headers).status_code == 204
        page = api.get("/dishes", params={"limit": 20}).json()
        assert [d["id"] for d in page["items"]] == list(range(1, 11))  # 10 món gốc còn nguyên

    def test_failed_logins_are_reset_so_shared_account_is_not_locked(self, api):
        sv1 = account("SV1")
        for _ in range(2):                                           # hai lượt chạy liên tiếp của test sai mật khẩu
            codes = [api.post("/auth/login", json={**sv1, "password": "sai"}).status_code for _ in range(2)]
            assert codes == [401, 401]
            assert api.post("/auth/login", json=sv1).status_code == 200   # reset bộ đếm, không cộng dồn
        assert api.post("/auth/login", json=sv1).status_code == 200


class TestP38Discount:
    @proposal
    @pytest.mark.parametrize("price, discount, total", [
        (99000, 0, 99000), (100000, 10000, 90000), (101000, 10100, 90900),
    ], ids=["99k_no_discount", "100k_boundary", "101k"])
    def test_discount_10_percent_from_100k(self, create_dish, order, sv1_headers, price, discount, total):
        dish = create_dish(price=price, stock=5).json()
        r = order(sv1_headers, [{"dish_id": dish["id"], "quantity": 1}])
        assert r.status_code == 201
        validate(r.json(), ORDER_V3)
        assert (r.json()["subtotal"], r.json()["discount"], r.json()["total"]) == (price, discount, total)

    @proposal
    def test_discount_uses_sum_of_lines(self, create_dish, order, sv1_headers):
        a, b = create_dish(price=50000, stock=5).json(), create_dish(price=25000, stock=5).json()
        r = order(sv1_headers, [{"dish_id": a["id"], "quantity": 1}, {"dish_id": b["id"], "quantity": 2}])
        assert (r.json()["subtotal"], r.json()["discount"], r.json()["total"]) == (100000, 10000, 90000)
