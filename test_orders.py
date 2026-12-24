import pytest
from jsonschema import validate

from schemas import DISH, DISH_PAGE, ERROR, ORDER


def stock(api, dish_id):
    return api.get(f"/dishes/{dish_id}").json()["stock"]


def line(dish, quantity):
    return {"dish_id": dish["id"], "quantity": quantity}


class TestReq08CreateOrder:
    def test_positive_order_returns_201_pending_with_totals(self, create_dish, order, sv1_headers):
        a = create_dish(price=25000, stock=10).json()
        b = create_dish(price=12000, stock=10).json()

        r = order(sv1_headers, [line(a, 2), line(b, 1)])

        assert r.status_code == 201
        body = r.json()
        assert r.headers["Location"] == f"/orders/{body['id']}"
        assert r.headers["Content-Type"].startswith("application/json")
        validate(body, ORDER)
        assert (body["status"], body["student_id"]) == ("PENDING", 1)
        assert [(x["dish_id"], x["quantity"], x["unit_price"], x["line_total"]) for x in body["items"]] == [
            (a["id"], 2, 25000, 50000), (b["id"], 1, 12000, 12000)]
        assert body["total"] == 62000
        assert r.elapsed.total_seconds() < 0.5

    def test_positive_total_uses_seed_prices(self, order, sv1_headers):
        r = order(sv1_headers, [{"dish_id": 1, "quantity": 2}, {"dish_id": 6, "quantity": 1}])

        assert r.status_code == 201
        assert [x["unit_price"] for x in r.json()["items"]] == [35000, 15000]
        assert r.json()["total"] == 85000

    def test_positive_two_orders_are_saved_separately(self, api, new_dish, order, sv1_headers):
        first, second = order(sv1_headers, [line(new_dish, 1)]), order(sv1_headers, [line(new_dish, 2)])

        assert (first.status_code, second.status_code) == (201, 201)
        assert first.json()["id"] != second.json()["id"]
        for r in (first, second):
            assert api.get(r.headers["Location"], headers=sv1_headers).json() == r.json()

    @pytest.mark.parametrize("quantity", [1, 10], ids=["quantity_1", "quantity_10"])
    def test_edge_quantity_bounds_are_accepted(self, order, new_dish, sv1_headers, quantity):
        r = order(sv1_headers, [line(new_dish, quantity)])

        assert r.status_code == 201
        assert (r.json()["items"][0]["line_total"], r.json()["total"]) == (quantity * 20000, quantity * 20000)

    def test_edge_five_lines_is_accepted(self, create_dish, order, sv1_headers):
        dishes = [create_dish(price=1000 * (i + 1), stock=5).json() for i in range(5)]

        r = order(sv1_headers, [line(d, 1) for d in dishes])

        assert r.status_code == 201
        assert len(r.json()["items"]) == 5
        assert r.json()["total"] == 1000 + 2000 + 3000 + 4000 + 5000

    @pytest.mark.parametrize("items", [
        [],
        [{"dish_id": i, "quantity": 1} for i in range(1, 7)],
        [{"dish_id": 1, "quantity": 0}],
        [{"dish_id": 1, "quantity": 11}],
        [{"dish_id": 1, "quantity": "2"}],
        [{"dish_id": 1, "quantity": 1.5}],
        [{"dish_id": 1, "quantity": True}],
        [{"dish_id": "1", "quantity": 1}],
        [{"dish_id": 0, "quantity": 1}],
        [{"dish_id": 1, "quantity": 1}, {"dish_id": 1, "quantity": 2}],
        ["1x2"],
        "1x2",
    ], ids=["0_lines", "6_lines", "quantity_0", "quantity_11", "quantity_string", "quantity_float", "quantity_true",
            "dish_id_string", "dish_id_0", "duplicate_dish", "line_not_object", "items_not_list"])
    def test_negative_invalid_items_returns_422(self, order, sv1_headers, items):
        r = order(sv1_headers, items)

        assert r.status_code == 422
        validate(r.json(), ERROR)
        assert (r.json()["error"]["code"], r.json()["error"]["field"]) == ("VALIDATION_ERROR", "items")

    def test_negative_missing_items_returns_422(self, order, sv1_headers):
        r = order(sv1_headers, body={"dishes": [1]})

        assert (r.status_code, r.json()["error"]["field"]) == (422, "items")

    @pytest.mark.parametrize("who, expected, code", [
        ("no_token", 401, "UNAUTHORIZED"), ("bad_token", 401, "UNAUTHORIZED"), ("staff", 403, "FORBIDDEN"),
    ])
    def test_negative_auth_only_student_can_order(self, api, order, new_dish, staff_headers, who, expected, code):
        headers = {"no_token": {}, "bad_token": {"Authorization": "Bearer khong-hop-le"}, "staff": staff_headers}[who]

        r = order(headers)

        assert (r.status_code, r.json()["error"]["code"]) == (expected, code)
        assert stock(api, new_dish["id"]) == 10

    @pytest.mark.parametrize("content_type, data, expected, code", [
        ("text/plain", '{"items": [{"dish_id": 1, "quantity": 1}]}', 415, "UNSUPPORTED_MEDIA_TYPE"),
        ("application/json", '{"items": [', 400, "INVALID_JSON"),
        ("application/json", '[{"dish_id": 1, "quantity": 1}]', 400, "INVALID_JSON"),
        ("application/json", '{"items": [{"dish_id": 99999, "quantity": 0}]}', 422, "VALIDATION_ERROR"),
        ("application/json", '{"items": [{"dish_id": 99999, "quantity": 1}]}', 404, "DISH_NOT_FOUND"),
    ], ids=["415_not_json", "400_broken_json", "400_not_object", "422_before_404", "404_unknown_dish"])
    def test_negative_body_checked_in_documented_order(self, api, sv1_headers, content_type, data, expected, code):
        r = api.post("/orders", data=data, headers={**sv1_headers, "Content-Type": content_type})

        assert (r.status_code, r.json()["error"]["code"]) == (expected, code)


