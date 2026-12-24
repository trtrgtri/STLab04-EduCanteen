import uuid

import pytest
from jsonschema import validate

from conftest import account, dish_payload
from schemas import DISH, ERROR, LOGIN


def dish_total(api):
    return api.get("/dishes", params={"limit": 20}).json()["total"]


def write_dish(api, create_dish, method, dish, headers):
    if method == "POST":
        return create_dish(headers=headers)
    if method == "PATCH":
        return api.patch(f"/dishes/{dish['id']}", json={"price": dish["price"] + 1000}, headers=headers)
    return api.delete(f"/dishes/{dish['id']}", headers=headers)


def assert_data_unchanged(api, total_before, dish):
    assert dish_total(api) == total_before
    r = api.get(f"/dishes/{dish['id']}")
    assert (r.status_code, r.json()) == (200, dish)


class TestReq04Login:
    @pytest.mark.parametrize("role, expected_role", [("STAFF", "STAFF"), ("SV1", "STUDENT"), ("SV2", "STUDENT")])
    def test_positive_login_returns_token_and_role(self, api, role, expected_role):
        r = api.post("/auth/login", json=account(role))

        assert r.status_code == 200
        assert r.headers["Content-Type"].startswith("application/json")
        validate(r.json(), LOGIN)
        assert r.json()["role"] == expected_role
        assert r.elapsed.total_seconds() < 0.5

    @pytest.mark.parametrize("case", ["wrong_password", "unknown_email"])
    def test_negative_wrong_credentials_returns_401(self, api, relogin, case):
        sv2 = account("SV2")
        body = {**sv2, "password": "sai-mat-khau"} if case == "wrong_password" else {
            "email": f"khong-ton-tai-{uuid.uuid4().hex}@edu.vn", "password": "bat-ky"}
        relogin("SV2")

        r = api.post("/auth/login", json=body)

        assert r.status_code == 401
        validate(r.json(), ERROR)
        assert r.json()["error"]["code"] == "INVALID_CREDENTIALS"
        assert "access_token" not in r.json()

    @pytest.mark.parametrize("field, value", [
        ("email", "<missing>"), ("password", "<missing>"),
        ("email", 12345), ("password", 12345), ("email", None),
    ], ids=["no_email", "no_password", "email_int", "password_int", "email_null"])
    def test_negative_missing_or_wrong_type_returns_422(self, api, field, value):
        body = account("SV1")
        if value == "<missing>":
            del body[field]
        else:
            body[field] = value

        r = api.post("/auth/login", json=body)

        assert r.status_code == 422
        validate(r.json(), ERROR)
        assert (r.json()["error"]["code"], r.json()["error"]["field"]) == ("VALIDATION_ERROR", field)

    def test_edge_two_wrong_then_correct_still_logs_in(self, api):
        sv2 = account("SV2")
        codes = [api.post("/auth/login", json={**sv2, "password": "sai"}).status_code for _ in range(2)]

        r = api.post("/auth/login", json=sv2)

        assert codes == [401, 401]
        assert r.status_code == 200
        validate(r.json(), LOGIN)

    def test_edge_fourth_attempt_after_three_wrong_is_blocked(self, api):
        sv3 = account("SV3")
        before = api.post("/auth/login", json=sv3)
        codes = [api.post("/auth/login", json={**sv3, "password": "sai"}).status_code for _ in range(3)]

        r = api.post("/auth/login", json=sv3)

        assert (before.status_code, codes) == (200, [401, 401, 401])
        assert r.status_code == 429
        validate(r.json(), ERROR)
        assert r.json()["error"]["code"] == "TOO_MANY_ATTEMPTS"
        assert "access_token" not in r.json()


class TestReq05StaffOnly:
    @pytest.mark.parametrize("method", ["POST", "PATCH", "DELETE"])
    def test_negative_auth_no_token_returns_401(self, api, create_dish, new_dish, method):
        before = dish_total(api)

        r = write_dish(api, create_dish, method, new_dish, headers={})

        assert r.status_code == 401
        validate(r.json(), ERROR)
        assert r.json()["error"]["code"] == "UNAUTHORIZED"
        assert_data_unchanged(api, before, new_dish)

    @pytest.mark.parametrize("method, value", [
        ("POST", "Bearer abc123"), ("PATCH", "Bearer abc123"), ("DELETE", "Bearer abc123"),
        ("POST", "abc123"), ("POST", "Bearer "),
    ], ids=["POST_unknown_token", "PATCH_unknown_token", "DELETE_unknown_token", "no_bearer_prefix", "empty_token"])
    def test_negative_auth_bad_token_returns_401(self, api, create_dish, new_dish, method, value):
        before = dish_total(api)

        r = write_dish(api, create_dish, method, new_dish, {"Authorization": value})

        assert r.status_code == 401
        assert r.json()["error"]["code"] == "UNAUTHORIZED"
        assert_data_unchanged(api, before, new_dish)

    @pytest.mark.parametrize("method", ["POST", "PATCH", "DELETE"])
    def test_negative_auth_student_returns_403_and_data_unchanged(self, api, create_dish, new_dish,
                                                                  sv1_headers, method):
        before = dish_total(api)

        r = write_dish(api, create_dish, method, new_dish, sv1_headers)

        assert r.status_code == 403
        validate(r.json(), ERROR)
        assert r.json()["error"]["code"] == "FORBIDDEN"
        assert_data_unchanged(api, before, new_dish)

    @pytest.mark.parametrize("method, expected", [("POST", 201), ("PATCH", 200), ("DELETE", 204)])
    def test_positive_staff_token_is_accepted(self, api, create_dish, new_dish, staff_headers, method,
                                              expected):
        r = write_dish(api, create_dish, method, new_dish, staff_headers)

        assert r.status_code == expected
        if method == "POST":
            assert api.get(r.headers["Location"]).json() == r.json()
        elif method == "PATCH":
            assert api.get(f"/dishes/{new_dish['id']}").json()["price"] == new_dish["price"] + 1000
        else:
            assert api.get(f"/dishes/{new_dish['id']}").status_code == 404


