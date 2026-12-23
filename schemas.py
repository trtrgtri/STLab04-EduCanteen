"""JSON Schema của EduCanteen API (lớp assertion thứ 4: đủ trường, đúng kiểu, đúng giới hạn)."""
CATEGORIES = ["RICE", "NOODLE", "DRINK", "SNACK"]
STATUSES = ["PENDING", "PREPARING", "DONE", "CANCELLED"]

DISH = {
    "type": "object",
    "required": ["id", "name", "category", "price", "stock", "available"],
    "properties": {
        "id": {"type": "integer", "minimum": 1},
        "name": {"type": "string", "minLength": 2, "maxLength": 60},
        "category": {"enum": CATEGORIES},
        "price": {"type": "integer", "minimum": 1000, "maximum": 200000, "multipleOf": 1000},
        "stock": {"type": "integer", "minimum": 0, "maximum": 500},
        "available": {"type": "boolean"},
    },
}

DISH_PAGE = {
    "type": "object",
    "required": ["items", "page", "limit", "total", "total_pages"],
    "properties": {
        "items": {"type": "array", "items": DISH},
        "page": {"type": "integer", "minimum": 1},
        "limit": {"type": "integer", "minimum": 1, "maximum": 20},
        "total": {"type": "integer", "minimum": 0},
        "total_pages": {"type": "integer", "minimum": 0},
    },
}

LOGIN = {
    "type": "object",
    "required": ["access_token", "token_type", "role"],
    "properties": {
        "access_token": {"type": "string", "minLength": 16},
        "token_type": {"const": "bearer"},
        "role": {"enum": ["STAFF", "STUDENT"]},
    },
}

ORDER_LINE = {
    "type": "object",
    "required": ["dish_id", "quantity", "unit_price", "line_total"],
    "properties": {
        "dish_id": {"type": "integer", "minimum": 1},
        "quantity": {"type": "integer", "minimum": 1, "maximum": 10},
        "unit_price": {"type": "integer", "minimum": 1000},
        "line_total": {"type": "integer", "minimum": 1000},
    },
}

ORDER = {
    "type": "object",
    "required": ["id", "student_id", "status", "items", "total", "created_at"],
    "properties": {
        "id": {"type": "integer", "minimum": 1},
        "student_id": {"type": "integer", "minimum": 1},
        "status": {"enum": STATUSES},
        "items": {"type": "array", "minItems": 1, "maxItems": 5, "items": ORDER_LINE},
        "total": {"type": "integer", "minimum": 1000},
        "created_at": {"type": "string", "pattern": "(Z|[+-][0-9]{2}:[0-9]{2})$"},  # có múi giờ
    },
}

ERROR = {
    "type": "object",
    "required": ["error"],
    "properties": {
        "error": {
            "type": "object",
            "required": ["code", "message"],
            "properties": {
                "code": {"type": "string", "pattern": "^[A-Z_]+$"},
                "message": {"type": "string", "minLength": 1},
                "field": {"type": "string"},
                "dish_id": {"type": "integer"},
            },
        }
    },
}