class TestReq09Stock:
    def test_positive_order_deducts_exact_quantity(self, api, new_dish, order, sv1_headers):
        r = order(sv1_headers, [line(new_dish, 3)])

        assert r.status_code == 201
        assert stock(api, new_dish["id"]) == 7

    def test_positive_multi_line_order_deducts_each_dish(self, api, create_dish, order, sv1_headers):
        a, b = create_dish(stock=10).json(), create_dish(stock=6).json()

        r = order(sv1_headers, [line(a, 2), line(b, 5)])

        assert r.status_code == 201
        assert (stock(api, a["id"]), stock(api, b["id"])) == (8, 1)

    def test_edge_order_all_remaining_stock(self, api, create_dish, order, sv1_headers):
        dish = create_dish(stock=4).json()

        r = order(sv1_headers, [line(dish, 4)])

        assert r.status_code == 201
        assert stock(api, dish["id"]) == 0

    def test_negative_quantity_over_stock_returns_409_and_keeps_stock(self, api, create_dish, order, sv1_headers):
        dish = create_dish(stock=2).json()

        r = order(sv1_headers, [line(dish, 3)])

        assert r.status_code == 409
        validate(r.json(), ERROR)
        assert (r.json()["error"]["code"], r.json()["error"]["dish_id"]) == ("OUT_OF_STOCK", dish["id"])
        assert stock(api, dish["id"]) == 2

    def test_negative_one_line_out_of_stock_keeps_stock_of_all_dishes(self, api, create_dish, order, sv1_headers):
        a, b = create_dish(stock=5).json(), create_dish(stock=1).json()

        r = order(sv1_headers, [line(a, 2), line(b, 3)])

        assert r.status_code == 409
        assert (r.json()["error"]["code"], r.json()["error"]["dish_id"]) == ("OUT_OF_STOCK", b["id"])
        assert (stock(api, a["id"]), stock(api, b["id"])) == (5, 1)

    def test_negative_unknown_dish_in_order_keeps_stock(self, api, new_dish, order, sv1_headers):
        r = order(sv1_headers, [line(new_dish, 2), {"dish_id": 99999, "quantity": 1}])

        assert (r.status_code, r.json()["error"]["dish_id"]) == (404, 99999)
        assert stock(api, new_dish["id"]) == 10

    def test_edge_seed_dish_with_zero_stock_returns_409(self, api, order, sv1_headers):
        r = order(sv1_headers, [{"dish_id": 8, "quantity": 1}])

        assert (r.status_code, r.json()["error"]["code"], r.json()["error"]["dish_id"]) == (409, "OUT_OF_STOCK", 8)
        assert stock(api, 8) == 0


