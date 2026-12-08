import re
from typing import Any


class NL2AssertConverter:
    """
    自然语言 → pytest 断言代码转换器

    支持中英双语, 使用 resp (requests.Response) 和 data (resp.json()) 变量
    """

    STATUS_CODE_NAMES = {
        "ok": 200, "success": 200, "成功": 200,
        "created": 201, "已创建": 201,
        "no content": 204, "无内容": 204,
        "bad request": 400, "参数错误": 400,
        "unauthorized": 401, "未授权": 401,
        "forbidden": 403, "禁止": 403,
        "not found": 404, "不存在": 404, "找不到": 404,
        "conflict": 409, "冲突": 409,
        "internal error": 500, "服务器错误": 500,
    }

    TYPE_MAP = {
        "string": "str", "str": "str", "字符串": "str",
        "integer": "int", "int": "int", "整数": "int",
        "number": "(int, float)", "float": "(int, float)", "数字": "(int, float)",
        "boolean": "bool", "bool": "bool", "布尔": "bool",
        "array": "list", "list": "list", "数组": "list",
        "object": "dict", "dict": "dict", "对象": "dict",
    }

    CHINESE_FIELD_NAME = r"[\u4e00-\u9fff]+(?:[\u4e00-\u9fff0-9]*[\u4e00-\u9fff0-9])?"
    LATIN_FIELD_NAME = r"[a-zA-Z_][a-zA-Z0-9_.]*"

    def convert(
        self, nl_text: str, endpoint: dict[str, Any] | None = None
    ) -> str:
        lines = [l.strip() for l in nl_text.strip().split("\n") if l.strip()]
        result_lines: list[str] = []

        for line in lines:
            code = self._convert_single(line, endpoint)
            if code:
                result_lines.append(code)

        return "\n".join(result_lines)

    def _convert_single(
        self, line: str, endpoint: dict[str, Any] | None
    ) -> str:
        s = line.strip().rstrip(".。!！?？，,;；")

        if self._looks_like_code(s):
            return s

        checks = [
            ("status_code", self._check_status_code),
            ("response_time", self._check_response_time),
            ("content_type", self._check_content_type),
            ("response_ok", self._check_response_ok),
            ("data_not_empty", self._check_data_not_empty),
            ("data_type", self._check_data_type),
            ("field_not_empty", self._check_field_not_empty),
            ("field_exists", self._check_field_exists),
            ("field_type", self._check_field_type),
            ("field_contains", self._check_field_contains),
            ("field_equals", self._check_field_equals),
        ]

        for name, fn in checks:
            result = fn(s, endpoint)
            if result is not None:
                return result

        return f"# ⚠️ 无法识别: {s}"

    def _check_status_code(
        self, s: str, _ep: dict[str, Any] | None
    ) -> str | None:
        patterns = [
            r"status\s*code\s*(?:is|==|=|:|should\s*be)\s*(\d{3})",
            r"return\s*code\s*(?:is|==|=|:)\s*(\d{3})",
            r"(?:http\s*status|状态码|返回码)\s*(?:是|等于|为|应该|should\s*be|==|=|:)?\s*(\d{3})",
            r"status\s*code\s*(?:is|==|=|:|should\s*be)\s*([a-zA-Z\s]+)",
            r"(?:http\s*status|状态码|返回码)\s*(?:是|等于|为|应该)?\s*([a-zA-Z\s\u4e00-\u9fff]+)",
            r"返回\s*(\d{3})\s*(?:状态|状态码|code)?",
            r"响应\s*(\d{3})\s*(?:状态|状态码)?",
        ]

        for pat in patterns:
            m = re.search(pat, s, re.IGNORECASE)
            if m:
                raw = m.group(1).strip().lower()
                if raw.isdigit():
                    code = int(raw)
                elif raw in self.STATUS_CODE_NAMES:
                    code = self.STATUS_CODE_NAMES[raw]
                else:
                    code = self.STATUS_CODE_NAMES.get(raw.strip())
                    if code is None:
                        return None

                return (
                    f"assert resp.status_code == {code}, "
                    f"f'期望 status_code={code}, 实际={{resp.status_code}}'"
                )
        return None

    def _check_response_time(
        self, s: str, _ep: dict[str, Any] | None
    ) -> str | None:
        patterns = [
            r"(?:response|resp)\s*time\s*(?:less\s*than|<|<=|不超过|小于|快于)\s*(\d+(?:\.\d+)?)\s*(ms|秒|s|毫秒|second|seconds)",
            r"(?:响应时间|接口耗时|返回时间)\s*(?:小于|少于|不超过|快于|should\s*be\s*less\s*than|<)\s*(\d+(?:\.\d+)?)\s*(毫秒|ms|秒|s)",
            r"(?:timeout|超时)\s*(\d+(?:\.\d+)?)\s*(ms|秒|s|毫秒)",
        ]

        for pat in patterns:
            m = re.search(pat, s, re.IGNORECASE)
            if m:
                num = float(m.group(1))
                unit = m.group(2).strip().lower()
                is_ms = unit in {"ms", "毫秒"}
                seconds = num / 1000.0 if is_ms else num
                return (
                    f"assert resp.elapsed.total_seconds() < {seconds}, "
                    f"f'响应超时: {{resp.elapsed.total_seconds():.3f}}s'"
                )
        return None

    def _check_content_type(
        self, s: str, _ep: dict[str, Any] | None
    ) -> str | None:
        if re.search(r"(?:响应头|header).*(?:包含|是|为|contains).*json", s, re.IGNORECASE):
            return '"application/json" in resp.headers.get("Content-Type", "")'
        if re.search(r"(?:返回|响应).*(?:content[-_]?type|类型).*(?:json)", s, re.IGNORECASE):
            return '"application/json" in resp.headers.get("Content-Type", "")'
        if re.search(r"content\s*type.*json", s, re.IGNORECASE):
            return '"application/json" in resp.headers.get("Content-Type", "")'
        return None

    def _check_response_ok(
        self, s: str, endpoint: dict[str, Any] | None
    ) -> str | None:
        if re.search(r"^(?:(?:响应|返回|接口).*(?:成功|success|ok|正常)|ok|success|成功)$", s, re.IGNORECASE):
            expected = 200
            if endpoint:
                success_codes = [
                    c for c in endpoint.get("responses", {}).keys() if c.startswith("2")
                ]
                if success_codes:
                    expected = int(success_codes[0])
            return (
                f"assert resp.status_code == {expected}, "
                f"f'期望 status_code={expected}, 实际={{resp.status_code}}: {{resp.text}}'"
            )
        return None

    def _check_data_not_empty(
        self, s: str, _ep: dict[str, Any] | None
    ) -> str | None:
        if re.search(r"^(?:返回数据|data)\s*(?:不为空|非空|not\s*empty|not\s*none)", s, re.IGNORECASE):
            return "assert data is not None, f'返回数据不应为 None'"
        return None

    def _check_data_type(
        self, s: str, _ep: dict[str, Any] | None
    ) -> str | None:
        m = re.match(
            r"^(?:返回数据|data)\s*(?:是|应为|应该是|is\s*(?:a\s*)?)\s*(array|list|数组|object|dict|对象)",
            s, re.IGNORECASE,
        )
        if m:
            type_kw = m.group(1).lower()
            py_type = self.TYPE_MAP.get(type_kw, type_kw)
            return f"assert isinstance(data, {py_type}), f'data 应为 {type_kw} 类型'"
        return None

    def _extract_field_name(self, s: str, keyword_positions: list[tuple[int, int]]) -> str | None:
        """从字符串开头和关键字之间提取字段名"""
        best_field = None
        for start, end in keyword_positions:
            before = s[:start].strip()
            if not before:
                continue
            m = re.search(rf"({self.LATIN_FIELD_NAME}|{self.CHINESE_FIELD_NAME})\s*$", before)
            if m:
                best_field = m.group(1)
                break
        if not best_field:
            for start, end in keyword_positions:
                after = s[end:].strip()
                if not after:
                    continue
                m = re.match(rf"^\s*({self.LATIN_FIELD_NAME}|{self.CHINESE_FIELD_NAME})", after)
                if m:
                    best_field = m.group(1)
                    break
        return best_field

    def _check_field_not_empty(
        self, s: str, _ep: dict[str, Any] | None
    ) -> str | None:
        patterns = [
            (r"([\w.]+|[\u4e00-\u9fff]+)\s*(?:字段\s*)?(?:不为空|非空|not\s*empty|not\s*none)", None),
            (r"(?:字段\s*)?([\w.]+|[\u4e00-\u9fff]+)\s*(?:不为空|非空|not\s*empty|not\s*none)", None),
            (r"([\w.]+|[\u4e00-\u9fff]+)\s*(?:is\s*not\s*(?:none|empty|null))", None),
            (r"字段\s*([\w.]+|[\u4e00-\u9fff]+)\s*(?:不为空|非空|not\s*empty|not\s*none)", None),
        ]
        for pat, _ in patterns:
            m = re.search(pat, s, re.IGNORECASE)
            if m:
                field = m.group(1).strip()
                var = self._dot_path(field)
                return (
                    f"assert {var} is not None, "
                    f"f'字段 {field} 不应为 None'"
                )
        return None

    def _check_field_exists(
        self, s: str, _ep: dict[str, Any] | None
    ) -> str | None:
        has_negation = bool(re.search(r"(?:missing|缺少|没有|不存在)", s, re.IGNORECASE))

        if has_negation:
            pats = [
                r"(?:missing|缺少|没有|不存在)\s*(?:字段\s*)?([\w.]+|[\u4e00-\u9fff]+)",
                r"字段\s*([\w.]+|[\u4e00-\u9fff]+)\s*(?:不存在|没有)",
                r"([\w.]+|[\u4e00-\u9fff]+)\s*(?:字段\s*)?\s*不存在",
            ]
            for pat in pats:
                m = re.search(pat, s, re.IGNORECASE)
                if m:
                    field = m.group(1).strip()
                    return (
                        f'assert "{field.split(".")[0]}" not in data, '
                        f'f"字段 {field} 不应该存在"'
                    )

        pats = [
            r"(?:字段\s*)?([\w.]+|[\u4e00-\u9fff]+)\s*(?:字段\s*)?(?:exists|存在|有|must\s*exist|should\s*exist)",
            r"(?:字段\s*)?([\w.]+|[\u4e00-\u9fff]+)\s*字段\s*(?:存在|有)",
        ]
        for pat in pats:
            m = re.search(pat, s, re.IGNORECASE)
            if m:
                field = m.group(1).strip()
                top_key = field.split(".")[0]
                return (
                    f'assert "{top_key}" in data, '
                    f'f"响应缺少字段: {field}"'
                )

        return None

    def _check_field_type(
        self, s: str, _ep: dict[str, Any] | None
    ) -> str | None:
        pats = [
            r"([\w.]+|[\u4e00-\u9fff]+)\s*(?:字段\s*)?(?:应该是|应为|是|is\s*(?:a\s*)?|type\s*(?:is|是))\s*(string|str|字符串|integer|int|整数|number|数字|float|boolean|bool|布尔|array|list|数组|object|dict|对象)",
            r"字段\s*([\w.]+|[\u4e00-\u9fff]+)\s*(?:应该是|应为|是)\s*(string|str|字符串|integer|int|整数|number|数字|float|boolean|bool|布尔|array|list|数组|object|dict|对象)",
        ]

        for pat in pats:
            m = re.search(pat, s, re.IGNORECASE)
            if m:
                field = m.group(1).strip()
                type_name = m.group(2).strip().lower()
                py_type = self.TYPE_MAP.get(type_name, type_name)
                var = self._dot_path(field)
                return (
                    f"assert isinstance({var}, {py_type}), "
                    f'f"字段 {field} 应为 {type_name} 类型, 实际 {{type({var}).__name__}}"'
                )
        return None

    def _check_field_equals(
        self, s: str, _ep: dict[str, Any] | None
    ) -> str | None:
        pats = [
            r"([\w.]+|[\u4e00-\u9fff]+)\s*(?:字段\s*)?(?:应该|等于|是|为|==|==|equals|[:=])\s*['\"]?([^'\"]+)['\"]?$",
            r"([\w.]+|[\u4e00-\u9fff]+)\s*字段\s*(?:应该|等于|是|为)\s*['\"]?([^'\"]+)['\"]?$",
            r"字段\s*([\w.]+|[\u4e00-\u9fff]+)\s*(?:应该|等于|是|为)\s*['\"]?([^'\"]+)['\"]?$",
            r"([\w.]+|[\u4e00-\u9fff]+)\s*(?:is|==|equals)\s*['\"]?([^'\"]+)['\"]?$",
        ]

        for pat in pats:
            m = re.search(pat, s, re.IGNORECASE)
            if m:
                field = m.group(1).strip()
                value = m.group(2).strip().rstrip("'\"")
                var = self._dot_path(field)
                py_val = self._to_python_value(value)
                return (
                    f"assert {var} == {py_val}, "
                    f'f"字段 {field} 期望 {{ {py_val} }}, 实际 {{ {var} }}"'
                )
        return None

    def _check_field_contains(
        self, s: str, _ep: dict[str, Any] | None
    ) -> str | None:
        pats = [
            r"([\w.]+|[\u4e00-\u9fff]+)\s*(?:字段\s*)?(?:包含|包括|contains|includes|has)\s*['\"]?([^'\"]+)['\"]?",
            r"([\w.]+|[\u4e00-\u9fff]+)\s*(?:里面\s*)?(?:有|contains)\s*['\"]?([^'\"]+)['\"]?",
        ]
        for pat in pats:
            m = re.search(pat, s, re.IGNORECASE)
            if m:
                field = m.group(1).strip()
                contains_val = m.group(2).strip()
                var = self._dot_path(field)
                return (
                    f'assert str("{contains_val}").lower() in str({var}).lower(), '
                    f'f"字段 {field} 应包含 {contains_val}, 实际 {{ {var} }}"'
                )
        return None

    @staticmethod
    def _dot_path(field_name: str) -> str:
        parts = field_name.split(".")
        result = "data"
        for p in parts:
            result += f"['{p}']"
        return result

    @staticmethod
    def _to_python_value(value_str: str) -> str:
        v = value_str.strip().strip("'\"")

        if v.lower() in {"true", "yes", "是"}:
            return "True"
        if v.lower() in {"false", "no", "否"}:
            return "False"
        if v.lower() in {"none", "null", "nil", "空"}:
            return "None"

        if re.match(r"^-?\d+$", v):
            return v
        if re.match(r"^-?\d+\.\d+$", v):
            return v

        return f"'{v}'"

    @staticmethod
    def _looks_like_code(text: str) -> bool:
        if text.startswith("#") or text.startswith("assert "):
            return True
        if text.startswith("resp.") or text.startswith("data[") or text.startswith("data."):
            return True
        return False
