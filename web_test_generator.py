import re
from typing import Any

from openapi_parser import OpenAPIParser


class WebTestGenerator:
    def __init__(
        self,
        parser: OpenAPIParser,
        endpoint: dict[str, Any],
        base_url: str | None = None,
        custom_assertions: str = "",
        custom_payload: str = "",
        custom_path_params: dict[str, Any] | None = None,
        custom_query_params: dict[str, Any] | None = None,
    ):
        self.parser = parser
        self.base_url = base_url or parser.base_url
        self.endpoint = endpoint
        self.custom_assertions = custom_assertions.strip()
        self.custom_payload = custom_payload.strip()
        self.custom_path_params = custom_path_params or {}
        self.custom_query_params = custom_query_params or {}

    def generate(self) -> str:
        lines: list[str] = []
        lines.extend(self._generate_header())
        lines.extend(self._generate_fixtures())

        class_name = self._generate_class_name(self.endpoint)
        lines.append(f"class {class_name}:")
        lines.append(f'    """{self.endpoint.get("summary", "")} ({self.endpoint["method"]} {self.endpoint["path"]})"""')
        lines.append("")
        lines.extend(self._generate_single_test(self.endpoint))
        lines.append("")
        return "\n".join(lines)

    def _generate_header(self) -> list[str]:
        return [
            "import pytest",
            "import requests",
            "import json",
            "",
            f'BASE_URL = "{self.base_url}"',
            "",
            "",
        ]

    def _generate_fixtures(self) -> list[str]:
        return [
            "@pytest.fixture(scope=\"session\")",
            "def api_client():",
            "    session = requests.Session()",
            "    session.headers.update({\"Content-Type\": \"application/json\"})",
            "    return session",
            "",
            "",
        ]

    def _generate_class_name(self, endpoint: dict[str, Any]) -> str:
        method = endpoint["method"]
        path = endpoint["path"]
        path_parts = [p for p in path.strip("/").split("/") if p]
        parts = []
        for p in path_parts:
            if p.startswith("{") and p.endswith("}"):
                parts.append("By" + self._pascal_case(p[1:-1]))
            else:
                parts.append(self._pascal_case(p))
        parts.append(method.capitalize())
        return f"Test{''.join(parts)}"

    def _generate_single_test(
        self,
        endpoint: dict[str, Any],
    ) -> list[str]:
        lines: list[str] = []
        method = endpoint["method"]
        path = endpoint["path"]
        test_name = f"test_{method.lower()}_{self._sanitize_path(path)}"

        path_params = [p for p in endpoint["parameters"] if p["in"] == "path"]
        url_line = self._build_url(path, path_params)
        custom_path_used = self._has_custom_path_params(path_params)

        lines.append(f"    def {test_name}(self, api_client):")
        if custom_path_used:
            for p in path_params:
                val = self.custom_path_params.get(p["name"])
                if val is not None:
                    lines.append(f'        {p["name"]} = {repr(val)}')
        lines.append(f"        url = {url_line}")

        query_params = [p for p in endpoint["parameters"] if p["in"] == "query"]
        if query_params:
            params_dict = self._build_query_params(query_params)
            lines.append(f"        params = {params_dict}")

        has_request_body = endpoint.get("request_body") is not None or self.custom_payload
        if has_request_body:
            if self.custom_payload:
                lines.append(f"        payload = {self.custom_payload}")
            elif endpoint.get("request_body"):
                for pl in self._build_payload_lines(endpoint):
                    lines.append(f"        {pl}")

        lines.append("")
        lines.append("        # 发送请求")
        call_line = self._build_request_call(method, endpoint, has_request_body, bool(query_params))
        lines.append(f"        resp = api_client.{call_line}")

        lines.append("")
        lines.append("        # ===== 基础断言 ===== ")
        success_codes = [c for c in endpoint["responses"].keys() if c.startswith("2")]
        error_codes = [c for c in endpoint["responses"].keys() if not c.startswith("2")]
        expected_code = success_codes[0] if success_codes else (error_codes[0] if error_codes else "200")
        lines.append(f"        assert resp.status_code == {expected_code}, \\")
        lines.append(f'            f"期望状态码 {expected_code}, 实际 {{resp.status_code}}: {{resp.text}}"')

        if expected_code != "204":
            lines.append("")
            lines.append('        assert "application/json" in resp.headers.get("Content-Type", ""), \\')
            lines.append('            "响应 Content-Type 不是 application/json"')
            lines.append("")
            lines.append("        data = resp.json()")

            response_schema = endpoint["responses"].get(expected_code, {}).get("schema", {})
            lines.extend(self._generate_schema_assertions(response_schema, "data", indent=8))
        else:
            lines.append("        assert len(resp.content) == 0, '204 响应不应包含内容'")

        if self.custom_assertions:
            lines.append("")
            lines.append("        # ===== 自定义断言 ===== ")
            for ca_line in self.custom_assertions.split("\n"):
                ca_line = ca_line.strip()
                if ca_line and not ca_line.startswith("#"):
                    lines.append(f"        {ca_line}")

        lines.append("")
        return lines

    def _has_custom_path_params(self, path_params: list[dict[str, Any]]) -> bool:
        return any(
            self.custom_path_params.get(p["name"]) is not None
            for p in path_params
        )

    def _build_url(self, path: str, path_params: list[dict[str, Any]]) -> str:
        if not path_params:
            return f'f"{self.base_url}{path}"'

        has_custom = self._has_custom_path_params(path_params)

        if has_custom:
            final_path = path
            for p in path_params:
                val = self.custom_path_params.get(p["name"])
                if val is not None:
                    final_path = final_path.replace(f"{{{p['name']}}}", "{" + p["name"] + "}")
            return f'f"{self.base_url}{final_path}"'

        replacements = {}
        for p in path_params:
            schema = p.get("schema", {})
            ptype = schema.get("type", "integer")
            if ptype == "string":
                replacements[p["name"]] = '"test"'
            else:
                replacements[p["name"]] = "1"

        final_path = path
        for name, val in replacements.items():
            final_path = final_path.replace(f"{{{name}}}", str(val).strip('"'))

        return f'"{self.base_url}{final_path}"'

    def _build_request_call(
        self,
        method: str,
        endpoint: dict[str, Any],
        has_body: bool,
        has_query: bool,
    ) -> str:
        args = ["url"]
        if has_query:
            args.append("params=params")
        if method in {"POST", "PUT", "PATCH"} and has_body:
            args.append("json=payload")
        return f"{method.lower()}({', '.join(args)})"

    def _build_query_params(self, parameters: list[dict[str, Any]]) -> str:
        items = []
        for p in parameters:
            name = p["name"]
            if name in self.custom_query_params:
                items.append(f'"{name}": {repr(self.custom_query_params[name])}')
                continue
            schema = p.get("schema", {})
            default = schema.get("default")
            ptype = schema.get("type", "string")
            if default is not None:
                val = repr(default)
            elif ptype == "integer":
                val = "1"
            elif ptype == "boolean":
                val = "True"
            else:
                val = f'"test_{name}"'
            items.append(f'"{name}": {val}')
        return "{" + ", ".join(items) + "}"

    def _build_payload_lines(self, endpoint: dict[str, Any]) -> list[str]:
        request_body = endpoint.get("request_body")
        if not request_body:
            return ["payload = {}"]

        schema = request_body.get("schema", {})
        properties = schema.get("properties", {})
        if not properties:
            return ["payload = {}"]

        lines = ["payload = {"]
        for prop_name, prop_schema in properties.items():
            prop_type = prop_schema.get("type", "string")
            example = prop_schema.get("example")

            if example is not None:
                value = repr(example)
            elif prop_type == "string":
                value = f'"test_{prop_name}"'
            elif prop_type == "integer":
                value = "1"
            elif prop_type == "number":
                value = "1.0"
            elif prop_type == "boolean":
                value = "True"
            elif prop_type == "array":
                value = "[]"
            elif prop_type == "object":
                value = "{}"
            else:
                value = "None"

            lines.append(f'    "{prop_name}": {value},')
        lines.append("}")
        return lines

    def _generate_schema_assertions(
        self, schema: dict[str, Any], var_name: str, indent: int = 0
    ) -> list[str]:
        lines: list[str] = []
        prefix = " " * indent

        if not schema:
            return lines

        schema_type = schema.get("type", "")
        properties = schema.get("properties", {})
        required_fields = schema.get("required", [])
        items = schema.get("items", {})

        if schema_type == "object" and properties:
            for prop_name, prop_schema in properties.items():
                prop_var = f"{var_name}['{prop_name}']"

                if prop_name in required_fields:
                    lines.append(
                        f'{prefix}assert "{prop_name}" in {var_name}, '
                        f'"响应缺少必填字段: {prop_name}"'
                    )

                prop_type = prop_schema.get("type", "")
                if prop_type == "string":
                    lines.append(
                        f"{prefix}assert isinstance({prop_var}, str), "
                        f'"{prop_name} 应为字符串"'
                    )
                elif prop_type == "integer":
                    lines.append(
                        f"{prefix}assert isinstance({prop_var}, int), "
                        f'"{prop_name} 应为整数"'
                    )
                elif prop_type == "number":
                    lines.append(
                        f"{prefix}assert isinstance({prop_var}, (int, float)), "
                        f'"{prop_name} 应为数字"'
                    )
                elif prop_type == "boolean":
                    lines.append(
                        f"{prefix}assert isinstance({prop_var}, bool), "
                        f'"{prop_name} 应为布尔值"'
                    )
                elif prop_type == "array":
                    lines.append(
                        f"{prefix}assert isinstance({prop_var}, list), "
                        f'"{prop_name} 应为数组"'
                    )
                elif prop_type == "object":
                    lines.append(
                        f"{prefix}assert isinstance({prop_var}, dict), "
                        f'"{prop_name} 应为对象"'
                    )

                enum_values = prop_schema.get("enum")
                if enum_values:
                    enum_str = ", ".join(f'"{v}"' for v in enum_values)
                    lines.append(
                        f"{prefix}assert {prop_var} in [{enum_str}], "
                        f'"{prop_name} 值不在允许范围内"'
                    )

        elif schema_type == "array" and items and isinstance(items, dict):
            lines.append(f"{prefix}assert isinstance({var_name}, list)")
            lines.append(f"{prefix}if len({var_name}) > 0:")
            lines.append(f"{prefix}    item = {var_name}[0]")
            lines.extend(
                self._generate_schema_assertions(items, "item", indent + 4)
            )

        return lines

    @staticmethod
    def _sanitize_path(path: str) -> str:
        path = path.strip("/")
        path = re.sub(r"\{[^}]+\}", "by_id", path)
        path = re.sub(r"[^a-zA-Z0-9]+", "_", path)
        path = path.strip("_")
        return path.lower() or "root"

    @staticmethod
    def _pascal_case(s: str) -> str:
        parts = s.split("_")
        return "".join(p.capitalize() for p in parts if p)
