"""EduCanteen API v3 (đề xuất Phần 3: Idempotency-Key, giảm giá 10%): REST API đặt món căng tin, dữ liệu trong bộ nhớ, dùng cho bài tập STLab04."""
import json
import math
import secrets
from datetime import datetime, timezone

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

app = FastAPI(title="EduCanteen API", version="1.0")

USERS = {  # tài khoản test (mật khẩu chỉ dùng cho môi trường học)
    "staff@edu.vn": {"id": 100, "password": "Staff@123", "role": "STAFF"},
    "sv01@edu.vn": {"id": 1, "password": "Sv01@123", "role": "STUDENT"},
    "sv02@edu.vn": {"id": 2, "password": "Sv02@123", "role": "STUDENT"},
    "sv03@edu.vn": {"id": 3, "password": "Sv03@123", "role": "STUDENT"},
}
CATEGORIES = ("RICE", "NOODLE", "DRINK", "SNACK")
DISHES = {
    1: {"id": 1, "name": "Cơm gà xối mỡ", "category": "RICE", "price": 35_000, "stock": 20},
    2: {"id": 2, "name": "Cơm tấm sườn", "category": "RICE", "price": 30_000, "stock": 15},
    3: {"id": 3, "name": "Phở bò", "category": "NOODLE", "price": 40_000, "stock": 10},
    4: {"id": 4, "name": "Bún chả", "category": "NOODLE", "price": 35_000, "stock": 8},
    5: {"id": 5, "name": "Mì xào hải sản", "category": "NOODLE", "price": 38_000, "stock": 5},
    6: {"id": 6, "name": "Trà đào", "category": "DRINK", "price": 15_000, "stock": 30},
    7: {"id": 7, "name": "Cà phê sữa", "category": "DRINK", "price": 18_000, "stock": 25},
    8: {"id": 8, "name": "Nước cam", "category": "DRINK", "price": 20_000, "stock": 0},
    9: {"id": 9, "name": "Bánh mì thịt", "category": "SNACK", "price": 20_000, "stock": 12},
    10: {"id": 10, "name": "Bánh flan", "category": "SNACK", "price": 10_000, "stock": 2},
}
ORDERS = {}               # id -> đơn hàng
TOKENS = {}               # token -> email
FAILED_LOGINS = {}        # email -> số lần sai liên tiếp
NEXT_ID = {"dish": 11, "order": 1}

MAX_FAILED = 3
NEXT_STATUS = {"PENDING": "PREPARING", "PREPARING": "DONE"}
IDEMPOTENCY = {}           # (student_id, key) -> (order_id, fingerprint của body)
DISCOUNT_FROM = 100_000    # 3.8: giảm 10% cho đơn từ 100.000đ


# ---------- tiện ích dùng chung ----------
def error(status, code, message, field=None, **extra):
    body = {"error": {"code": code, "message": message, **extra}}
    if field:
        body["error"]["field"] = field
    return JSONResponse(body, status_code=status)


def current_user(request):
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        return None
    email = TOKENS.get(auth[7:])
    return {"email": email, **USERS[email]} if email else None


def require(request, role=None):
    """Trả về (user, None) nếu hợp lệ, ngược lại (None, response lỗi 401/403)."""
    user = current_user(request)
    if user is None:
        return None, error(401, "UNAUTHORIZED", "Thiếu hoặc sai token")
    if role and user["role"] != role:
        return None, error(403, "FORBIDDEN", "Không có quyền thực hiện")
    return user, None


async def read_json(request):
    if "application/json" not in request.headers.get("Content-Type", ""):
        return None, error(415, "UNSUPPORTED_MEDIA_TYPE", "Body phải là JSON")
    try:
        body = json.loads(await request.body())
        json.dumps(body, ensure_ascii=False).encode("utf-8")             # DEF-08: chuỗi phải ghi ra UTF-8 được
    except (ValueError, RecursionError):
        return None, error(400, "INVALID_JSON", "JSON sai cú pháp")
    if not isinstance(body, dict):
        return None, error(400, "INVALID_JSON", "Body phải là object")
    return body, None


def is_int(value, low, high):
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


def validate_dish(body, partial=False):
    """Trả về (field, message) của lỗi đầu tiên, hoặc None nếu hợp lệ."""
    rules = {
        "name": (lambda v: isinstance(v, str) and 2 <= len(v.strip()) <= 60, "Tên món dài 2–60 ký tự"),
        "category": (lambda v: v in CATEGORIES, "Loại món là RICE, NOODLE, DRINK hoặc SNACK"),
        "price": (lambda v: is_int(v, 1_000, 200_000) and v % 1_000 == 0, "Giá 1.000–200.000, chia hết cho 1.000"),
        "stock": (lambda v: is_int(v, 0, 500), "Tồn kho là số nguyên 0–500"),
    }
    for field, (ok, message) in rules.items():
        if field not in body:
            if not partial:
                return field, f"Thiếu trường {field}"
            continue
        if not ok(body[field]):
            return field, message
    return None


