"""Cấu hình chung cho test EduCanteen API: base URL, client có timeout, token, dữ liệu tự tạo và tự dọn."""
import itertools
import os

import pytest
import requests

BASE_URL = os.environ.get("API_BASE", "")               # địa chỉ API chỉ đọc từ biến môi trường
TIMEOUT = float(os.environ.get("API_TIMEOUT", "5"))     # giây: request không bao giờ treo mãi


class ApiClient(requests.Session):
    """requests.Session gắn sẵn base URL và timeout."""

    def request(self, method, path, **kwargs):
        kwargs.setdefault("timeout", TIMEOUT)
        return super().request(method, BASE_URL + path, **kwargs)


@pytest.fixture(scope="session")
def api():
    if not BASE_URL:
        pytest.exit("Chưa đặt biến môi trường API_BASE")
    with ApiClient() as client:
        yield client


def account(role):
    """Đọc tài khoản test từ biến môi trường, không viết mật khẩu vào file test."""
    email, password = os.environ.get(f"{role}_EMAIL"), os.environ.get(f"{role}_PASSWORD")
    if not email or not password:
        pytest.exit(f"Chưa đặt biến môi trường {role}_EMAIL / {role}_PASSWORD")
    return {"email": email, "password": password}


def bearer(api, role):
    r = api.post("/auth/login", json=account(role))
    assert r.status_code == 200, f"Không đăng nhập được {role}: HTTP {r.status_code}"
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="session")
def staff_headers(api):
    return bearer(api, "STAFF")


@pytest.fixture(scope="session")
def sv1_headers(api):
    return bearer(api, "SV1")


@pytest.fixture(scope="session")
def sv2_headers(api):
    return bearer(api, "SV2")


_names = itertools.count(1)


def dish_payload(**changes):
    """Body hợp lệ cho POST /dishes; mỗi lần gọi một tên mới (Món QA 001, 002, ...) để không trùng tên."""
    return {"name": f"Món QA {next(_names):03d}", "category": "SNACK", "price": 20000, "stock": 10, **changes}


@pytest.fixture
def create_dish(api, staff_headers):
    """Factory: tạo món qua API (mặc định token STAFF), ghi lại id, sau test xóa hết kể cả khi test FAIL."""
    created = []

    def _create(headers=None, body=None, **changes):
        r = api.post("/dishes", json=dish_payload(**changes) if body is None else body,
                     headers=staff_headers if headers is None else headers)
        if r.status_code == 201:                 # kể cả khi API cho tạo nhầm (lỗi phân quyền) vẫn phải dọn
            created.append(r.json()["id"])
        return r

    yield _create
    for dish_id in created:
        api.delete(f"/dishes/{dish_id}", headers=staff_headers)


@pytest.fixture
def new_dish(create_dish):
    """Một món mới do test tự tạo: giá 20.000, tồn kho 10 (không đụng dữ liệu gốc)."""
    r = create_dish(price=20000, stock=10)
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
def order(api, staff_headers, new_dish):
    """Factory order(headers, items=None): đặt món (mặc định 1 suất new_dish).

    Sau test STAFF hủy các đơn còn PENDING để trả lại kho. Fixture này phụ thuộc new_dish nên
    pytest dọn đơn TRƯỚC rồi mới xóa món (món nằm trong đơn PENDING thì không xóa được).
    """
    created = []

    def _order(headers, items=None, body=None):
        if body is None:
            body = {"items": [{"dish_id": new_dish["id"], "quantity": 1}] if items is None else items}
        r = api.post("/orders", json=body, headers=headers)
        if r.status_code == 201:
            created.append(r.json()["id"])
        return r

    yield _order
    for order_id in created:
        api.post(f"/orders/{order_id}/cancel", headers=staff_headers)   # đơn đã hủy / đang làm: 409, bỏ qua


@pytest.fixture
def relogin(api):
    """Ghi nhận tài khoản vừa bị nhập sai mật khẩu; sau test đăng nhập đúng một lần để reset bộ đếm khóa."""
    roles = []
    yield roles.append
    for role in roles:
        api.post("/auth/login", json=account(role))
