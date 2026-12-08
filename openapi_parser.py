import json
import os
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests as http_requests

from llama_index.core import SimpleDirectoryReader


class OpenAPIParser:
    def __init__(self, source: str | Path):
        self.source = str(source)
        self.spec: dict[str, Any] = {}
        self._load()

    def _load(self) -> None:
        if self.source.startswith(("http://", "https://")):
            self._load_from_url()
        else:
            self._load_from_file()

    def _load_from_url(self) -> None:
        resp = http_requests.get(self.source, timeout=30)
        resp.raise_for_status()
        content = resp.text

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            f.write(content)
            tmp_path = f.name

        try:
            documents = SimpleDirectoryReader(
                input_files=[tmp_path]
            ).load_data()
            text = documents[0].text if documents else content
            self.spec = json.loads(text)
        finally:
            os.unlink(tmp_path)

    def _load_from_file(self) -> None:
        path = Path(self.source)
        if not path.exists():
            raise FileNotFoundError(f"OpenAPI 文件不存在: {path}")

        documents = SimpleDirectoryReader(
            input_files=[str(path)]
        ).load_data()
        content = documents[0].text if documents else ""
        self.spec = json.loads(content)

    @property
    def title(self) -> str:
        return self.spec.get("info", {}).get("title", "Unknown API")

    @property
    def base_url(self) -> str:
        servers = self.spec.get("servers", [])
        if servers:
            return servers[0].get("url", "")

        if self.source.startswith(("http://", "https://")):
            parsed = urlparse(self.source)
            return f"{parsed.scheme}://{parsed.netloc}"

        return ""

    def get_all_endpoints(self) -> list[dict[str, Any]]:
        endpoints = []
        paths = self.spec.get("paths", {})

        for path, path_item in paths.items():
            for method, operation in path_item.items():
                if method.upper() not in {"GET", "POST", "PUT", "DELETE", "PATCH"}:
                    continue
                if not isinstance(operation, dict):
                    continue

                endpoint = self._parse_endpoint(path, method, operation)
                endpoints.append(endpoint)

        return endpoints

    def get_endpoint_by_id(self, operation_id: str) -> dict[str, Any] | None:
        for ep in self.get_all_endpoints():
            if ep.get("operation_id") == operation_id:
                return ep
        return None

    def _parse_endpoint(
        self, path: str, method: str, operation: dict[str, Any]
    ) -> dict[str, Any]:
        return {
            "path": path,
            "method": method.upper(),
            "summary": operation.get("summary", ""),
            "operation_id": operation.get("operationId", ""),
            "parameters": self._parse_parameters(operation.get("parameters", [])),
            "request_body": self._parse_request_body(operation.get("requestBody", {})),
            "responses": self._parse_responses(operation.get("responses", {})),
        }

    def _parse_parameters(
        self, parameters: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        result = []
        for param in parameters:
            result.append(
                {
                    "name": param.get("name", ""),
                    "in": param.get("in", ""),
                    "required": param.get("required", False),
                    "schema": param.get("schema", {}),
                    "example": param.get("example"),
                    "description": param.get("description", ""),
                }
            )
        return result

    def _parse_request_body(
        self, request_body: dict[str, Any]
    ) -> dict[str, Any] | None:
        if not request_body:
            return None

        content = request_body.get("content", {})
        json_content = content.get("application/json", {})
        schema_ref = json_content.get("schema", {})

        resolved_schema = self._resolve_schema_refs(schema_ref)

        return {
            "required": request_body.get("required", False),
            "content_type": "application/json",
            "schema": resolved_schema,
        }

    def _parse_responses(
        self, responses: dict[str, Any]
    ) -> dict[str, Any]:
        result = {}
        for status_code, response in responses.items():
            if not isinstance(response, dict):
                continue

            content = response.get("content", {})
            json_content = content.get("application/json", {})
            schema_ref = json_content.get("schema", {})

            resolved_schema = self._resolve_schema_refs(schema_ref)

            result[status_code] = {
                "description": response.get("description", ""),
                "schema": resolved_schema,
            }

        return result

    def _resolve_schema_refs(
        self, schema: dict[str, Any]
    ) -> dict[str, Any]:
        if "$ref" in schema:
            ref_path = schema["$ref"]
            resolved = self._resolve_ref(ref_path)
            if resolved:
                return resolved
            return schema

        result = {}
        for key, value in schema.items():
            if isinstance(value, dict):
                result[key] = self._resolve_schema_refs(value)
            elif isinstance(value, list):
                result[key] = [
                    self._resolve_schema_refs(item) if isinstance(item, dict) else item
                    for item in value
                ]
            else:
                result[key] = value

        return result

    def _resolve_ref(self, ref_path: str) -> dict[str, Any] | None:
        if not ref_path.startswith("#/"):
            return None

        parts = ref_path[2:].split("/")
        current = self.spec
        for part in parts:
            if isinstance(current, dict) and part in current:
                current = current[part]
            else:
                return None

        if isinstance(current, dict):
            return self._resolve_schema_refs(current)
        return None

    def get_schemas(self) -> dict[str, Any]:
        return self.spec.get("components", {}).get("schemas", {})
