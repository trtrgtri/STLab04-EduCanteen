"""Phần 4 – Code interview: bản lỗi (_bad) và bản sửa (_good) của đoạn A, C, D (B gọi địa chỉ ngoài nên không chạy).

Chạy trên một server riêng (cổng 8300) để rác của bản lỗi không ảnh hưởng bộ test chính.
"""
from jsonschema import validate

from schemas import DISH, ORDER


class TestReviewA:
    def test_A_bad_create_dish(self, api, staff_headers):
        r = api.post("/dishes", json={"name": "Chè đậu", "category": "SNACK", "price": 12000, "stock": 5},
                     headers=staff_headers)
        assert r.ok                                   # True với mọi status < 400; không dọn món đã tạo

    def test_A_good_create_dish(self, api, create_dish):
        r = create_dish(name="Chè đậu xanh QA", category="SNACK", price=12000, stock=5)
        assert r.status_code == 201
        body = r.json()
        validate(body, DISH)
        assert r.headers["Location"] == f"/dishes/{body['id']}"
        assert (body["name"], body["price"], body["stock"], body["available"]) == ("Chè đậu xanh QA", 12000, 5, True)
        assert api.get(r.headers["Location"]).json() == body           # fixture xóa món sau test


class TestReviewB:
    def test_B_good_staff_can_patch(self, api, staff_headers, new_dish):
        r = api.patch(f"/dishes/{new_dish['id']}", json={"stock": 0}, headers=staff_headers)
        assert r.status_code == 200
        assert (r.json()["stock"], r.json()["available"]) == (0, False)
        assert api.get(f"/dishes/{new_dish['id']}").json()["stock"] == 0


order_id = None


class TestReviewCBad:
    def test_C_bad_create_order(self, api, sv1_headers):
        global order_id
        order_id = api.post("/orders", json={"items": [{"dish_id": 1, "quantity": 1}]}, headers=sv1_headers).json()["id"]

    def test_C_bad_cancel_order(self, api, sv1_headers):
        assert api.post(f"/orders/{order_id}/cancel", headers=sv1_headers).status_code == 200


class TestReviewCGood:
    def test_C_good_cancel_order(self, api, new_dish, order, sv1_headers):
        created = order(sv1_headers).json()                            # mỗi test tự tạo đơn của nó
        r = api.post(f"/orders/{created['id']}/cancel", headers=sv1_headers)
        assert (r.status_code, r.json()["status"]) == (200, "CANCELLED")
        assert api.get(f"/dishes/{new_dish['id']}").json()["stock"] == 10


ITEMS = [{"dish_id": 1, "quantity": 2}, {"dish_id": 6, "quantity": 1}]


class TestReviewD:
    def test_D_bad_order_total(self, order, sv1_headers):
        body = order(sv1_headers, ITEMS).json()
        assert body["total"] == sum(line["line_total"] for line in body["items"])   # expected lấy từ response

    def test_D_good_order_total(self, order, sv1_headers):
        r = order(sv1_headers, ITEMS)
        assert r.status_code == 201
        validate(r.json(), ORDER)
        assert [(x["dish_id"], x["unit_price"], x["line_total"]) for x in r.json()["items"]] == [
            (1, 35000, 70000), (6, 15000, 15000)]                          # giá gốc: Cơm gà 35.000, Trà đào 15.000
        assert r.json()["total"] == 85000