class TestReq10OrderOwnership:
    def test_positive_owner_can_view_order(self, api, order, sv1_headers):
        created = order(sv1_headers).json()

        r = api.get(f"/orders/{created['id']}", headers=sv1_headers)

        assert r.status_code == 200
        validate(r.json(), ORDER)
        assert r.json() == created
        assert r.elapsed.total_seconds() < 0.5

    def test_positive_staff_can_view_any_order(self, api, order, sv1_headers, staff_headers):
        created = order(sv1_headers).json()

        r = api.get(f"/orders/{created['id']}", headers=staff_headers)

        assert (r.status_code, r.json()["id"], r.json()["student_id"]) == (200, created["id"], 1)

    def test_negative_auth_other_student_gets_403(self, api, order, sv1_headers, sv2_headers):
        created = order(sv1_headers).json()

        r = api.get(f"/orders/{created['id']}", headers=sv2_headers)

        assert r.status_code == 403
        validate(r.json(), ERROR)
        assert r.json()["error"]["code"] == "FORBIDDEN"
        assert "items" not in r.json() and "total" not in r.json()

    @pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer khong-hop-le"}], ids=["no_token", "bad_token"])
    def test_negative_auth_without_valid_token_returns_401(self, api, order, sv1_headers, headers):
        created = order(sv1_headers).json()

        r = api.get(f"/orders/{created['id']}", headers=headers)

        assert (r.status_code, r.json()["error"]["code"]) == (401, "UNAUTHORIZED")

    def test_negative_unknown_order_returns_404(self, api, sv1_headers):
        r = api.get("/orders/99999", headers=sv1_headers)

        assert (r.status_code, r.json()["error"]["code"]) == (404, "ORDER_NOT_FOUND")


class TestReq11Cancel:
    def test_positive_owner_cancel_returns_stock(self, api, new_dish, order, sv1_headers):
        created = order(sv1_headers, [line(new_dish, 3)]).json()
        before = stock(api, new_dish["id"])

        r = api.post(f"/orders/{created['id']}/cancel", headers=sv1_headers)

        assert r.status_code == 200
        validate(r.json(), ORDER)
        assert r.json()["status"] == "CANCELLED"
        assert r.elapsed.total_seconds() < 0.5
        assert api.get(f"/orders/{created['id']}", headers=sv1_headers).json()["status"] == "CANCELLED"
        assert (before, stock(api, new_dish["id"])) == (7, 10)

    def test_positive_staff_can_cancel_pending_order(self, api, new_dish, order, sv1_headers, staff_headers):
        created = order(sv1_headers, [line(new_dish, 2)]).json()

        r = api.post(f"/orders/{created['id']}/cancel", headers=staff_headers)

        assert (r.status_code, r.json()["status"]) == (200, "CANCELLED")
        assert stock(api, new_dish["id"]) == 10

    def test_negative_cancel_twice_returns_409_and_stock_not_doubled(self, api, new_dish, order, sv1_headers):
        created = order(sv1_headers, [line(new_dish, 2)]).json()
        api.post(f"/orders/{created['id']}/cancel", headers=sv1_headers)

        r = api.post(f"/orders/{created['id']}/cancel", headers=sv1_headers)

        assert (r.status_code, r.json()["error"]["code"]) == (409, "INVALID_STATUS")
        assert stock(api, new_dish["id"]) == 10

    @pytest.mark.parametrize("steps", [["PREPARING"], ["PREPARING", "DONE"]], ids=["preparing", "done"])
    def test_negative_cancel_processed_order_returns_409(self, api, new_dish, order, sv1_headers, staff_headers, steps):
        created = order(sv1_headers, [line(new_dish, 2)]).json()
        for step in steps:
            api.patch(f"/orders/{created['id']}/status", json={"status": step}, headers=staff_headers)

        r = api.post(f"/orders/{created['id']}/cancel", headers=sv1_headers)

        assert (r.status_code, r.json()["error"]["code"]) == (409, "INVALID_STATUS")
        assert api.get(f"/orders/{created['id']}", headers=sv1_headers).json()["status"] == steps[-1]
        assert stock(api, new_dish["id"]) == 8

    def test_negative_auth_other_student_cannot_cancel(self, api, new_dish, order, sv1_headers, sv2_headers):
        created = order(sv1_headers, [line(new_dish, 2)]).json()

        r = api.post(f"/orders/{created['id']}/cancel", headers=sv2_headers)

        assert r.status_code == 403
        validate(r.json(), ERROR)
        assert r.json()["error"]["code"] == "FORBIDDEN"
        assert api.get(f"/orders/{created['id']}", headers=sv1_headers).json()["status"] == "PENDING"
        assert stock(api, new_dish["id"]) == 8

    def test_negative_auth_cancel_without_token_returns_401(self, api, order, sv1_headers):
        created = order(sv1_headers).json()

        r = api.post(f"/orders/{created['id']}/cancel")

        assert (r.status_code, r.json()["error"]["code"]) == (401, "UNAUTHORIZED")
        assert api.get(f"/orders/{created['id']}", headers=sv1_headers).json()["status"] == "PENDING"

    def test_negative_cancel_unknown_order_returns_404(self, api, sv1_headers):
        r = api.post("/orders/99999/cancel", headers=sv1_headers)

        assert (r.status_code, r.json()["error"]["code"]) == (404, "ORDER_NOT_FOUND")