class TestReq06CreateDish:
    def test_positive_create_returns_201_location_and_is_saved(self, api, create_dish):
        r = create_dish(name="Hủ tiếu Nam Vang", category="NOODLE", price=25000, stock=12)

        assert r.status_code == 201
        body = r.json()
        assert r.headers["Location"] == f"/dishes/{body['id']}"
        assert r.headers["Content-Type"].startswith("application/json")
        validate(body, DISH)
        assert {k: body[k] for k in ("name", "category", "price", "stock", "available")} == {
            "name": "Hủ tiếu Nam Vang", "category": "NOODLE", "price": 25000, "stock": 12,
            "available": True}
        assert r.elapsed.total_seconds() < 0.5
        assert api.get(r.headers["Location"]).json() == body

    @pytest.mark.parametrize("changes", [
        {"price": 1000}, {"price": 200000}, {"stock": 0}, {"stock": 500}, {"name": "Xô"}, {"name": "M" * 60},
    ], ids=["price_1000", "price_200000", "stock_0", "stock_500", "name_2_chars", "name_60_chars"])
    def test_edge_boundary_values_are_accepted(self, create_dish, changes):
        r = create_dish(**changes)

        assert r.status_code == 201
        assert all(r.json()[k] == v for k, v in changes.items())

    @pytest.mark.parametrize("changes, field", [
        ({"price": 999}, "price"), ({"price": 201000}, "price"), ({"price": 1500}, "price"),
        ({"price": "25000"}, "price"), ({"price": 25000.0}, "price"),
        ({"stock": -1}, "stock"), ({"stock": 501}, "stock"),
        ({"name": "A"}, "name"), ({"name": "M" * 61}, "name"), ({"name": "   "}, "name"), ({"name": 12345}, "name"),
        ({"category": "PIZZA"}, "category"),
    ], ids=["price_999", "price_201000", "price_1500", "price_string", "price_float",
            "stock_-1", "stock_501", "name_1_char", "name_61_chars", "name_spaces", "name_int", "category_unknown"])
    def test_negative_invalid_field_returns_422(self, api, create_dish, changes, field):
        before = dish_total(api)

        r = create_dish(**changes)

        assert r.status_code == 422
        validate(r.json(), ERROR)
        assert (r.json()["error"]["code"], r.json()["error"]["field"]) == ("VALIDATION_ERROR", field)
        assert dish_total(api) == before

    @pytest.mark.parametrize("field", ["name", "category", "price", "stock"])
    def test_negative_missing_field_returns_422(self, create_dish, field):
        body = dish_payload()
        del body[field]

        r = create_dish(body=body)

        assert (r.status_code, r.json()["error"]["field"]) == (422, field)

    @pytest.mark.parametrize("name", ["cơm gà xối mỡ", "  PHỞ BÒ  "], ids=["lowercase", "uppercase_spaces"])
    def test_negative_duplicate_name_ignores_case_returns_409(self, create_dish, name):
        r = create_dish(name=name)

        assert r.status_code == 409
        validate(r.json(), ERROR)
        assert (r.json()["error"]["code"], r.json()["error"]["field"]) == ("DUPLICATE_NAME", "name")

    @pytest.mark.parametrize("raw", [
        '{"name": "Chè đậu", ',
        '{"name": "Chè đậu", "category": "SNACK", "price": NaN, "stock": 5}',
    ], ids=["cut_off", "nan_value"])
    def test_negative_broken_json_returns_400(self, api, staff_headers, raw):
        r = api.post("/dishes", data=raw, headers={**staff_headers, "Content-Type": "application/json"})

        assert r.status_code == 400
        validate(r.json(), ERROR)
        assert r.json()["error"]["code"] == "INVALID_JSON"

    def test_negative_not_json_returns_415(self, api, staff_headers):
        r = api.post("/dishes", data="name=Che", headers={**staff_headers, "Content-Type": "text/plain"})

        assert (r.status_code, r.json()["error"]["code"]) == (415, "UNSUPPORTED_MEDIA_TYPE")