def public(dish):
    return {**dish, "available": dish["stock"] > 0}       # DEF-02


def parse_id(raw):
    try:
        return int(raw) if raw.isascii() and raw.isdigit() else None    # DEF-07
    except ValueError:
        return None


@app.middleware("http")
async def internal_error(request, call_next):
    """Lỗi chưa lường trước: trả 500 dạng JSON, không lộ traceback cho client."""
    try:
        return await call_next(request)
    except Exception:
        return error(500, "INTERNAL_ERROR", "Lỗi máy chủ")


@app.get("/health")
def health():
    return {"status": "ok"}


# ---------- xác thực ----------
@app.post("/auth/login")
async def login(request: Request):
    body, err = await read_json(request)
    if err:
        return err
    email, password = body.get("email"), body.get("password")
    if not isinstance(email, str) or not isinstance(password, str):
        return error(422, "VALIDATION_ERROR", "Cần email và password", "email" if not isinstance(email, str) else "password")
    if FAILED_LOGINS.get(email, 0) >= MAX_FAILED:
        return error(429, "TOO_MANY_ATTEMPTS", "Sai quá 3 lần, tài khoản tạm khóa")
    user = USERS.get(email)
    if user is None or user["password"] != password:
        FAILED_LOGINS[email] = FAILED_LOGINS.get(email, 0) + 1
        return error(401, "INVALID_CREDENTIALS", "Email hoặc mật khẩu không đúng")
    FAILED_LOGINS[email] = 0
    token = secrets.token_hex(16)
    TOKENS[token] = email
    return {"access_token": token, "token_type": "bearer", "role": user["role"]}


# ---------- món ăn ----------
@app.get("/dishes")
def list_dishes(category: str = "", available: str = "", page: str = "1", limit: str = "5"):
    page_no, size = parse_id(page), parse_id(limit)       # DEF-01: không ép kiểu int() thô
    if page_no is None or page_no < 1:
        return error(422, "INVALID_PARAM", "page phải là số nguyên ≥ 1", "page")
    if size is None or not 1 <= size <= 20:
        return error(422, "INVALID_PARAM", "limit phải là số nguyên 1–20", "limit")
    cat = category.strip().upper()
    if cat and cat not in CATEGORIES:
        return error(422, "INVALID_PARAM", "category không hợp lệ", "category")
    found = [public(d) for d in DISHES.values() if not cat or d["category"] == cat]
    if available.lower() == "true":
        found = [d for d in found if d["stock"] > 0]
    start = (page_no - 1) * size
    return {"items": found[start:start + size], "page": page_no, "limit": size,
            "total": len(found), "total_pages": math.ceil(len(found) / size)}


@app.get("/dishes/{dish_id}")
def get_dish(dish_id: str):
    did = parse_id(dish_id)
    if did is None:
        return error(422, "INVALID_PARAM", "id phải là số nguyên dương", "id")
    if did not in DISHES:
        return error(404, "DISH_NOT_FOUND", "Không tìm thấy món")
    return public(DISHES[did])


@app.post("/dishes", status_code=201)
async def create_dish(request: Request):
    user, err = require(request, "STAFF")
    if err:
        return err
    body, err = await read_json(request)
    if err:
        return err
    bad = validate_dish(body)
    if bad:
        return error(422, "VALIDATION_ERROR", bad[1], bad[0])
    if any(d["name"].lower() == body["name"].strip().lower() for d in DISHES.values()):
        return error(409, "DUPLICATE_NAME", "Tên món đã tồn tại", "name")
    did = NEXT_ID["dish"]
    NEXT_ID["dish"] += 1
    DISHES[did] = {"id": did, "name": body["name"].strip(), "category": body["category"],
                   "price": body["price"], "stock": body["stock"]}
    return JSONResponse(public(DISHES[did]), status_code=201, headers={"Location": f"/dishes/{did}"})


@app.patch("/dishes/{dish_id}")
async def patch_dish(dish_id: str, request: Request):
    user, err = require(request, "STAFF")
    if err:
        return err
    did = parse_id(dish_id)
    if did not in DISHES:
        return error(404, "DISH_NOT_FOUND", "Không tìm thấy món")
    body, err = await read_json(request)
    if err:
        return err
    bad = validate_dish(body, partial=True)
    if bad:
        return error(422, "VALIDATION_ERROR", bad[1], bad[0])
    DISHES[did].update({k: body[k] for k in ("name", "category", "price", "stock") if k in body})
    return public(DISHES[did])


@app.delete("/dishes/{dish_id}")
def delete_dish(dish_id: str, request: Request):
    user, err = require(request, "STAFF")          # DEF-03
    if err:
        return err
    did = parse_id(dish_id)
    if did not in DISHES:
        return error(404, "DISH_NOT_FOUND", "Không tìm thấy món")
    in_use = any(o["status"] == "PENDING" and any(i["dish_id"] == did for i in o["items"]) for o in ORDERS.values())
    if in_use:
        return error(409, "DISH_IN_USE", "Món đang có trong đơn chờ xử lý")
    del DISHES[did]
    return Response(status_code=204)


