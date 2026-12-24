import itertools
import os

import pytest
import requests

BASE_URL = os.environ.get("API_BASE", "").rstrip("/")
TIMEOUT = float(os.environ.get("API_TIMEOUT") or "5")


class ApiClient(requests.Session):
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
    return {"name": f"Món QA {next(_names):03d}", "category": "SNACK", "price": 20000, "stock": 10, **changes}


@pytest.fixture
def create_dish(api, staff_headers):
    created = []

    def _create(headers=None, body=None, **changes):
        r = api.post("/dishes", json=dish_payload(**changes) if body is None else body,
                     headers=staff_headers if headers is None else headers)
        if r.status_code == 201:
            created.append(r.json()["id"])
        return r

    yield _create
    for dish_id in created:
        api.delete(f"/dishes/{dish_id}", headers=staff_headers)


@pytest.fixture
def new_dish(create_dish):
    r = create_dish(price=20000, stock=10)
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
def order(api, staff_headers, new_dish):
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
        api.post(f"/orders/{order_id}/cancel", headers=staff_headers)


@pytest.fixture
def relogin(api):
    roles = []
    yield roles.append
    for role in roles:
        api.post("/auth/login", json=account(role))