BAD_REQUESTS = {
    "limit_abc": ("-", "GET", "/dishes?limit=abc", None),
    "limit_empty": ("-", "GET", "/dishes?limit=", None),
    "limit_1.5": ("-", "GET", "/dishes?limit=1.5", None),
    "page_-1_limit_x": ("-", "GET", "/dishes?page=-1&limit=x", None),
    "login_list": ("-", "POST", "/auth/login", []),
    "login_null": ("-", "POST", "/auth/login", {"email": None, "password": None}),
    "login_long_email": ("-", "POST", "/auth/login", {"email": "x" * 10_000, "password": "x"}),
    "order_items_text": ("SV1", "POST", "/orders", {"items": "abc"}),
    "dish_id_20_digits": ("-", "GET", "/dishes/99999999999999999999", None),
    "dish_id_5000_digits": ("-", "GET", "/dishes/" + "9" * 5000, None),
    "dish_id_superscript_2": ("-", "GET", "/dishes/²", None),
    "patch_dish_superscript_2": ("STAFF", "PATCH", "/dishes/²", {"price": 20000}),
    "delete_dish_superscript_2": ("STAFF", "DELETE", "/dishes/²", None),
    "view_order_superscript_2": ("SV1", "GET", "/orders/²", None),
    "cancel_order_superscript_2": ("SV1", "POST", "/orders/²/cancel", None),
    "order_status_superscript_2": ("STAFF", "PATCH", "/orders/²/status", {"status": "PREPARING"}),
}