class TestReq07UpdateDeleteDish:
    def test_positive_patch_changes_only_given_field(self, api, staff_headers, new_dish):
        r = api.patch(f"/dishes/{new_dish['id']}", json={"price": 25000}, headers=staff_headers)

        assert r.status_code == 200
        validate(r.json(), DISH)
        expected = {**new_dish, "price": 25000}
        assert r.json() == expected
        assert r.elapsed.total_seconds() < 0.5
        assert api.get(f"/dishes/{new_dish['id']}").json() == expected

    @pytest.mark.parametrize("changes", [
        {"name": "Món đổi tên QA"}, {"category": "DRINK"}, {"stock": 3}, {"name": "Món đổi QA", "stock": 7},
    ], ids=["name", "category", "stock", "name_and_stock"])
    def test_positive_patch_partial_fields(self, api, staff_headers, new_dish, changes):
        r = api.patch(f"/dishes/{new_dish['id']}", json=changes, headers=staff_headers)

        assert r.status_code == 200
        assert api.get(f"/dishes/{new_dish['id']}").json() == {**new_dish, **changes}

    def test_negative_patch_invalid_value_returns_422_and_keeps_data(self, api, staff_headers, new_dish):
        r = api.patch(f"/dishes/{new_dish['id']}", json={"price": 999}, headers=staff_headers)

        assert r.status_code == 422
        validate(r.json(), ERROR)
        assert (r.json()["error"]["code"], r.json()["error"]["field"]) == ("VALIDATION_ERROR", "price")
        assert api.get(f"/dishes/{new_dish['id']}").json() == new_dish

    @pytest.mark.parametrize("name", ["  Bún riêu QA  ", f"  {'M' * 60}  "], ids=["short_name", "name_60_chars"])
    def test_edge_patch_trims_name_like_post(self, api, staff_headers, new_dish, name):
        r = api.patch(f"/dishes/{new_dish['id']}", json={"name": name}, headers=staff_headers)

        assert r.status_code == 200
        saved = api.get(f"/dishes/{new_dish['id']}").json()
        validate(saved, DISH)
        assert saved == {**new_dish, "name": name.strip()}

    def test_negative_patch_unknown_dish_returns_404(self, api, staff_headers):
        r = api.patch("/dishes/99999", json={"price": 20000}, headers=staff_headers)

        assert (r.status_code, r.json()["error"]["code"]) == (404, "DISH_NOT_FOUND")

    def test_positive_delete_returns_204_then_get_404(self, api, staff_headers, new_dish):
        r = api.delete(f"/dishes/{new_dish['id']}", headers=staff_headers)

        assert r.status_code == 204
        assert r.content == b""
        assert r.elapsed.total_seconds() < 0.5
        after = api.get(f"/dishes/{new_dish['id']}")
        assert (after.status_code, after.json()["error"]["code"]) == (404, "DISH_NOT_FOUND")

    def test_negative_delete_unknown_dish_returns_404(self, api, staff_headers):
        r = api.delete("/dishes/99999", headers=staff_headers)

        assert (r.status_code, r.json()["error"]["code"]) == (404, "DISH_NOT_FOUND")

    def test_negative_delete_dish_in_pending_order_returns_409(self, api, staff_headers, new_dish, order,
                                                               sv1_headers):
        created = order(sv1_headers)

        r = api.delete(f"/dishes/{new_dish['id']}", headers=staff_headers)

        assert (created.status_code, r.status_code) == (201, 409)
        validate(r.json(), ERROR)
        assert r.json()["error"]["code"] == "DISH_IN_USE"
        assert api.get(f"/dishes/{new_dish['id']}").status_code == 200

    def test_edge_delete_dish_outside_pending_order_is_allowed(self, api, create_dish, staff_headers, order,
                                                               sv1_headers):
        other = create_dish().json()
        created = order(sv1_headers)

        r = api.delete(f"/dishes/{other['id']}", headers=staff_headers)

        assert (created.status_code, r.status_code) == (201, 204)
        assert api.get(f"/dishes/{other['id']}").status_code == 404

    def test_edge_delete_allowed_after_order_cancelled(self, api, staff_headers, new_dish, order, sv1_headers):
        created = order(sv1_headers).json()
        cancelled = api.post(f"/orders/{created['id']}/cancel", headers=sv1_headers)

        r = api.delete(f"/dishes/{new_dish['id']}", headers=staff_headers)

        assert (cancelled.status_code, r.status_code) == (200, 204)
        after = api.get(f"/dishes/{new_dish['id']}")
        assert (after.status_code, after.json()["error"]["code"]) == (404, "DISH_NOT_FOUND")
