import json
import re
from typing import Any


def _infer_value(field_schema: dict[str, Any]) -> Any:
    """根据 OpenAPI schema 推断一个合理的示例值"""
    if not isinstance(field_schema, dict):
        return None

    if "example" in field_schema and field_schema["example"] is not None:
        return field_schema["example"]

    if "default" in field_schema and field_schema["default"] is not None:
        return field_schema["default"]

    if "enum" in field_schema and field_schema["enum"]:
        return field_schema["enum"][0]

    ftype = field_schema.get("type", "string")
    fmt = field_schema.get("format", "")

    if ftype == "string":
        if fmt == "email":
            return "test@example.com"
        if fmt == "date" or fmt == "date-time":
            return "2024-01-15T10:30:00Z"
        if fmt == "uuid":
            return "123e4567-e89b-12d3-a456-426614174000"
        if fmt == "uri":
            return "https://example.com"
        if fmt == "password":
            return "testpassword123"
        return field_schema.get("description", "") or "test_value"

    if ftype == "integer":
        if "minimum" in field_schema:
            return field_schema["minimum"]
        if fmt == "int64":
            return 100000000
        return 1

    if ftype == "number":
        if "minimum" in field_schema:
            return float(field_schema["minimum"])
        return 1.0

    if ftype == "boolean":
        return True

    if ftype == "null":
        return None

    if ftype == "array":
        items = field_schema.get("items", {})
        return [_infer_value(items or {})]

    if ftype == "object":
        props = field_schema.get("properties", {}) or {}
        obj = {}
        for name, prop_schema in props.items():
            obj[name] = _infer_value(prop_schema)
        return obj

    return None


def generate_payload_from_schema(schema: dict[str, Any]) -> str:
    """
    根据 OpenAPI 已解析的 schema 生成示例 JSON 请求体。

    schema 格式 (来自 OpenAPIParser._parse_request_body):
        {
          "required": bool,
          "content_type": "application/json",
          "schema": { "type": "object", "properties": {...}, "required": [...] }
        }
    也接受直接的 schema dict (properties 在顶层).
    """
    if not schema:
        return "{}"

    properties = {}
    required_fields = []

    # schema 可能是外层包裹 {schema: {...}, content_type: ...} 也可能直接是内层 schema
    inner = schema.get("schema", schema) if isinstance(schema, dict) else schema
    if isinstance(inner, dict):
        properties = inner.get("properties", {}) or {}
        required_fields = inner.get("required", []) or []

    if not properties:
        if isinstance(schema, dict) and schema.get("type") == "object":
            properties = schema.get("properties", {}) or {}
            required_fields = schema.get("required", []) or []
        else:
            return "{}"

    result = {}
    for name, prop_schema in properties.items():
        if isinstance(prop_schema, dict):
            result[name] = _infer_value(prop_schema)
        else:
            result[name] = None

    return json.dumps(result, ensure_ascii=False, indent=2)


_WELL_KNOWN_PATTERNS = [
    (re.compile(r"创建|新增|添加|create|add|new", re.I), "create"),
    (re.compile(r"更新|修改|edit|update|modify", re.I), "update"),
    (re.compile(r"删除|remove|delete", re.I), "delete"),
    (re.compile(r"登录|login|signin|sign in", re.I), "login"),
    (re.compile(r"注册|register|signup|sign up", re.I), "register"),
    (re.compile(r"查询|搜索|search|find|get", re.I), "query"),
    (re.compile(r"上传|upload|file", re.I), "upload"),
]


def match_intent(text: str) -> str | None:
    """从自然语言中匹配用户意图"""
    if not text:
        return None
    for pattern, intent in _WELL_KNOWN_PATTERNS:
        if pattern.search(text):
            return intent
    return None


if __name__ == "__main__":
    import json as _json

    with open("openapi_example.json") as f:
        spec = _json.load(f)

    from openapi_parser import OpenAPIParser
    parser = OpenAPIParser("openapi_example.json")

    for ep in parser.get_all_endpoints():
        rb = ep.get("request_body")
        if rb:
            print(f"\n=== {ep['method']} {ep['path']} ({ep.get('operation_id','')}) ===")
            payload = generate_payload_from_schema(rb)
            print(payload)