class TestReq12StatusAndContract:
    def test_positive_staff_moves_pending_preparing_done(self, api, order, sv1_headers, staff_headers):
        created = order(sv1_headers).json()
        path = f"/orders/{created['id']}/status"

        steps = [api.patch(path, json={"status": s}, headers=staff_headers) for s in ("PREPARING", "DONE")]

        assert [r.status_code for r in steps] == [200, 200]
        assert [r.json()["status"] for r in steps] == ["PREPARING", "DONE"]
        validate(steps[-1].json(), ORDER)
        assert max(r.elapsed.total_seconds() for r in steps) < 0.5
        assert api.get(f"/orders/{created['id']}", headers=staff_headers).json()["status"] == "DONE"

    @pytest.mark.parametrize("history, target", [
        (["PENDING"], "DONE"), (["PENDING"], "PENDING"), (["PREPARING"], "PENDING"),
        (["PREPARING", "DONE"], "PREPARING"), (["CANCELLED"], "PREPARING"),
    ], ids=["skip_to_done", "stay_pending", "back_to_pending", "after_done", "after_cancelled"])
    def test_negative_wrong_step_returns_409(self, api, order, sv1_headers, staff_headers, history, target):
        path = f"/orders/{order(sv1_headers).json()['id']}"
        for step in history:
            if step == "CANCELLED":
                api.post(f"{path}/cancel", headers=sv1_headers)
            elif step != "PENDING":
                api.patch(f"{path}/status", json={"status": step}, headers=staff_headers)

        r = api.patch(f"{path}/status", json={"status": target}, headers=staff_headers)

        assert (r.status_code, r.json()["error"]["code"]) == (409, "INVALID_TRANSITION")
        assert api.get(path, headers=staff_headers).json()["status"] == history[-1]

    @pytest.mark.parametrize("body", [{}, {"status": None}], ids=["missing_status", "null_status"])
    def test_negative_done_order_rejects_empty_status(self, api, order, sv1_headers, staff_headers, body):
        created = order(sv1_headers).json()
        path = f"/orders/{created['id']}/status"
        for step in ("PREPARING", "DONE"):
            api.patch(path, json={"status": step}, headers=staff_headers)

        r = api.patch(path, json=body, headers=staff_headers)

        assert r.status_code == 409, f"DONE + {body} -> {r.status_code}"
        validate(r.json(), ERROR)
        assert api.get(f"/orders/{created['id']}", headers=staff_headers).json()["status"] == "DONE"

    @pytest.mark.parametrize("who, expected", [("no_token", 401), ("student", 403)])
    def test_negative_auth_only_staff_changes_status(self, api, order, sv1_headers, who, expected):
        created = order(sv1_headers).json()
        headers = {} if who == "no_token" else sv1_headers

        r = api.patch(f"/orders/{created['id']}/status", json={"status": "PREPARING"}, headers=headers)

        assert r.status_code == expected
        validate(r.json(), ERROR)
        assert api.get(f"/orders/{created['id']}", headers=sv1_headers).json()["status"] == "PENDING"

    def test_negative_status_of_unknown_order_returns_404(self, api, staff_headers):
        r = api.patch("/orders/99999/status", json={"status": "PREPARING"}, headers=staff_headers)

        assert (r.status_code, r.json()["error"]["code"]) == (404, "ORDER_NOT_FOUND")

    @pytest.mark.parametrize("path, status, schema", [
        ("/dishes", 200, DISH_PAGE), ("/dishes?limit=20", 200, DISH_PAGE),
        ("/dishes?category=drink&available=true", 200, DISH_PAGE), ("/dishes/1", 200, DISH),
        ("/dishes/999", 404, ERROR), ("/dishes?page=0", 422, ERROR), ("/orders/1", 401, ERROR),
    ], ids=["menu", "menu_20_items", "menu_filtered", "dish", "error_404", "error_422", "error_401"])
    def test_edge_response_is_json_under_500ms(self, api, path, status, schema):
        r = api.get(path)

        assert r.status_code == status
        assert r.headers["Content-Type"].startswith("application/json")
        validate(r.json(), schema)
        assert r.elapsed.total_seconds() < 0.5

    @pytest.mark.parametrize("method, path", [
        ("GET", "/dishes/999"), ("GET", "/dishes/abc"), ("GET", "/dishes?page=0"), ("GET", "/dishes?limit=abc"),
        ("POST", "/auth/login"),
    ], ids=["dish_999", "dish_abc", "page_0", "limit_abc", "login_empty_body"])
    def test_negative_error_does_not_leak_traceback(self, api, method, path):
        r = api.request(method, path, json={})

        assert r.headers["Content-Type"].startswith("application/json")
        validate(r.json(), ERROR)
        assert "Traceback" not in r.text and 'File "' not in r.text and ".py" not in r.text

    @pytest.mark.parametrize("role, method, path, body", BAD_REQUESTS.values(), ids=list(BAD_REQUESTS))
    def test_negative_bad_request_never_returns_5xx(self, api, sv1_headers, staff_headers, role, method, path, body):
        headers = {"-": {}, "SV1": sv1_headers, "STAFF": staff_headers}[role]

        r = api.request(method, path, json=body, headers=headers)

        assert 400 <= r.status_code < 500, f"{method} {path} -> {r.status_code}"
        validate(r.json(), ERROR)

    @pytest.mark.parametrize("target", ["dish", "order_status"])
    def test_negative_patch_with_list_body_never_returns_5xx(self, api, new_dish, order, sv1_headers, staff_headers,
                                                             target):
        order_id = order(sv1_headers).json()["id"]
        path = f"/dishes/{new_dish['id']}" if target == "dish" else f"/orders/{order_id}/status"

        r = api.patch(path, json=[], headers=staff_headers)

        assert 400 <= r.status_code < 500, f"PATCH {path} -> {r.status_code}"
        validate(r.json(), ERROR)

    @pytest.mark.parametrize("raw", [
        '{"name": "Mon \\ud800", "category": "SNACK", "price": 20000, "stock": 5}',
        "[" * 100_000,
    ], ids=["lone_surrogate", "deep_nesting"])
    def test_negative_strange_body_never_returns_5xx_and_menu_still_works(self, api, staff_headers, new_dish, raw):
        r = api.post("/dishes", data=raw, headers={**staff_headers, "Content-Type": "application/json"})
        menu = api.get("/dishes", params={"limit": 20})
        if r.status_code >= 500:
            api.delete(f"/dishes/{new_dish['id'] + 1}", headers=staff_headers)

        assert 400 <= r.status_code < 500, f"POST /dishes -> {r.status_code}"
        validate(r.json(), ERROR)
        assert menu.status_code == 200
