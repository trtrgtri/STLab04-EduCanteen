"""API test REQ-01 đến REQ-03. Quy ước: lớp TestReqNN..., hàm test_positive_/negative_/edge_..."""
import pytest
from jsonschema import validate

from schemas import DISH, DISH_PAGE, ERROR

# Dữ liệu gốc theo mã nguồn API: 10 món, Nước cam (id 8) hết hàng
SEED_TOTAL = 10
SEED_BY_CATEGORY = {"RICE": [1, 2], "NOODLE": [3, 4, 5], "DRINK": [6, 7, 8], "SNACK": [9, 10]}


def ids(response):
    return [d["id"] for d in response.json()["items"]]


class TestReq01Pagination:
    def test_positive_default_page_has_5_items(self, api):
        r = api.get("/dishes")                                                   # Act
        assert r.status_code == 200                                              # 1. status
        assert r.headers["Content-Type"].startswith("application/json")         # 2. header
        body = r.json()
        validate(body, DISH_PAGE)                                                # 4. schema
        assert ids(r) == [1, 2, 3, 4, 5]                                         # 3. giá trị
        assert (body["page"], body["limit"], body["total"], body["total_pages"]) == (1, 5, SEED_TOTAL, 2)
        assert r.elapsed.total_seconds() < 0.5                                   # 5. thời gian

    def test_positive_second_page_continues_first(self, api):
        first = api.get("/dishes", params={"page": 1, "limit": 5})
        second = api.get("/dishes", params={"page": 2, "limit": 5})
        assert ids(first) == [1, 2, 3, 4, 5]
        assert ids(second) == [6, 7, 8, 9, 10]                                   # nối tiếp, không trùng

    @pytest.mark.parametrize("page, limit, expected_ids, total_pages", [
        (1, 1, [1], 10),                       # mép dưới của limit
        (1, 20, list(range(1, 11)), 1),        # mép trên của limit
        (4, 3, [10], 4),                       # trang cuối chỉ còn 1 món
        (3, 5, [], 2),                         # trang vượt quá: mảng rỗng, vẫn 200
    ], ids=["limit_1", "limit_20", "last_page", "after_last_page"])
    def test_edge_page_and_limit_bounds(self, api, page, limit, expected_ids, total_pages):
        r = api.get("/dishes", params={"page": page, "limit": limit})
        assert r.status_code == 200
        body = r.json()
        assert ids(r) == expected_ids
        assert (body["page"], body["limit"], body["total"], body["total_pages"]) == (page, limit, SEED_TOTAL,
                                                                                   total_pages)

    @pytest.mark.parametrize("params, field", [
        ({"limit": 0}, "limit"), ({"limit": 21}, "limit"), ({"limit": -1}, "limit"),
        ({"limit": "abc"}, "limit"), ({"limit": ""}, "limit"), ({"limit": "2.5"}, "limit"),
        ({"page": 0}, "page"), ({"page": -1}, "page"), ({"page": "abc"}, "page"), ({"page": "²"}, "page"),
    ], ids=["limit_0", "limit_21", "limit_-1", "limit_abc", "limit_empty", "limit_2.5",
            "page_0", "page_-1", "page_abc", "page_superscript_2"])
    def test_negative_invalid_param_returns_422(self, api, params, field):
        r = api.get("/dishes", params=params)
        assert r.status_code == 422
        validate(r.json(), ERROR)
        assert (r.json()["error"]["code"], r.json()["error"]["field"]) == ("INVALID_PARAM", field)


class TestReq02Filter:
    @pytest.mark.parametrize("category, expected_ids", SEED_BY_CATEGORY.items())
    def test_positive_filter_by_category(self, api, category, expected_ids):
        r = api.get("/dishes", params={"category": category, "limit": 20})
        assert r.status_code == 200
        validate(r.json(), DISH_PAGE)
        assert ids(r) == expected_ids
        assert {d["category"] for d in r.json()["items"]} == {category}
        assert r.json()["total"] == len(expected_ids)

    @pytest.mark.parametrize("raw", ["rice", "Rice", "  rice  "], ids=["lower", "title", "spaces"])
    def test_edge_category_ignores_case_and_spaces(self, api, raw):
        r = api.get("/dishes", params={"category": raw, "limit": 20})
        assert r.status_code == 200
        assert ids(r) == SEED_BY_CATEGORY["RICE"]

    def test_positive_available_true_hides_out_of_stock_dish(self, api):
        r = api.get("/dishes", params={"available": "true", "limit": 20})
        assert r.status_code == 200
        assert 8 not in ids(r)                                                   # Nước cam tồn kho 0
        assert r.json()["total"] == SEED_TOTAL - 1
        assert all(d["stock"] > 0 for d in r.json()["items"])

    def test_edge_category_and_available_combined(self, api):
        r = api.get("/dishes", params={"category": "drink", "available": "TRUE"})
        assert r.status_code == 200
        assert ids(r) == [6, 7]

    @pytest.mark.parametrize("category", ["PIZZA", "RICE1", "đồ uống"], ids=["PIZZA", "RICE1", "do_uong"])
    def test_negative_unknown_category_returns_422(self, api, category):
        r = api.get("/dishes", params={"category": category})
        assert r.status_code == 422
        validate(r.json(), ERROR)
        assert (r.json()["error"]["code"], r.json()["error"]["field"]) == ("INVALID_PARAM", "category")


class TestReq03DishDetail:
    def test_positive_detail_matches_schema_and_seed(self, api):
        r = api.get("/dishes/1")
        assert r.status_code == 200
        assert r.headers["Content-Type"].startswith("application/json")
        validate(r.json(), DISH)
        assert r.json() == {"id": 1, "name": "Cơm gà xối mỡ", "category": "RICE", "price": 35000,
                            "stock": 20, "available": True}
        assert r.elapsed.total_seconds() < 0.5

    @pytest.mark.parametrize("dish_id, expected", [(1, True), (10, True), (8, False)],
                             ids=["stock_20", "stock_2", "stock_0"])
    def test_edge_available_follows_stock(self, api, dish_id, expected):
        body = api.get(f"/dishes/{dish_id}").json()
        assert body["available"] is expected
        assert body["available"] == (body["stock"] > 0)

    def test_edge_new_dish_with_zero_stock_is_unavailable(self, api, create_dish):
        created = create_dish(stock=0).json()
        body = api.get(f"/dishes/{created['id']}").json()
        assert (body["stock"], body["available"]) == (0, False)

    def test_negative_unknown_id_returns_404(self, api):
        r = api.get("/dishes/999")
        assert r.status_code == 404
        validate(r.json(), ERROR)
        assert r.json()["error"]["code"] == "DISH_NOT_FOUND"

    @pytest.mark.parametrize("raw_id", ["abc", "-1", "1.5", "1e3", "²"],
                             ids=["abc", "-1", "1.5", "1e3", "superscript_2"])   # "²".isdigit() là True nhưng int("²") lỗi
    def test_negative_id_not_a_number_returns_422(self, api, raw_id):
        r = api.get(f"/dishes/{raw_id}")
        assert r.status_code == 422
        validate(r.json(), ERROR)
        assert r.json()["error"]["code"] == "INVALID_PARAM"

    def test_edge_id_zero_returns_404(self, api):
        r = api.get("/dishes/0")
        assert (r.status_code, r.json()["error"]["code"]) == (404, "DISH_NOT_FOUND")
