import re
from typing import Any

from openapi_parser import OpenAPIParser


class TestGenerator:
    def __init__(
        self,
        parser: OpenAPIParser,
        base_url: str | None = None,
    ):
        self.parser = parser
        self.base_url = base_url or parser.base_url
        self.endpoints = parser.get_all_endpoints()

    def generate(self) -> str:
        lines: list[str] = []
        lines.extend(self._generate_header())
        lines.extend(self._generate_fixtures())

        for endpoint in self.endpoints:
            lines.extend(self._generate_endpoint_tests(endpoint))

        return "\n".join(lines)

    def _generate_header(self) -> list[str]:
        return [
            "import pytest",
            "import requests",
            "import json",
            "from typing import Any",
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
            "@pytest.fixture",
            "def sample_user_data():",
            "    return {",
            "        \"username\": \"testuser_001\",",
            "        \"email\": \"testuser_001@example.com\",",
            "        \"password\": \"password123\",",
            "        \"age\": 25,",
            "    }",
            "",
            "",
            "@pytest.fixture",
            "def created_user(api_client, sample_user_data):",
            "    url = f\"{BASE_URL}/users\"",
            "    resp = api_client.post(url, json=sample_user_data)",
            "    assert resp.status_code == 201, f\"创建用户失败: {resp.text}\"",
            "    data = resp.json()",
            "    assert data.get(\"data\") is not None",
            "    yield data[\"data\"]",
            "    if data[\"data\"].get(\"id\"):",
            "        api_client.delete(f\"{BASE_URL}/users/{data['data']['id']}\")",
            "",
            "",
        ]

    def _generate_endpoint_tests(self, endpoint: dict[str, Any]) -> list[str]:
        lines: list[str] = []
        method = endpoint["method"]
        path = endpoint["path"]
        summary = endpoint.get("summary", "")

        class_suffix = self._generate_class_suffix(path, method)
        test_class_name = f"Test{class_suffix}"

        lines.append(f"class {test_class_name}:")
        lines.append(f'    """{summary} ({method} {path})"""')
        lines.append("")

        success_codes = [c for c in endpoint["responses"].keys() if c.startswith("2")]
        error_codes = [c for c in endpoint["responses"].keys() if not c.startswith("2")]

        if success_codes:
            lines.extend(
                self._generate_success_test(endpoint, success_codes[0])
            )

        for error_code in error_codes:
            lines.extend(self._generate_error_test(endpoint, error_code))

        lines.append("")
        lines.append("")
        return lines

    def _generate_class_suffix(self, path: str, method: str) -> str:
        path_parts = [p for p in path.strip("/").split("/") if p]
        parts = []
        for p in path_parts:
            if p.startswith("{") and p.endswith("}"):
                parts.append("By" + self._pascal_case(p[1:-1]))
            else:
                parts.append(self._pascal_case(p))
        parts.append(method.capitalize())
        return "".join(parts)

    def _generate_success_test(
        self,
        endpoint: dict[str, Any],
        status_code: str,
    ) -> list[str]:
        lines: list[str] = []
        method = endpoint["method"]
        path = endpoint["path"]
        test_name = f"test_{method.lower()}_{self._sanitize_path(path)}_success"

        lines.append(f"    def {test_name}(self, api_client, created_user, sample_user_data):")

        url_line = self._generate_url_assignment(path, endpoint["parameters"])
        lines.append(f"        url = {url_line}")

        query_params = self._build_query_params(endpoint["parameters"])
        if query_params:
            lines.append(f"        params = {query_params}")

        request_body = endpoint.get("request_body")
        if request_body:
            payload_lines = self._build_payload_lines(endpoint)
            for pl in payload_lines:
                lines.append(f"        {pl}")

        response_schema = endpoint["responses"].get(status_code, {}).get("schema", {})

        lines.append("")
        lines.append("        # 发送请求")
        if method == "GET":
            if query_params:
                lines.append("        resp = api_client.get(url, params=params)")
            else:
                lines.append("        resp = api_client.get(url)")
        elif method == "POST":
            if request_body:
                lines.append("        resp = api_client.post(url, json=payload)")
            else:
                lines.append("        resp = api_client.post(url)")
        elif method == "PUT":
            if request_body:
                lines.append("        resp = api_client.put(url, json=payload)")
            else:
                lines.append("        resp = api_client.put(url)")
        elif method == "DELETE":
            lines.append("        resp = api_client.delete(url)")
        elif method == "PATCH":
            if request_body:
                lines.append("        resp = api_client.patch(url, json=payload)")
            else:
                lines.append("        resp = api_client.patch(url)")

        lines.append("")
        lines.append("        # 断言 HTTP 状态码")
        expected_code = int(status_code)
        lines.append(f"        assert resp.status_code == {expected_code}, \\")
        lines.append(f'            f"期望状态码 {expected_code}, 实际 {{resp.status_code}}: {{resp.text}}"')

        if status_code != "204":
            lines.append("")
            lines.append("        # 断言响应头 Content-Type")
            lines.append('        assert "application/json" in resp.headers.get("Content-Type", ""), \\')
            lines.append('            "响应 Content-Type 不是 application/json"')

            lines.append("")
            lines.append("        # 断言响应体 JSON 结构")
            lines.append("        data = resp.json()")
            lines.extend(self._generate_schema_assertions(response_schema, "data", indent=8))
        else:
            lines.append("")
            lines.append("        # 204 No Content 断言无响应体")
            lines.append("        assert len(resp.content) == 0, '204 响应不应包含内容'")

        lines.append("")
        return lines

    def _generate_error_test(
        self, endpoint: dict[str, Any], status_code: str
    ) -> list[str]:
        lines: list[str] = []
        method = endpoint["method"]
        path = endpoint["path"]
        error_desc = endpoint["responses"].get(status_code, {}).get("description", "")
        test_name = f"test_{method.lower()}_{self._sanitize_path(path)}_error_{status_code}"

        lines.append(f"    def {test_name}(self, api_client):")
        lines.append(f'        """{error_desc}"""')

        url_line = self._generate_url_assignment(path, endpoint["parameters"])
        lines.append(f"        url = {url_line}")

        lines.append("")

        if status_code in {"404"}:
            lines.append("        # 使用不存在的资源")
            url_line_404 = self._generate_url_assignment_with_nonexistent(path)
            if url_line_404 != url_line:
                lines.append(f"        url = {url_line_404}")
        elif status_code in {"400"}:
            lines.append("        # 发送无效参数")
        elif status_code in {"401"}:
            lines.append("        # 使用错误的认证信息")

        if method == "GET":
            lines.append("        resp = api_client.get(url)")
        elif method == "POST":
            request_body = endpoint.get("request_body")
            if request_body:
                if status_code == "400":
                    lines.append("        resp = api_client.post(url, json={\"invalid\": \"data\"})")
                else:
                    lines.append("        resp = api_client.post(url, json={})")
            else:
                lines.append("        resp = api_client.post(url)")
        elif method == "PUT":
            lines.append("        resp = api_client.put(url, json={})")
        elif method == "DELETE":
            lines.append("        resp = api_client.delete(url)")

        lines.append("")
        lines.append("        # 断言错误状态码")
        lines.append(f"        assert resp.status_code == {int(status_code)}, \\")
        lines.append(f'            f"期望状态码 {int(status_code)}, 实际 {{resp.status_code}}"')

        schema = endpoint["responses"].get(status_code, {}).get("schema", {})
        if schema:
            lines.append("")
            lines.append("        # 断言错误响应结构")
            lines.append("        data = resp.json()")
            lines.extend(self._generate_schema_assertions(schema, "data", indent=8))

        lines.append("")
        return lines

    def _generate_url_assignment(
        self, path: str, parameters: list[dict[str, Any]]
    ) -> str:
        path_params = [p for p in parameters if p["in"] == "path"]
        if not path_params:
            return f'f"{self.base_url}{path}"'

        has_user_id = any(p["name"] == "userId" for p in path_params)
        if has_user_id:
            return f'f"{self.base_url}/users/{{created_user.get(\"id\", 1)}}"'

        return f'f"{self.base_url}{path}"'

    def _generate_url_assignment_with_nonexistent(self, path: str) -> str:
        if "userId" in path:
            return f'"{self.base_url}/users/99999999"'
        return f'f"{self.base_url}{path}"'

    def _build_query_params(self, parameters: list[dict[str, Any]]) -> str:
        query_params = [p for p in parameters if p["in"] == "query"]
        if not query_params:
            return ""

        items = []
        for p in query_params:
            name = p["name"]
            schema = p.get("schema", {})
            default = schema.get("default", 1 if schema.get("type") == "integer" else "test")
            items.append(f'"{name}": {default}')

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
                    lines.append(f"{prefix}# 断言必填字段 '{prop_name}' 存在")
                    lines.append(
                        f'{prefix}assert "{prop_name}" in {var_name}, '
                        f'"响应缺少必填字段: {prop_name}"'
                    )

                prop_type = prop_schema.get("type", "")
                example = prop_schema.get("example")

                if prop_type == "string":
                    lines.append(
                        f"{prefix}assert isinstance({prop_var}, str), "
                        f'"字段 {prop_name} 应该是字符串类型"'
                    )
                    if example:
                        lines.append(
                            f"{prefix}assert len({prop_var}) > 0, "
                            f'"字段 {prop_name} 不应为空字符串"'
                        )
                elif prop_type == "integer":
                    lines.append(
                        f"{prefix}assert isinstance({prop_var}, int), "
                        f'"字段 {prop_name} 应该是整数类型"'
                    )
                elif prop_type == "number":
                    lines.append(
                        f"{prefix}assert isinstance({prop_var}, (int, float)), "
                        f'"字段 {prop_name} 应该是数字类型"'
                    )
                elif prop_type == "boolean":
                    lines.append(
                        f"{prefix}assert isinstance({prop_var}, bool), "
                        f'"字段 {prop_name} 应该是布尔类型"'
                    )
                elif prop_type == "array":
                    lines.append(
                        f"{prefix}assert isinstance({prop_var}, list), "
                        f'"字段 {prop_name} 应该是数组类型"'
                    )
                    if items and isinstance(items, dict):
                        lines.append(f"{prefix}if len({prop_var}) > 0:")
                        lines.append(f"{prefix}    first_item = {prop_var}[0]")
                        lines.extend(
                            self._generate_schema_assertions(
                                items, "first_item", indent + 4
                            )
                        )
                elif prop_type == "object":
                    lines.append(
                        f"{prefix}assert isinstance({prop_var}, dict), "
                        f'"字段 {prop_name} 应该是对象类型"'
                    )
                    if prop_schema.get("properties"):
                        lines.extend(
                            self._generate_schema_assertions(
                                prop_schema, prop_var, indent
                            )
                        )

                enum_values = prop_schema.get("enum")
                if enum_values:
                    enum_str = ", ".join(f'"{v}"' for v in enum_values)
                    enum_var = f"{var_name}['{prop_name}']"
                    lines.append(
                        f"{prefix}assert {enum_var} in [{enum_str}], "
                        f'"字段 {prop_name} 值不在允许值范围内"'
                    )

        elif schema_type == "array" and items and isinstance(items, dict):
            lines.append(f"{prefix}assert isinstance({var_name}, list), 'data 应该是数组'")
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
