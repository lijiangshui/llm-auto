import json
import os
import re
import time
from typing import Any

import requests


class LLMClient:
    """
    统一 LLM 调用层，支持 Ollama 和 OpenAI 兼容 API。

    用法:
        llm = LLMClient(base_url="http://localhost:11434", model="qwen2.5:7b")
        code = llm.nl_to_assert("状态码是 200", endpoint_schema={...})
        payload = llm.nl_to_payload("创建一个名为 test 的商品", request_body_schema={...})

    优先级: runtime kwargs > env vars > defaults
    """

    DEFAULT_OLLAMA_URL = "http://localhost:11434"
    DEFAULT_OPENAI_URL = "https://api.deepseek.com/v1"
    DEFAULT_TIMEOUT = 30

    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        api_key: str | None = None,
        provider: str | None = None,
        timeout: int = DEFAULT_TIMEOUT,
    ):
        self.base_url = base_url or os.environ.get("LLM_BASE_URL") or os.environ.get("OLLAMA_BASE_URL")
        self.model = model or os.environ.get("LLM_MODEL") or os.environ.get("OLLAMA_MODEL") or os.environ.get("OPENAI_MODEL")
        self.api_key = api_key or os.environ.get("LLM_API_KEY") or os.environ.get("OPENAI_API_KEY")
        self.provider = provider or os.environ.get("LLM_PROVIDER")
        self.timeout = timeout

        if not self.provider:
            if self.base_url and "ollama" in self.base_url.lower():
                self.provider = "ollama"
            elif self.api_key:
                self.provider = "openai"
            elif self.base_url:
                self.provider = "openai"
            else:
                self.provider = "ollama"

        if not self.base_url:
            self.base_url = self.DEFAULT_OLLAMA_URL if self.provider == "ollama" else self.DEFAULT_OPENAI_URL

        if not self.model:
            self.model = "qwen2.5:7b" if self.provider == "ollama" else "deepseek-chat"

    @property
    def configured(self) -> bool:
        if self.provider == "ollama":
            return bool(self.base_url and self.model)
        else:
            return bool(self.base_url and self.model and self.api_key)

    def chat(self, messages: list[dict], temperature: float = 0.1) -> str | None:
        """调用 LLM，返回纯文本回答，失败返回 None"""
        print(f"[LLM] ▶ 调用开始  provider={self.provider}  model={self.model}  url={self.base_url}")
        print("[LLM] ▶ Prompt:")
        for m in messages:
            role = m.get("role", "?")
            content = str(m.get("content", ""))
            print(f"  [{role}] {content}")
        start = time.time()
        try:
            if self.provider == "ollama":
                result = self._chat_ollama(messages, temperature)
            else:
                result = self._chat_openai(messages, temperature)
            elapsed = time.time() - start
            print(f"[LLM] ◀ 调用完成  耗时={elapsed:.2f}s  响应长度={len(result or '')}")
            if result:
                print(f"[LLM] ◀ Response:\n{result}")
            else:
                print("[LLM] ◀ Response: (空)")
            return result
        except Exception as e:
            elapsed = time.time() - start
            print(f"[LLM] ✖ 调用失败  耗时={elapsed:.2f}s  error={e}")
            return None

    def _chat_ollama(self, messages: list[dict], temperature: float) -> str | None:
        url = self.base_url.rstrip("/") + "/api/chat"
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": {"temperature": temperature},
        }
        resp = requests.post(url, json=payload, timeout=self.timeout)
        resp.raise_for_status()
        data = resp.json()
        return data.get("message", {}).get("content", "")

    def _chat_openai(self, messages: list[dict], temperature: float) -> str | None:
        url = self.base_url.rstrip("/") + "/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
        }
        resp = requests.post(url, json=payload, headers=headers, timeout=self.timeout)
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"]

    # ──────────────────────────────────────────────
    # 业务方法
    # ──────────────────────────────────────────────

    def nl_to_assert(
        self,
        text: str,
        endpoint_schema: dict | None = None,
    ) -> str | None:
        """
        自然语言 → pytest 断言代码。
        断言代码中的变量约定: resp (requests.Response), data (resp.json())
        endpoint_schema 用于提供接口上下文 (路径、方法、请求体、响应结构等)
        """
        if not self.configured:
            print("[LLM] nl_to_assert: LLM 未配置, 跳过")
            return None
        if not text.strip():
            return ""

        print(f"[LLM] nl_to_assert ▶ 输入: {text}")

        sys_prompt = (
            "你是一个 pytest 测试断言生成专家。"
            "用户会用自然语言描述对 HTTP 接口响应的断言要求，你需要生成有效的 Python assert 语句。\n\n"
            "变量约定:\n"
            "- resp: requests.Response 对象，可用 resp.status_code / resp.headers / resp.elapsed / resp.text\n"
            "- data: resp.json() 解析后的 dict/list\n\n"
            "规则:\n"
            "1. 只输出 assert 语句，每行一个，不要解释，不要 markdown 代码块标记\n"
            "2. 断言必须包含有意义的错误信息，用 f-string\n"
            "3. 字段访问用 data['field'] 或 data.get('field')，嵌套字段用 data['a']['b']\n"
            "4. 响应时间单位是秒，resp.elapsed.total_seconds()\n"
            "5. Content-Type 检查用 'application/json' in resp.headers.get('Content-Type', '')\n"
            "6. 如果用户输入是代码而不是自然语言，直接原样返回\n"
        )

        user_prompt_parts = [f"请把以下自然语言断言转成 pytest assert 语句，每行一个:\n\n{text}"]

        if endpoint_schema:
            ctx = self._format_endpoint_ctx(endpoint_schema)
            if ctx:
                user_prompt_parts.insert(0, f"【接口上下文】\n{ctx}\n")

        messages = [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": "\n".join(user_prompt_parts)},
        ]

        raw = self.chat(messages)
        if raw is None:
            print("[LLM] nl_to_assert ✖ LLM 返回 None")
            return None

        result = self._clean_assert_output(raw)
        print(f"[LLM] nl_to_assert ◀ 输出:\n{result}")
        return result

    def nl_to_payload(
        self,
        text: str,
        request_body_schema: dict | None = None,
    ) -> str | None:
        """
        自然语言 → JSON 请求体。
        request_body_schema 可提供字段名/类型/描述等约束。
        """
        if not self.configured:
            print("[LLM] nl_to_payload: LLM 未配置, 跳过")
            return None
        if not text.strip():
            return ""

        print(f"[LLM] nl_to_payload ▶ 输入: {text}")

        sys_prompt = (
            "你是一个 API 测试请求体生成专家。"
            "用户会用自然语言描述要发送的请求体内容，你需要生成合法的 JSON。\n\n"
            "规则:\n"
            "1. 只输出纯 JSON，不要 markdown 代码块标记，不要解释\n"
            "2. 字段名用双引号，字符串值用双引号\n"
            "3. 根据字段类型填合理的测试数据\n"
            "4. 如果自然语言里没有提到某些字段但 schema 有，填合理的默认值\n"
        )

        user_prompt_parts = [f"请生成以下自然语言描述对应的 JSON 请求体:\n\n{text}"]

        if request_body_schema:
            ctx = self._format_schema_ctx(request_body_schema)
            if ctx:
                user_prompt_parts.insert(0, f"【请求体结构】\n{ctx}\n")

        messages = [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": "\n".join(user_prompt_parts)},
        ]

        raw = self.chat(messages)
        if raw is None:
            print("[LLM] nl_to_payload ✖ LLM 返回 None")
            return None

        result = self._clean_json_output(raw)
        print(f"[LLM] nl_to_payload ◀ 输出:\n{result}")
        return result

    def _format_endpoint_ctx(self, ep: dict) -> str:
        parts = []
        if ep.get("method") and ep.get("path"):
            parts.append(f"{ep['method'].upper()} {ep['path']}")
        if ep.get("summary"):
            parts.append(f"描述: {ep['summary']}")

        params = ep.get("parameters") or []
        if params:
            ps = []
            for p in params:
                if isinstance(p, dict):
                    ps.append(f"  - {p.get('name')} ({p.get('in','')}, {p.get('type','any')})")
            if ps:
                parts.append("参数:\n" + "\n".join(ps))

        rb = ep.get("request_body")
        if rb:
            ct = rb.get("content_type", "application/json") if isinstance(rb, dict) else "application/json"
            props = []
            if isinstance(rb, dict):
                for prop, schema in (rb.get("properties") or {}).items():
                    stype = schema.get("type", "any") if isinstance(schema, dict) else "any"
                    desc = schema.get("description", "") if isinstance(schema, dict) else ""
                    props.append(f"  - {prop}: {stype}  {desc}".strip())
            if props:
                parts.append(f"请求体 ({ct}):\n" + "\n".join(props))

        responses = ep.get("responses") or ep.get("response_schema") or {}
        if responses:
            parts.append("响应结构:" + json.dumps(responses, ensure_ascii=False, indent=2))

        return "\n".join(parts) if parts else ""

    def _format_schema_ctx(self, schema: dict) -> str:
        if isinstance(schema, dict):
            return json.dumps(schema, ensure_ascii=False, indent=2)
        return str(schema)

    @staticmethod
    def _clean_assert_output(raw: str) -> str:
        text = raw.strip()
        text = re.sub(r"^```[a-zA-Z]*\n?", "", text)
        text = re.sub(r"\n?```\s*$", "", text)
        lines = text.split("\n")
        cleaned = []
        for line in lines:
            line = line.strip()
            if not line:
                continue
            if line.startswith("#") or line.startswith("//"):
                continue
            if "assert " in line or line.startswith("assert"):
                cleaned.append(line)
        return "\n".join(cleaned) if cleaned else text.strip()

    @staticmethod
    def _clean_json_output(raw: str) -> str:
        text = raw.strip()
        text = re.sub(r"^```(?:json)?\n?", "", text)
        text = re.sub(r"\n?```\s*$", "", text)
        try:
            obj = json.loads(text)
            return json.dumps(obj, ensure_ascii=False, indent=2)
        except json.JSONDecodeError:
            m = re.search(r"\{[\s\S]*\}|\[[\s\S]*\]", text)
            if m:
                try:
                    obj = json.loads(m.group(0))
                    return json.dumps(obj, ensure_ascii=False, indent=2)
                except json.JSONDecodeError:
                    pass
            return text

    def check_connection(self) -> tuple[bool, str]:
        """测试连通性, 返回 (ok, message)"""
        start = time.time()
        try:
            if self.provider == "ollama":
                url = self.base_url.rstrip("/") + "/api/tags"
                resp = requests.get(url, timeout=self.timeout)
                if resp.status_code == 200:
                    models = [m["name"] for m in resp.json().get("models", [])]
                    return True, f"Ollama 可用, 模型: {', '.join(models[:3])}"
                return False, f"HTTP {resp.status_code}"
            else:
                url = self.base_url.rstrip("/") + "/chat/completions"
                headers = {"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"}
                payload = {"model": self.model, "messages": [{"role": "user", "content": "hi"}], "max_tokens": 5}
                resp = requests.post(url, json=payload, headers=headers, timeout=self.timeout)
                if resp.status_code == 200:
                    return True, f"OpenAI 兼容接口可用 (model={self.model})"
                return False, f"HTTP {resp.status_code}: {resp.text[:200]}"
        except Exception as e:
            return False, str(e)
        finally:
            elapsed = time.time() - start
            if elapsed > 5:
                pass
