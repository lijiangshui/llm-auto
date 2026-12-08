import io
import json
import os
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path
from typing import Any

from flask import Flask, jsonify, render_template_string, request

from llm_client import LLMClient
from nl_to_assert import NL2AssertConverter
from openapi_parser import OpenAPIParser
from schema_to_payload import generate_payload_from_schema
from web_test_generator import WebTestGenerator

app = Flask(__name__)

DEFAULT_OPENAPI_URL = "http://127.0.0.1:18080/openapi.json"

_parser_cache: dict[str, OpenAPIParser] = {}
_current_source: str = ""
_nl_converter = NL2AssertConverter()
_llm = LLMClient()


def _get_llm_from_request(data: dict) -> LLMClient | None:
    """从请求中提取 LLM 配置, 若提供则构造新实例, 否则返回全局 _llm"""
    provider = data.get("llm_provider")
    base_url = data.get("llm_base_url")
    model = data.get("llm_model")
    api_key = data.get("llm_api_key")

    if provider or base_url or model or api_key:
        return LLMClient(
            provider=provider,
            base_url=base_url,
            model=model,
            api_key=api_key,
        )
    return _llm


HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>OpenAPI → pytest 测试生成器</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
         background: #0f172a; color: #e2e8f0; min-height: 100vh; padding: 20px; }
  .container { max-width: 1500px; margin: 0 auto; }
  h1 { font-size: 24px; margin-bottom: 20px; color: #38bdf8; }
  .card { background: #1e293b; border-radius: 12px; padding: 20px; margin-bottom: 20px;
          border: 1px solid #334155; }
  .card h2 { font-size: 16px; margin-bottom: 12px; color: #38bdf8; }
  .card h3 { font-size: 13px; color: #94a3b8; margin: 12px 0 6px; text-transform: uppercase; letter-spacing: 1px; }
  .row { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 20px; }
  @media (max-width: 1200px) { .row { grid-template-columns: 1fr 1fr; } }
  @media (max-width: 800px) { .row { grid-template-columns: 1fr; } }
  label { display: block; font-size: 13px; color: #94a3b8; margin-bottom: 6px; }
  input[type="text"], textarea, select {
    width: 100%; padding: 10px 12px; background: #0f172a; border: 1px solid #475569;
    border-radius: 6px; color: #e2e8f0; font-size: 14px; font-family: inherit;
  }
  textarea { min-height: 100px; font-family: 'Menlo', 'Consolas', monospace; resize: vertical; }
  textarea.nl-assert { min-height: 120px; }
  input[type="text"]:focus, textarea:focus, select:focus {
    outline: none; border-color: #38bdf8; box-shadow: 0 0 0 3px rgba(56,189,248,0.2);
  }
  .btn { padding: 10px 20px; border: none; border-radius: 6px; cursor: pointer;
         font-size: 14px; font-weight: 600; transition: all 0.2s; }
  .btn-primary { background: #38bdf8; color: #0f172a; }
  .btn-primary:hover { background: #0ea5e9; }
  .btn-success { background: #22c55e; color: #0f172a; }
  .btn-success:hover { background: #16a34a; }
  .btn-secondary { background: #475569; color: #e2e8f0; }
  .btn-secondary:hover { background: #64748b; }
  .btn-warn { background: #f59e0b; color: #0f172a; }
  .btn-warn:hover { background: #d97706; }
  .btn-sm { padding: 6px 12px; font-size: 12px; }
  .btn-group { display: flex; gap: 10px; margin-top: 15px; flex-wrap: wrap; }
  .btn-row { display: flex; gap: 6px; margin-bottom: 6px; flex-wrap: wrap; }
  .endpoint-list { max-height: 380px; overflow-y: auto; background: #0f172a;
                   border-radius: 6px; border: 1px solid #475569; }
  .endpoint-item { padding: 10px 14px; border-bottom: 1px solid #1e293b;
                   cursor: pointer; transition: background 0.15s; display: flex;
                   gap: 10px; align-items: center; font-size: 13px; }
  .endpoint-item:hover { background: #334155; }
  .endpoint-item.selected { background: #0369a1; }
  .method-badge { padding: 3px 8px; border-radius: 4px; font-size: 11px; font-weight: 700;
                  min-width: 55px; text-align: center; flex-shrink: 0; }
  .GET { background: #22c55e; color: #fff; }
  .POST { background: #3b82f6; color: #fff; }
  .PUT { background: #f59e0b; color: #fff; }
  .DELETE { background: #ef4444; color: #fff; }
  .PATCH { background: #a855f7; color: #fff; }
  .path-text { color: #e2e8f0; font-family: 'Menlo', 'Consolas', monospace; font-size: 12px; }
  .summary-text { color: #64748b; margin-left: auto; font-size: 11px; }
  pre { background: #020617; border-radius: 6px; padding: 15px; overflow-x: auto;
       font-family: 'Menlo', 'Consolas', monospace; font-size: 13px; line-height: 1.5;
       max-height: 500px; overflow-y: auto; border: 1px solid #334155; }
  pre.pass { border-left: 4px solid #22c55e; }
  pre.fail { border-left: 4px solid #ef4444; }
  .meta { font-size: 12px; color: #64748b; margin-bottom: 10px; }
  .test-result { padding: 10px; border-radius: 6px; margin-bottom: 10px;
                 font-size: 14px; font-weight: 600; }
  .test-result.pass { background: rgba(34,197,94,0.15); color: #22c55e; }
  .test-result.fail { background: rgba(239,68,68,0.15); color: #ef4444; }
  .loader { display: inline-block; width: 14px; height: 14px; border: 2px solid #38bdf8;
           border-top-color: transparent; border-radius: 50%; animation: spin 0.8s linear infinite;
           vertical-align: middle; margin-right: 6px; }
  @keyframes spin { to { transform: rotate(360deg); } }
  .search-box { margin-bottom: 10px; }
  .detail-panel { background: #0f172a; border: 1px solid #334155; border-radius: 8px;
                  padding: 12px; font-size: 12px; max-height: 380px; overflow-y: auto; }
  .detail-row { display: flex; gap: 8px; padding: 3px 0; border-bottom: 1px dashed #1e293b; }
  .detail-row:last-child { border-bottom: none; }
  .detail-k { color: #94a3b8; min-width: 70px; flex-shrink: 0; }
  .detail-v { color: #e2e8f0; font-family: 'Menlo', 'Consolas', monospace; word-break: break-all; }
  .tag { display: inline-block; padding: 2px 8px; border-radius: 10px; font-size: 11px;
         background: #334155; color: #e2e8f0; margin-right: 4px; }
  .tag.req { background: #dc2626; color: #fff; }
  .tag.opt { background: #64748b; color: #fff; }
  .rec-list { list-style: none; padding: 0; }
  .rec-list li { padding: 4px 8px; background: #0f172a; border-radius: 4px;
                 font-size: 12px; font-family: 'Menlo', 'Consolas', monospace;
                 margin-bottom: 4px; cursor: pointer; border: 1px solid transparent; }
  .rec-list li:hover { border-color: #38bdf8; background: #1e293b; }
  .hl { color: #38bdf8; font-weight: 600; }
  .kbd { background: #334155; padding: 1px 6px; border-radius: 4px; font-size: 11px;
         font-family: 'Menlo', 'Consolas', monospace; }
  .hint { font-size: 11px; color: #64748b; margin-top: 4px; }
</style>
</head>
<body>
<div class="container">
  <h1>🧪 OpenAPI → pytest 测试生成器 <span style="font-size:12px;color:#64748b;">(双击接口自动填充)</span></h1>

  <div class="card">
    <h2>Step 1: 加载 OpenAPI 规范</h2>
    <div style="display:flex; gap:10px;">
      <input type="text" id="openapiUrl" placeholder="OpenAPI JSON URL 或文件路径"
             value="{{ default_url }}" style="flex:1;">
      <button class="btn btn-primary" onclick="loadOpenAPI()">加载 🔄</button>
      <button class="btn btn-secondary" onclick="loadExample()" title="使用内置示例数据">📦 示例</button>
    </div>
    <div id="loadStatus" class="meta" style="margin-top:8px;"></div>
  </div>

  <div class="row">
    <div class="card">
      <h2>Step 2: 接口列表 <span class="hl" style="font-size:11px;">(双击快速填充)</span></h2>
      <input type="text" id="searchBox" class="search-box" placeholder="🔍 搜索接口路径或描述..."
             oninput="filterEndpoints()">
      <div id="endpointList" class="endpoint-list">
        <div style="padding:20px; text-align:center; color:#64748b;">
          请先加载 OpenAPI 规范
        </div>
      </div>
      <div class="hint">💡 <span class="kbd">单击</span> 选择 · <span class="kbd">双击</span> 自动填充详情 + 推荐断言</div>
    </div>

    <div class="card">
      <h2>Step 3: 端点详情</h2>
      <div id="endpointDetail" class="detail-panel">
        <div style="color:#64748b; text-align:center; padding:30px;">
          点击/双击左侧接口查看详情
        </div>
      </div>
      <h3>💡 推荐自然语言断言</h3>
      <ul id="recAssertions" class="rec-list">
        <li style="color:#64748b; font-family:inherit;">(双击接口后显示推荐断言, 点击即可添加)</li>
      </ul>
    </div>

    <div class="card">
      <h2>Step 4: 自定义输入 & 生成</h2>
      <div class="meta">
        已选择: <span id="selectedInfo" style="color:#38bdf8;">(请选择接口)</span>
      </div>

      <label>
        自定义请求 payload — <span class="hl">自然语言</span> 或 JSON <span class="hint">(留空则自动生成)</span>
      </label>
      <textarea id="customPayload" rows="4" placeholder='JSON 示例: {"name": "test", "price": 99}&#10;或自然语言: 创建一个名为 test_item 的商品, 价格 99.9, 描述 "a test"'></textarea>
      <div class="btn-row">
        <button class="btn btn-warn btn-sm" onclick="nlToPayload()">🌐 NL → JSON</button>
        <button class="btn btn-secondary btn-sm" onclick="document.getElementById('customPayload').value=''">🗑️ 清空</button>
      </div>

      <label>
        自定义断言 — <span class="hl">自然语言</span> / 代码 <span class="hint">(每行一个)</span>
      </label>
      <textarea id="customAssertions" class="nl-assert"
        placeholder="# 自然语言示例:&#10;状态码是 200&#10;响应时间小于 500ms&#10;data 字段存在&#10;username 字段是 string&#10;&#10;# 或直接写代码:&#10;assert resp.status_code == 200"></textarea>
      <div class="btn-row">
        <button class="btn btn-warn btn-sm" onclick="nlToCode()">🌐 NL → 代码</button>
        <button class="btn btn-secondary btn-sm" onclick="appendRecToAssertions()">➕ 添加推荐</button>
        <button class="btn btn-secondary btn-sm" onclick="document.getElementById('customAssertions').value=''">🗑️ 清空</button>
      </div>

      <div class="btn-group">
        <button class="btn btn-secondary" onclick="generateCode()">📝 生成代码</button>
        <button class="btn btn-success" onclick="generateAndRun()">🚀 生成并运行测试</button>
      </div>
    </div>
  </div>

  <div id="codeSection" class="card" style="display:none;">
    <h2>Step 5: 生成的 pytest 代码</h2>
    <pre id="generatedCode"></pre>
    <div class="btn-group">
      <button class="btn btn-secondary" onclick="copyCode()">📋 复制代码</button>
    </div>
  </div>

  <div id="resultSection" class="card" style="display:none;">
    <h2>Step 6: 测试运行结果</h2>
    <div id="testResult" class="test-result"></div>
    <pre id="testOutput" class=""></pre>
  </div>

  <div class="card" style="background:transparent;box-shadow:none;padding:0;">
    <details style="background:#1e293b;border-radius:8px;padding:14px 20px;">
      <summary style="cursor:pointer;font-weight:600;color:#38bdf8;list-style:none;">
        🤖 LLM 配置 <span id="llmStatusBadge" style="font-size:12px;margin-left:8px;">(检测中...)</span>
      </summary>
      <div style="margin-top:14px;display:grid;grid-template-columns:1fr 1fr;gap:10px 16px;">
        <div>
          <label style="font-size:12px;color:#94a3b8;">Provider</label>
          <select id="llmProvider" style="width:100%;padding:8px;background:#0f172a;border:1px solid #334155;border-radius:6px;color:#e2e8f0;">
            <option value="ollama">Ollama (本地)</option>
            <option value="openai">OpenAI 兼容 (DeepSeek/Volc/vLLM)</option>
          </select>
        </div>
        <div>
          <label style="font-size:12px;color:#94a3b8;">Base URL</label>
          <input id="llmBaseUrl" placeholder="http://localhost:11434" style="width:100%;padding:8px;background:#0f172a;border:1px solid #334155;border-radius:6px;color:#e2e8f0;">
        </div>
        <div>
          <label style="font-size:12px;color:#94a3b8;">Model</label>
          <input id="llmModel" placeholder="qwen2.5:7b" style="width:100%;padding:8px;background:#0f172a;border:1px solid #334155;border-radius:6px;color:#e2e8f0;">
        </div>
        <div>
          <label style="font-size:12px;color:#94a3b8;">API Key (仅 OpenAI 兼容需要)</label>
          <input id="llmApiKey" type="password" placeholder="sk-..." style="width:100%;padding:8px;background:#0f172a;border:1px solid #334155;border-radius:6px;color:#e2e8f0;">
        </div>
      </div>
      <div style="margin-top:12px;display:flex;gap:8px;align-items:center;">
        <button class="btn btn-secondary btn-sm" onclick="testLLMConnection()">🔌 测试连接</button>
        <span id="llmTestResult" style="font-size:12px;color:#94a3b8;"></span>
        <span style="margin-left:auto;font-size:11px;color:#64748b;">
          未配置时使用规则引擎 (nl_to_assert.py), 配置后调用 LLM 生成更高质量代码
        </span>
      </div>
    </details>
  </div>
</div>

<script>
let cachedEndpoints = [];
let selectedOperationId = null;
let currentEndpointDetail = null;

async function loadOpenAPI() {
  const url = document.getElementById('openapiUrl').value.trim();
  const statusEl = document.getElementById('loadStatus');
  statusEl.innerHTML = '<span class="loader"></span>加载中...';
  cachedEndpoints = [];
  selectedOperationId = null;
  currentEndpointDetail = null;

  try {
    const resp = await fetch('/api/load', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({source: url})
    });
    const data = await resp.json();
    if (data.error) {
      statusEl.innerHTML = `<span style="color:#ef4444;">❌ ${data.error}</span>`;
      return;
    }
    cachedEndpoints = data.endpoints;
    let statusHTML = `✅ <b>${data.title}</b> | 共 ${data.endpoints.length} 个端点 | base_url: <code>${data.base_url}</code>`;
    if (data.fallback) {
      statusHTML = `<span style="color:#f59e0b;">⚠️ ${data.fallback_reason}</span><br>` + statusHTML;
    }
    statusEl.innerHTML = statusHTML;
    renderEndpoints();
  } catch (e) {
    statusEl.innerHTML = `<span style="color:#ef4444;">❌ 请求失败: ${e.message}</span>`;
  }
}

async function loadExample() {
  const statusEl = document.getElementById('loadStatus');
  statusEl.innerHTML = '<span class="loader"></span>加载示例中...';
  cachedEndpoints = [];
  selectedOperationId = null;
  currentEndpointDetail = null;

  try {
    const resp = await fetch('/api/load', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({source: 'openapi_example.json', force_refresh: true})
    });
    const data = await resp.json();
    if (data.error) {
      statusEl.innerHTML = `<span style="color:#ef4444;">❌ ${data.error}</span>`;
      return;
    }
    document.getElementById('openapiUrl').value = data.source;
    cachedEndpoints = data.endpoints;
    statusEl.innerHTML = `📦 <b>${data.title}</b> (内置示例) | 共 ${data.endpoints.length} 个端点 | base_url: <code>${data.base_url}</code>`;
    renderEndpoints();
  } catch (e) {
    statusEl.innerHTML = `<span style="color:#ef4444;">❌ 请求失败: ${e.message}</span>`;
  }
}

function renderEndpoints() {
  const listEl = document.getElementById('endpointList');
  const q = document.getElementById('searchBox').value.toLowerCase();
  const filtered = cachedEndpoints.filter(ep =>
    !q || ep.path.toLowerCase().includes(q) || (ep.summary || '').toLowerCase().includes(q)
  );

  if (filtered.length === 0) {
    listEl.innerHTML = '<div style="padding:20px;text-align:center;color:#64748b;">无匹配接口</div>';
    return;
  }

  listEl.innerHTML = filtered.map(ep => `
    <div class="endpoint-item${ep.operation_id === selectedOperationId ? ' selected' : ''}"
         onclick="selectEndpoint('${ep.operation_id}', this)"
         ondblclick="openEndpoint('${ep.operation_id}')">
      <span class="method-badge ${ep.method}">${ep.method}</span>
      <span class="path-text">${ep.path}</span>
      <span class="summary-text">${ep.summary || ''}</span>
    </div>
  `).join('');
}

function filterEndpoints() { renderEndpoints(); }

function selectEndpoint(opId, el) {
  selectedOperationId = opId;
  document.querySelectorAll('.endpoint-item').forEach(i => i.classList.remove('selected'));
  if (el) el.classList.add('selected');
  const ep = cachedEndpoints.find(e => e.operation_id === opId);
  if (ep) {
    document.getElementById('selectedInfo').textContent =
      `${ep.method} ${ep.path} (${ep.summary || '无描述'})`;
  }
}

async function openEndpoint(opId) {
  selectEndpoint(opId);

  try {
    const resp = await fetch('/api/endpoint-details', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({operation_id: opId})
    });
    const data = await resp.json();
    if (data.error) return;

    currentEndpointDetail = data;
    renderEndpointDetail(data);

    // 双击自动填充 payload
    if (data.recommended_payload) {
      document.getElementById('customPayload').value = data.recommended_payload;
    }

    // 双击自动填充推荐断言 (NL 格式)
    if (data.recommended_assertions) {
      document.getElementById('customAssertions').value = data.recommended_assertions;
    }
  } catch (e) {
    console.error(e);
  }
}

function renderEndpointDetail(d) {
  const detailEl = document.getElementById('endpointDetail');
  let html = '';

  html += `<div class="detail-row"><div class="detail-k">方法</div><div class="detail-v"><span class="method-badge ${d.method}" style="display:inline-block;">${d.method}</span></div></div>`;
  html += `<div class="detail-row"><div class="detail-k">路径</div><div class="detail-v">${d.path}</div></div>`;
  html += `<div class="detail-row"><div class="detail-k">描述</div><div class="detail-v">${d.summary || '-'}</div></div>`;
  html += `<div class="detail-row"><div class="detail-k">ID</div><div class="detail-v" style="font-size:10px;">${d.operation_id}</div></div>`;

  if (d.parameters && d.parameters.length > 0) {
    html += `<h3 style="margin-top:10px;">📥 参数 (${d.parameters.length})</h3>`;
    const groups = { path: [], query: [], header: [], cookie: [] };
    d.parameters.forEach(p => {
      const group = p.in || 'query';
      if (groups[group]) groups[group].push(p);
    });
    const groupLabels = { path: '🛤️ 路径参数', query: '🔎 查询参数', header: '📋 请求头', cookie: '🍪 Cookie' };
    for (const [groupName, params] of Object.entries(groups)) {
      if (params.length === 0) continue;
      html += `<div style="margin-top:6px;"><b style="font-size:11px;color:#64748b;">${groupLabels[groupName]} (${params.length})</b></div>`;
      params.forEach(p => {
        const reqTag = p.required ? '<span class="tag req">必填</span>' : '<span class="tag opt">可选</span>';
        const schema = p.schema || {};
        const ptype = schema.type || 'string';
        const defaultVal = schema.example !== undefined ? schema.example
          : (schema.default !== undefined ? schema.default
          : (ptype === 'integer' ? 1
          : ptype === 'number' ? 1.0
          : ptype === 'boolean' ? true
          : `test_${p.name}`));
        const inputId = `param_${groupName}_${p.name}`;
        const inputLabel = groupName === 'path' ? '路径' : (groupName === 'query' ? '查询' : groupName);
        html += `<div class="detail-row" style="align-items:center;">
          <div class="detail-k">${p.name}</div>
          <div class="detail-v" style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
            ${reqTag} <span class="tag">${ptype}</span>
            <input type="text" id="${inputId}" data-param-in="${groupName}" data-param-name="${p.name}"
              value="${defaultVal}" style="flex:1;min-width:80px;padding:4px 8px;background:#1e293b;border:1px solid #334155;border-radius:4px;color:#e2e8f0;font-size:12px;"
              placeholder="${inputLabel}参数值">
            ${p.description ? `<span style="color:#64748b;font-size:11px;">${p.description}</span>` : ''}
          </div>
        </div>`;
      });
    }
  }

  if (d.request_body) {
    html += `<h3>📤 请求体</h3>`;
    html += `<div class="detail-row"><div class="detail-k">content</div><div class="detail-v">${d.request_body.content_type || 'application/json'}</div></div>`;
    const schema = d.request_body.schema || {};
    if (schema.properties) {
      for (const [prop, pschema] of Object.entries(schema.properties)) {
        html += `<div class="detail-row"><div class="detail-k">${prop}</div><div class="detail-v">${pschema.type || 'object'} ${pschema.description || ''}</div></div>`;
      }
    }
  }

  if (d.response_codes && d.response_codes.length > 0) {
    html += `<h3>📊 响应码</h3>`;
    d.response_codes.forEach(r => {
      const tagClass = r.code.startsWith('2') ? 'tag req' : 'tag opt';
      html += `<div class="detail-row"><div class="detail-k"><span class="tag ${tagClass}">${r.code}</span></div><div class="detail-v">${r.description || '-'}</div></div>`;
    });
  }

  detailEl.innerHTML = html;

  // 推荐断言列表
  const recEl = document.getElementById('recAssertions');
  if (d.suggested_assertions && d.suggested_assertions.length > 0) {
    recEl.innerHTML = d.suggested_assertions.map(s =>
      `<li onclick="addNLAssertion('${s.replace(/'/g, "\\'")}')">${s}</li>`
    ).join('');
  } else {
    recEl.innerHTML = '<li style="color:#64748b; font-family:inherit;">(无推荐断言)</li>';
  }
}

function addNLAssertion(text) {
  const ta = document.getElementById('customAssertions');
  ta.value = ta.value.trim() + '\\n' + text;
  ta.value = ta.value.trim();
  ta.focus();
  ta.setSelectionRange(ta.value.length, ta.value.length);
}

function appendRecToAssertions() {
  if (!currentEndpointDetail || !currentEndpointDetail.recommended_assertions) {
    alert('请先双击选择一个接口');
    return;
  }
  const ta = document.getElementById('customAssertions');
  if (ta.value.trim()) {
    ta.value = ta.value.trim() + '\\n' + currentEndpointDetail.recommended_assertions;
  } else {
    ta.value = currentEndpointDetail.recommended_assertions;
  }
}

async function nlToCode() {
  const ta = document.getElementById('customAssertions');
  const text = ta.value.trim();
  if (!text) { alert('请先输入自然语言或断言'); return; }

  const btn = event?.target;
  if (btn) { btn.disabled = true; btn.textContent = '⏳ 转换中...'; }

  try {
    const resp = await fetch('/api/nl-to-assert', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({text: text, operation_id: selectedOperationId, ...getLLMConfig()})
    });
    const data = await resp.json();
    if (data.code) {
      ta.value = data.code;
      const src = data.source === 'llm' ? '(LLM)' : '(规则)';
      if (data.source === 'rule') {
        console.log('NL→Assert 使用规则引擎, 配置 LLM 可获得更好效果');
      }
    }
  } catch (e) {
    alert('转换失败: ' + e.message);
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = '🌐 NL → 代码'; }
  }
}

async function nlToPayload() {
  const ta = document.getElementById('customPayload');
  const text = ta.value.trim();
  if (!text) { alert('请先输入自然语言或 JSON'); return; }

  const btn = event?.target;
  if (btn) { btn.disabled = true; btn.textContent = '⏳ 生成中...'; }

  try {
    const resp = await fetch('/api/nl-to-payload', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({text: text, operation_id: selectedOperationId, ...getLLMConfig()})
    });
    const data = await resp.json();
    if (data.payload) {
      ta.value = data.payload;
    } else if (data.warnings && data.warnings.length) {
      alert(data.warnings.join('\\n'));
    }
  } catch (e) {
    alert('生成失败: ' + e.message);
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = '🌐 NL → JSON'; }
  }
}

function collectParamsByIn(inValue) {
  const inputs = document.querySelectorAll(`input[data-param-in="${inValue}"]`);
  const result = {};
  inputs.forEach(inp => {
    const v = inp.value.trim();
    if (v !== '') {
      result[inp.dataset.paramName] = v;
    }
  });
  return result;
}

async function generateCode() {
  if (!selectedOperationId) { alert('请先选择一个接口'); return; }
  const assertions = document.getElementById('customAssertions').value;
  const payload = document.getElementById('customPayload').value;
  const pathParams = collectParamsByIn('path');
  const queryParams = collectParamsByIn('query');

  const body = {
    operation_id: selectedOperationId,
    custom_assertions: assertions,
    custom_payload: payload,
    path_params: pathParams,
    query_params: queryParams,
    ...getLLMConfig()
  };

  const resp = await fetch('/api/generate', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(body)
  });
  const data = await resp.json();
  document.getElementById('codeSection').style.display = 'block';
  document.getElementById('generatedCode').textContent = data.code || data.error;
}

async function generateAndRun() {
  if (!selectedOperationId) { alert('请先选择一个接口'); return; }
  const assertions = document.getElementById('customAssertions').value;
  const payload = document.getElementById('customPayload').value;
  const pathParams = collectParamsByIn('path');
  const queryParams = collectParamsByIn('query');

  const body = {
    operation_id: selectedOperationId,
    custom_assertions: assertions,
    custom_payload: payload,
    path_params: pathParams,
    query_params: queryParams,
    ...getLLMConfig()
  };

  const resp = await fetch('/api/run', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(body)
  });
  const data = await resp.json();

  document.getElementById('codeSection').style.display = 'block';
  document.getElementById('generatedCode').textContent = data.code || data.error;

  document.getElementById('resultSection').style.display = 'block';
  const resultEl = document.getElementById('testResult');
  const outputEl = document.getElementById('testOutput');

  if (data.error) {
    resultEl.className = 'test-result fail';
    resultEl.textContent = '❌ 执行出错';
    outputEl.className = 'fail';
    outputEl.textContent = data.error;
  } else {
    resultEl.className = 'test-result ' + (data.passed ? 'pass' : 'fail');
    resultEl.textContent = data.passed ? '✅ 测试通过！' : '❌ 测试失败';
    outputEl.className = data.passed ? 'pass' : 'fail';
    outputEl.textContent = data.output || '(无输出)';
  }
}

function copyCode() {
  const code = document.getElementById('generatedCode').textContent;
  navigator.clipboard.writeText(code).then(() => {
    alert('✅ 代码已复制到剪贴板');
  });
}

function getLLMConfig() {
  return {
    llm_provider: document.getElementById('llmProvider').value,
    llm_base_url: document.getElementById('llmBaseUrl').value.trim(),
    llm_model: document.getElementById('llmModel').value.trim(),
    llm_api_key: document.getElementById('llmApiKey').value.trim(),
  };
}

async function loadLLMStatus() {
  try {
    const resp = await fetch('/api/llm-status');
    const data = await resp.json();

    const badge = document.getElementById('llmStatusBadge');
    if (data.connection_ok) {
      badge.textContent = `✅ 就绪 (${data.model})`;
      badge.style.color = '#22c55e';
    } else if (data.configured) {
      badge.textContent = `⚠️ 已配置但不可用`;
      badge.style.color = '#f59e0b';
    } else {
      badge.textContent = `⚪ 未配置 (规则引擎)`;
      badge.style.color = '#64748b';
    }

    if (data.base_url) {
      document.getElementById('llmBaseUrl').value = data.base_url;
    }
    if (data.model) {
      document.getElementById('llmModel').value = data.model;
    }
    if (data.provider) {
      document.getElementById('llmProvider').value = data.provider;
    }
  } catch (e) {
    document.getElementById('llmStatusBadge').textContent = '❓ 检测失败';
  }
}

async function testLLMConnection() {
  const cfg = getLLMConfig();
  const resultEl = document.getElementById('llmTestResult');
  resultEl.textContent = '⏳ 测试中...';
  resultEl.style.color = '#94a3b8';

  try {
    const resp = await fetch('/api/llm-test', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(cfg)
    });
    const data = await resp.json();
    if (data.connection_ok) {
      resultEl.textContent = '✅ ' + data.connection_msg;
      resultEl.style.color = '#22c55e';
    } else {
      resultEl.textContent = '❌ ' + data.connection_msg;
      resultEl.style.color = '#ef4444';
    }
  } catch (e) {
    resultEl.textContent = '❌ ' + e.message;
    resultEl.style.color = '#ef4444';
  }
}

window.addEventListener('load', () => {
  loadOpenAPI();
  loadLLMStatus();
});
</script>
</body>
</html>
"""


def _get_parser(source: str) -> OpenAPIParser:
    if source not in _parser_cache:
        _parser_cache[source] = OpenAPIParser(source)
    return _parser_cache[source]


def _build_recommended_assertions(endpoint: dict) -> tuple[str, list[str]]:
    """基于 endpoint 生成推荐的自然语言断言列表 + 完整推荐文本"""
    recs: list[str] = []
    method = endpoint.get("method", "")
    path = endpoint.get("path", "")
    params = endpoint.get("parameters", [])
    responses = endpoint.get("responses", {})
    request_body = endpoint.get("request_body")

    success_codes = [c for c in responses.keys() if c.startswith("2")]

    recs.append("状态码是 200")
    recs.append("响应时间小于 1 秒")
    recs.append("响应头包含 json")

    if request_body:
        schema = request_body.get("schema", {})
        required = schema.get("required", [])
        for r in required[:3]:
            recs.append(f"request.body.{r} 字段存在")

    expected_code = success_codes[0] if success_codes else "200"
    resp_schema = responses.get(expected_code, {}).get("schema", {})

    if resp_schema:
        resp_type = resp_schema.get("type", "")
        if resp_type == "object":
            recs.append("data 是对象")
            props = resp_schema.get("properties", {})
            for pname, pschema in list(props.items())[:5]:
                ptype = pschema.get("type", "string")
                cn_type = {
                    "string": "string", "integer": "整数", "number": "数字",
                    "boolean": "布尔值", "array": "数组", "object": "对象",
                }.get(ptype, ptype)
                recs.append(f"data.{pname} 字段是 {cn_type}")
                if pname in resp_schema.get("required", []):
                    recs.append(f"data.{pname} 字段不为空")
        elif resp_type == "array":
            recs.append("data 是数组")

    return "\n".join(recs), recs


def _build_recommended_payload(endpoint: dict) -> str:
    """基于 endpoint 的 request_body schema 生成推荐 payload JSON"""
    rb = endpoint.get("request_body")
    if not rb:
        return ""
    try:
        return generate_payload_from_schema(rb)
    except Exception:
        return ""


def _coerce_param_value(raw: str, ptype: str) -> Any:
    """将前端传来的字符串值根据 schema type 转换成正确的 Python 类型"""
    if raw is None or raw == "":
        return None
    if ptype == "integer":
        try:
            return int(raw)
        except (ValueError, TypeError):
            return raw
    if ptype == "number":
        try:
            return float(raw)
        except (ValueError, TypeError):
            return raw
    if ptype == "boolean":
        return str(raw).lower() in ("true", "1", "yes")
    return raw


def _normalize_path_params(raw: dict[str, Any], endpoint: dict[str, Any]) -> dict[str, Any]:
    """根据 endpoint 的 parameter schema 把前端 path_params 转成正确类型"""
    if not raw:
        return {}
    path_params_schema = {
        p["name"]: p.get("schema", {}).get("type", "string")
        for p in endpoint.get("parameters", [])
        if p.get("in") == "path"
    }
    result = {}
    for name, val in raw.items():
        if val is None or val == "":
            continue
        result[name] = _coerce_param_value(str(val), path_params_schema.get(name, "string"))
    return result


def _normalize_query_params(raw: dict[str, Any], endpoint: dict[str, Any]) -> dict[str, Any]:
    """根据 endpoint 的 parameter schema 把前端 query_params 转成正确类型"""
    if not raw:
        return {}
    query_params_schema = {
        p["name"]: p.get("schema", {}).get("type", "string")
        for p in endpoint.get("parameters", [])
        if p.get("in") == "query"
    }
    result = {}
    for name, val in raw.items():
        if val is None or val == "":
            continue
        result[name] = _coerce_param_value(str(val), query_params_schema.get(name, "string"))
    return result


@app.route("/")
def index():
    return render_template_string(HTML_TEMPLATE, default_url=DEFAULT_OPENAPI_URL)


@app.route("/api/load", methods=["POST"])
def api_load():
    global _current_source
    data = request.get_json() or {}
    source = data.get("source", DEFAULT_OPENAPI_URL)
    force_refresh = data.get("force_refresh", False)

    if force_refresh and source in _parser_cache:
        del _parser_cache[source]

    try:
        parser = _get_parser(source)
        _current_source = source
        return _build_load_response(parser, source)
    except Exception as e:
        traceback.print_exc()
        example_path = str(Path(__file__).parent / "openapi_example.json")
        if Path(example_path).exists() and source != example_path:
            try:
                parser = OpenAPIParser(example_path)
                _current_source = example_path
                return _build_load_response(
                    parser, example_path,
                    fallback=True,
                    fallback_reason=f"原始地址 {source} 不可达，已回退到内置示例数据",
                )
            except Exception:
                pass
        return jsonify({"error": str(e)}), 500


def _build_load_response(
    parser: OpenAPIParser,
    source: str,
    fallback: bool = False,
    fallback_reason: str = "",
) -> "flask.Response":
    endpoints = parser.get_all_endpoints()
    simple_eps = [
        {
            "operation_id": ep["operation_id"],
            "method": ep["method"],
            "path": ep["path"],
            "summary": ep["summary"],
        }
        for ep in endpoints
    ]
    result = {
        "title": parser.title,
        "base_url": parser.base_url,
        "endpoints": simple_eps,
        "source": source,
    }
    if fallback:
        result["fallback"] = True
        result["fallback_reason"] = fallback_reason
    return jsonify(result)


@app.route("/api/endpoint-details", methods=["POST"])
def api_endpoint_details():
    data = request.get_json() or {}
    op_id = data.get("operation_id", "")
    try:
        parser = _get_parser(_current_source or DEFAULT_OPENAPI_URL)
        endpoint = parser.get_endpoint_by_id(op_id)
        if not endpoint:
            return jsonify({"error": f"找不到 operationId={op_id} 的接口"}), 404

        rec_assertions, suggested_assertions = _build_recommended_assertions(endpoint)
        rec_payload = _build_recommended_payload(endpoint)

        response_codes = []
        for code, info in endpoint.get("responses", {}).items():
            response_codes.append({
                "code": code,
                "description": info.get("description", ""),
            })

        req_body = endpoint.get("request_body")
        rb_serialized = None
        if req_body:
            rb_serialized = {
                "content_type": req_body.get("content_type", "application/json"),
                "schema": req_body.get("schema", {}),
            }

        return jsonify({
            "operation_id": endpoint["operation_id"],
            "method": endpoint["method"],
            "path": endpoint["path"],
            "summary": endpoint["summary"],
            "parameters": [
                {
                    "name": p["name"],
                    "in": p["in"],
                    "required": p.get("required", False),
                    "description": p.get("description", ""),
                    "schema": p.get("schema", {}),
                }
                for p in endpoint.get("parameters", [])
            ],
            "request_body": rb_serialized,
            "response_codes": response_codes,
            "recommended_assertions": rec_assertions,
            "suggested_assertions": suggested_assertions,
            "recommended_payload": rec_payload,
        })
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500


@app.route("/api/nl-to-assert", methods=["POST"])
def api_nl_to_assert():
    data = request.get_json() or {}
    text = data.get("text", "")
    op_id = data.get("operation_id", "")

    if not text.strip():
        return jsonify({"code": "", "warnings": ["输入为空"]})

    endpoint = None
    if op_id:
        try:
            parser = _get_parser(_current_source or DEFAULT_OPENAPI_URL)
            endpoint = parser.get_endpoint_by_id(op_id)
        except Exception:
            pass

    llm = _get_llm_from_request(data)
    llm_code = None
    llm_used = False
    if llm and llm.configured:
        llm_code = llm.nl_to_assert(text, endpoint_schema=endpoint)
        if llm_code:
            llm_used = True

    if llm_used and llm_code:
        return jsonify({"code": llm_code, "source": "llm"})

    try:
        code = _nl_converter.convert(text, endpoint=endpoint)
        return jsonify({"code": code, "source": "rule"})
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": str(e), "code": text}), 500


@app.route("/api/nl-to-payload", methods=["POST"])
def api_nl_to_payload():
    data = request.get_json() or {}
    text = data.get("text", "")
    op_id = data.get("operation_id", "")

    if not text.strip():
        return jsonify({"payload": "", "warnings": ["输入为空"]})

    endpoint = None
    request_body_schema = None
    if op_id:
        try:
            parser = _get_parser(_current_source or DEFAULT_OPENAPI_URL)
            endpoint = parser.get_endpoint_by_id(op_id)
            rb = endpoint.get("request_body") if endpoint else None
            if rb:
                schema = rb.get("schema", rb) if isinstance(rb, dict) else {}
                request_body_schema = schema
        except Exception:
            pass

    llm = _get_llm_from_request(data)
    if llm and llm.configured:
        payload = llm.nl_to_payload(
            text, request_body_schema=request_body_schema
        )
        if payload:
            return jsonify({"payload": payload, "source": "llm"})

    if endpoint and endpoint.get("request_body"):
        try:
            payload = generate_payload_from_schema(endpoint["request_body"])
            if payload and payload != "{}":
                warnings = ["LLM 不可用，已从 OpenAPI schema 自动生成示例 payload"]
                return jsonify({"payload": payload, "source": "schema", "warnings": warnings})
        except Exception:
            pass

    if request_body_schema:
        try:
            payload = generate_payload_from_schema(request_body_schema)
            if payload and payload != "{}":
                warnings = ["LLM 不可用，已从 OpenAPI schema 自动生成示例 payload"]
                return jsonify({"payload": payload, "source": "schema", "warnings": warnings})
        except Exception:
            pass

    return jsonify({
        "payload": "",
        "source": "fallback",
        "warnings": ["LLM 未配置且无可用 schema，无法生成 payload"],
    })


@app.route("/api/llm-status", methods=["GET"])
def api_llm_status():
    llm = _llm
    ok, msg = llm.check_connection() if llm.configured else (False, "未配置")
    return jsonify({
        "configured": llm.configured,
        "provider": llm.provider,
        "base_url": llm.base_url,
        "model": llm.model,
        "has_api_key": bool(llm.api_key),
        "connection_ok": ok,
        "connection_msg": msg,
    })


@app.route("/api/llm-test", methods=["POST"])
def api_llm_test():
    data = request.get_json() or {}
    llm = _get_llm_from_request(data)
    ok, msg = llm.check_connection()
    return jsonify({
        "configured": llm.configured,
        "provider": llm.provider,
        "base_url": llm.base_url,
        "model": llm.model,
        "connection_ok": ok,
        "connection_msg": msg,
    })


def _try_preprocess_payload(payload: str, endpoint: dict | None, llm: LLMClient) -> str:
    """如果 payload 非空但不是合法 JSON, 先尝试 LLM, 失败则从 schema 自动生成示例"""
    if not payload or not payload.strip():
        return payload

    try:
        json.loads(payload)
        return payload
    except json.JSONDecodeError:
        pass

    rb = endpoint.get("request_body") if endpoint else None
    schema = rb.get("schema", rb) if isinstance(rb, dict) and rb else None

    if llm and llm.configured:
        result = llm.nl_to_payload(payload, request_body_schema=schema)
        if result:
            return result

    if rb:
        try:
            result = generate_payload_from_schema(rb)
            if result and result != "{}":
                return result
        except Exception:
            pass

    return payload


def _convert_assertions_with_llm(text: str, endpoint: dict | None, llm: LLMClient) -> str:
    """先 LLM, 失败 fallback 规则"""
    if not text or not text.strip():
        return ""

    if llm and llm.configured:
        llm_code = llm.nl_to_assert(text, endpoint_schema=endpoint)
        if llm_code:
            return llm_code

    return _nl_converter.convert(text, endpoint=endpoint)


@app.route("/api/generate", methods=["POST"])
def api_generate():
    data = request.get_json() or {}
    op_id = data.get("operation_id", "")
    assertions = data.get("custom_assertions", "")
    payload = data.get("custom_payload", "")
    path_params = data.get("path_params", {})
    query_params = data.get("query_params", {})

    try:
        parser = _get_parser(_current_source or DEFAULT_OPENAPI_URL)
        endpoint = parser.get_endpoint_by_id(op_id)
        if not endpoint:
            return jsonify({"error": f"找不到 operationId={op_id} 的接口"}), 404

        llm = _get_llm_from_request(data)
        converted_assertions = _convert_assertions_with_llm(assertions, endpoint, llm)
        processed_payload = _try_preprocess_payload(payload, endpoint, llm)
        path_params_normalized = _normalize_path_params(path_params, endpoint)
        query_params_normalized = _normalize_query_params(query_params, endpoint)

        gen = WebTestGenerator(
            parser=parser,
            endpoint=endpoint,
            custom_assertions=converted_assertions,
            custom_payload=processed_payload,
            custom_path_params=path_params_normalized,
            custom_query_params=query_params_normalized,
        )
        code = gen.generate()
        return jsonify({"code": code, "endpoint": endpoint})
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500


@app.route("/api/run", methods=["POST"])
def api_run():
    data = request.get_json() or {}
    op_id = data.get("operation_id", "")
    assertions = data.get("custom_assertions", "")
    payload = data.get("custom_payload", "")
    path_params = data.get("path_params", {})
    query_params = data.get("query_params", {})

    try:
        parser = _get_parser(_current_source or DEFAULT_OPENAPI_URL)
        endpoint = parser.get_endpoint_by_id(op_id)
        if not endpoint:
            return jsonify({"error": f"找不到 operationId={op_id} 的接口"}), 404

        llm = _get_llm_from_request(data)
        converted_assertions = _convert_assertions_with_llm(assertions, endpoint, llm)
        processed_payload = _try_preprocess_payload(payload, endpoint, llm)
        path_params_normalized = _normalize_path_params(path_params, endpoint)
        query_params_normalized = _normalize_query_params(query_params, endpoint)

        gen = WebTestGenerator(
            parser=parser,
            endpoint=endpoint,
            custom_assertions=converted_assertions,
            custom_payload=processed_payload,
            custom_path_params=path_params_normalized,
            custom_query_params=query_params_normalized,
        )
        code = gen.generate()

        with tempfile.TemporaryDirectory() as tmpdir:
            test_file = Path(tmpdir) / "test_generated.py"
            test_file.write_text(code, encoding="utf-8")

            result = subprocess.run(
                [sys.executable, "-m", "pytest", str(test_file), "-v", "--tb=short"],
                capture_output=True,
                text=True,
                timeout=60,
            )

            output = result.stdout + result.stderr
            passed = result.returncode == 0

            return jsonify(
                {
                    "code": code,
                    "passed": passed,
                    "output": output[-5000:],
                    "returncode": result.returncode,
                }
            )
    except subprocess.TimeoutExpired:
        return jsonify({"error": "测试执行超时 (60s)", "code": code})
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": str(e), "code": code}), 500

if __name__ == "__main__":
    debug_mode = os.environ.get("DEBUG", "0") == "1"
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=debug_mode)
