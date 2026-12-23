"""Bộ test 'chỉ kiểm tra mã trạng thái': chạy nhanh, nhìn xanh, nhưng bỏ sót lỗi (dùng cho bảng mutant, bài 3.5)."""


class TestStatusOnly:
    def test_list(self, api):
        assert api.get("/dishes").status_code == 200

    def test_detail(self, api):
        assert api.get("/dishes/1").status_code == 200

    def test_create(self, create_dish):
        assert create_dish().status_code == 201

    def test_order(self, order, sv1_headers):
        assert order(sv1_headers, [{"dish_id": 1, "quantity": 2}, {"dish_id": 6, "quantity": 1}]).status_code == 201

    def test_cancel(self, api, order, sv1_headers):
        created = order(sv1_headers).json()
        assert api.post(f"/orders/{created['id']}/cancel", headers=sv1_headers).status_code == 200

    def test_delete(self, api, staff_headers, new_dish):
        assert api.delete(f"/dishes/{new_dish['id']}", headers=staff_headers).status_code == 204