# ---------- đơn hàng ----------
def validate_items(items):
    """Trả về message lỗi hoặc None."""
    if not isinstance(items, list) or not 1 <= len(items) <= 5:
        return "items là danh sách 1–5 dòng"
    ids = []
    for line in items:
        if not isinstance(line, dict) or not is_int(line.get("dish_id"), 1, 10**9):
            return "dish_id là số nguyên dương"
        if not is_int(line.get("quantity"), 1, 10):
            return "quantity là số nguyên 1–10"
        ids.append(line["dish_id"])
    if len(set(ids)) != len(ids):
        return "Không lặp lại dish_id trong một đơn"
    return None


@app.post("/orders", status_code=201)
async def create_order(request: Request):
    user, err = require(request, "STUDENT")
    if err:
        return err
    body, err = await read_json(request)
    if err:
        return err
    key = request.headers.get("Idempotency-Key")                  # 3.1: chống đơn trùng
    fingerprint = json.dumps(body, sort_keys=True)
    if key and (user["id"], key) in IDEMPOTENCY:
        order_id, saved = IDEMPOTENCY[(user["id"], key)]
        if saved != fingerprint:
            return error(422, "IDEMPOTENCY_KEY_REUSED", "Idempotency-Key đã dùng cho đơn khác", "Idempotency-Key")
        return JSONResponse(ORDERS[order_id], status_code=201,
                            headers={"Location": f"/orders/{order_id}", "Idempotent-Replayed": "true"})
    bad = validate_items(body.get("items"))
    if bad:
        return error(422, "VALIDATION_ERROR", bad, "items")
    lines = []
    for line in body["items"]:
        dish = DISHES.get(line["dish_id"])
        if dish is None:
            return error(404, "DISH_NOT_FOUND", "Không tìm thấy món", dish_id=line["dish_id"])
        if line["quantity"] > dish["stock"]:
            return error(409, "OUT_OF_STOCK", "Món không đủ số lượng", dish_id=dish["id"])
        lines.append({"dish_id": dish["id"], "quantity": line["quantity"], "unit_price": dish["price"],
                      "line_total": line["quantity"] * dish["price"]})
    for line in lines:                                    # DEF-04: chỉ trừ kho khi MỌI dòng hợp lệ
        DISHES[line["dish_id"]]["stock"] -= line["quantity"]
    subtotal = sum(x["line_total"] for x in lines)
    discount = subtotal // 10 if subtotal >= DISCOUNT_FROM else 0
    oid = NEXT_ID["order"]
    NEXT_ID["order"] += 1
    ORDERS[oid] = {"id": oid, "student_id": user["id"], "status": "PENDING", "items": lines,
                   "subtotal": subtotal, "discount": discount, "total": subtotal - discount,
                   "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    if key:
        IDEMPOTENCY[(user["id"], key)] = (oid, fingerprint)
    return JSONResponse(ORDERS[oid], status_code=201, headers={"Location": f"/orders/{oid}"})


def find_order(request, order_id):
    """Trả về (user, order, None) hoặc (None, None, response lỗi)."""
    user, err = require(request)
    if err:
        return None, None, err
    oid = parse_id(order_id)
    if oid not in ORDERS:
        return None, None, error(404, "ORDER_NOT_FOUND", "Không tìm thấy đơn")
    if user["role"] != "STAFF" and ORDERS[oid]["student_id"] != user["id"]:   # DEF-05
        return None, None, error(403, "FORBIDDEN", "Không phải đơn của bạn")
    return user, ORDERS[oid], None


@app.get("/orders/{order_id}")
def get_order(order_id: str, request: Request):
    user, order, err = find_order(request, order_id)
    if err:
        return err
    if user["role"] != "STAFF" and order["student_id"] != user["id"]:
        return error(403, "FORBIDDEN", "Không phải đơn của bạn")
    return order


@app.post("/orders/{order_id}/cancel")
def cancel_order(order_id: str, request: Request):
    user, order, err = find_order(request, order_id)
    if err:
        return err
    if order["status"] != "PENDING":
        return error(409, "INVALID_STATUS", "Chỉ hủy được đơn đang chờ")
    for line in order["items"]:
        if line["dish_id"] in DISHES:
            DISHES[line["dish_id"]]["stock"] += line["quantity"]
    order["status"] = "CANCELLED"
    return order


@app.patch("/orders/{order_id}/status")
async def change_status(order_id: str, request: Request):
    user, err = require(request, "STAFF")
    if err:
        return err
    oid = parse_id(order_id)
    if oid not in ORDERS:
        return error(404, "ORDER_NOT_FOUND", "Không tìm thấy đơn")
    body, err = await read_json(request)
    if err:
        return err
    order = ORDERS[oid]
    if order["status"] not in NEXT_STATUS or body.get("status") != NEXT_STATUS[order["status"]]:   # DEF-06
        return error(409, "INVALID_TRANSITION", f"Không chuyển được từ {order['status']}", "status")
    order["status"] = body["status"]
    return order
