"""统一 AI 模型网关：兼容官方供应商、中转网关、Anthropic 与本地 Ollama / LM Studio。"""

from __future__ import annotations

import json
import re
import uuid
from typing import Any, AsyncIterator

import httpx

from ..db import db_session, get_setting, utc_now_iso

# 每百万 Token 估算单价（USD: [input_per_1m, output_per_1m]）
MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "deepseek-chat": (0.27, 1.10),
    "deepseek-reasoner": (0.55, 2.19),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1": (2.00, 8.00),
    "gpt-4o": (2.50, 10.00),
    "claude-sonnet-4": (3.00, 15.00),
    "claude-3-5-haiku": (0.80, 4.00),
    "gemini-2.5-flash": (0.15, 0.60),
    "gemini-2.5-pro": (1.25, 10.00),
}


def estimate_cost_usd(model: str, prompt_tokens: int, completion_tokens: int, is_local: bool = False) -> float:
    if is_local:
        return 0.0
    m_low = model.lower()
    in_price, out_price = 0.50, 1.50
    for key, prices in MODEL_PRICING_PER_1M.items():
        if key in m_low:
            in_price, out_price = prices
            break
    return round((prompt_tokens * in_price + completion_tokens * out_price) / 1_000_000.0, 6)


def record_usage(provider: str, model: str, task_type: str, prompt_tokens: int, completion_tokens: int, is_local: bool = False) -> None:
    cost = estimate_cost_usd(model, prompt_tokens, completion_tokens, is_local=is_local)
    with db_session() as conn:
        conn.execute(
            "INSERT INTO usage_logs (id, provider, model, task_type, prompt_tokens, completion_tokens, estimated_cost_usd, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (str(uuid.uuid4()), provider, model, task_type, prompt_tokens, completion_tokens, cost, utc_now_iso()),
        )


def _build_httpx_kwargs(use_proxy: bool = False, timeout: float = 90.0) -> dict[str, Any]:
    net = get_setting("network", {}) or {}
    req_timeout = float(net.get("request_timeout_sec") or timeout)
    proxy_url = (net.get("http_proxy") or "").strip()
    kwargs: dict[str, Any] = {"timeout": req_timeout, "follow_redirects": True}
    if use_proxy and proxy_url:
        kwargs["proxy"] = proxy_url
    elif not net.get("use_system_proxy", True):
        kwargs["trust_env"] = False
    return kwargs


async def discover_local_models(timeout: float = 2.5) -> list[dict[str, Any]]:
    """探测本机运行的 Ollama (11434) 与 LM Studio (1234) 模型列表。"""
    found: list[dict[str, Any]] = []
    async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
        # 1. Ollama
        try:
            r = await client.get("http://127.0.0.1:11434/api/tags")
            if r.status_code == 200:
                models = [m.get("name") for m in r.json().get("models", []) if m.get("name")]
                found.append(
                    {
                        "id": "ollama-local",
                        "name": "Ollama (本地)",
                        "api_type": "openai",
                        "base_url": "http://127.0.0.1:11434/v1",
                        "api_key": "ollama",
                        "models": models,
                        "status": "online",
                    }
                )
        except Exception:
            pass

        # 2. LM Studio
        try:
            r = await client.get("http://127.0.0.1:1234/v1/models")
            if r.status_code == 200:
                models = [m.get("id") for m in r.json().get("data", []) if m.get("id")]
                found.append(
                    {
                        "id": "lmstudio-local",
                        "name": "LM Studio (本地)",
                        "api_type": "openai",
                        "base_url": "http://127.0.0.1:1234/v1",
                        "api_key": "lm-studio",
                        "models": models,
                        "status": "online",
                    }
                )
        except Exception:
            pass
    return found


def resolve_endpoint_config(
    task_type: str = "qa",
    provider_override: str | None = None,
    model_override: str | None = None,
) -> dict[str, Any] | None:
    """按任务类型（translation / qa / summary）或显式指定解析模型端点。"""
    routing = get_setting("model_routing", {}) or {}
    providers = get_setting("providers", []) or []
    gateways = get_setting("gateways", []) or []
    locals_cfg = get_setting("local_models", []) or []

    all_sources: list[dict[str, Any]] = []
    for p in providers:
        if p.get("api_key"):
            all_sources.append({**p, "is_local": False})
    for g in gateways:
        if g.get("base_url"):
            all_sources.append({**g, "api_type": "openai", "is_local": False})
    for lm in locals_cfg:
        if lm.get("base_url") and lm.get("models"):
            all_sources.append({**lm, "api_type": "openai", "api_key": lm.get("api_key") or "local", "is_local": True})

    if provider_override:
        for src in all_sources:
            if src["id"] == provider_override:
                model = model_override or (src.get("models") or [""])[0]
                if model:
                    return {**src, "model": model}

    if model_override:
        for src in all_sources:
            if model_override in (src.get("models") or []):
                return {**src, "model": model_override}

    pref_provider = routing.get(f"{task_type}_provider") or ""
    pref_model = routing.get(f"{task_type}_model") or ""

    if pref_provider:
        for src in all_sources:
            if src["id"] == pref_provider:
                model = pref_model or (src.get("models") or [""])[0]
                if model:
                    return {**src, "model": model}

    # 自动回退：优先有 API Key 的云端供应商，其次本地模型
    for src in all_sources:
        models = src.get("models") or []
        if models:
            return {**src, "model": models[0]}
    return None


async def resolve_endpoint_with_auto_local(
    task_type: str = "qa",
    provider_override: str | None = None,
    model_override: str | None = None,
) -> dict[str, Any] | None:
    cfg = resolve_endpoint_config(task_type, provider_override=provider_override, model_override=model_override)
    if cfg is not None:
        return cfg
    # 如果用户尚未手动点过“探测本地模型”，尝试自动探测运行中的 Ollama/LM Studio 兜底
    discovered = await discover_local_models(timeout=1.5)
    for item in discovered:
        models = item.get("models") or []
        if model_override and model_override in models:
            return {**item, "model": model_override, "is_local": True}
        chat_models = [m for m in models if "embed" not in m.lower()]
        pick = chat_models[0] if chat_models else (models[0] if models else "")
        if pick:
            return {**item, "model": pick, "is_local": True}
    return None


async def fetch_provider_models(
    api_type: str,
    base_url: str,
    api_key: str,
    use_proxy: bool = False,
) -> dict[str, Any]:
    """从官方供应商、中转网关或本地服务实时拉取可用模型列表。"""
    clean_url = base_url.rstrip("/")
    kwargs = _build_httpx_kwargs(use_proxy=use_proxy, timeout=15.0)
    if "127.0.0.1" in clean_url or "localhost" in clean_url:
        kwargs["trust_env"] = False

    try:
        async with httpx.AsyncClient(**kwargs) as client:
            if api_type == "anthropic":
                headers = {
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                }
                r = await client.get(f"{clean_url}/v1/models", headers=headers)
                if r.status_code == 200:
                    data = r.json().get("data") or []
                    models = [m.get("id") for m in data if m.get("id")]
                    return {"ok": True, "models": models, "message": f"成功获取 {len(models)} 个可用模型"}
                # Anthropic 部分端点/旧网关可能未开放 /v1/models，提供已知官方列表
                fallback = ["claude-sonnet-4-20250514", "claude-opus-4-20250514", "claude-3-5-haiku-latest"]
                return {"ok": True, "models": fallback, "message": "已加载 Anthropic 标准可用模型列表"}

            headers = {"Content-Type": "application/json"}
            if api_key:
                headers["Authorization"] = f"Bearer {api_key}"
            r = await client.get(f"{clean_url}/models", headers=headers)
            if r.status_code >= 400:
                return {"ok": False, "models": [], "message": f"获取模型失败 HTTP {r.status_code}: {r.text[:160]}"}
            raw_list = r.json().get("data") or r.json().get("models") or []
            skip_kw = ("whisper", "tts", "dall-e", "moderation", "embedding", "text-embedding")
            models: list[str] = []
            for m in raw_list:
                mid = m.get("id") or m.get("name") if isinstance(m, dict) else str(m)
                if mid and not any(k in mid.lower() for k in skip_kw):
                    models.append(mid)
            models = sorted(set(models))
            return {"ok": True, "models": models, "message": f"成功获取 {len(models)} 个可用模型"}
    except Exception as exc:
        return {"ok": False, "models": [], "message": f"拉取模型列表失败: {exc}"}


async def test_endpoint_connection(
    api_type: str,
    base_url: str,
    api_key: str,
    model: str = "",
    use_proxy: bool = False,
) -> dict[str, Any]:
    """一键测试官方供应商、中转网关或本地模型连通性。"""
    clean_url = base_url.rstrip("/")
    kwargs = _build_httpx_kwargs(use_proxy=use_proxy, timeout=15.0)
    try:
        async with httpx.AsyncClient(**kwargs) as client:
            if api_type == "anthropic":
                headers = {
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                }
                payload = {
                    "model": model or "claude-3-5-haiku-latest",
                    "max_tokens": 8,
                    "messages": [{"role": "user", "content": "hi"}],
                }
                r = await client.post(f"{clean_url}/v1/messages", headers=headers, json=payload)
                if r.status_code < 300:
                    return {"ok": True, "message": "Anthropic 连接测试成功"}
                return {"ok": False, "message": f"HTTP {r.status_code}: {r.text[:180]}"}
            else:
                headers = {"Content-Type": "application/json"}
                if api_key:
                    headers["Authorization"] = f"Bearer {api_key}"
                # 先探测 /models
                r_models = await client.get(f"{clean_url}/models", headers=headers)
                if r_models.status_code == 200:
                    data = r_models.json().get("data") or []
                    return {
                        "ok": True,
                        "message": f"连接成功，可用模型 {len(data)} 个",
                        "models": [m.get("id") for m in data[:20] if m.get("id")],
                    }
                # 若网关未开 /models，尝试发一个极小 chat completion
                payload = {
                    "model": model or "gpt-4o-mini",
                    "max_tokens": 4,
                    "messages": [{"role": "user", "content": "ping"}],
                }
                r_chat = await client.post(f"{clean_url}/chat/completions", headers=headers, json=payload)
                if r_chat.status_code < 300:
                    return {"ok": True, "message": "接口连通性验证通过"}
                return {"ok": False, "message": f"HTTP {r_chat.status_code}: {r_chat.text[:180]}"}
    except Exception as exc:
        return {"ok": False, "message": f"连接失败: {exc}"}


async def chat_completion(
    cfg: dict[str, Any],
    messages: list[dict[str, Any]],
    task_type: str = "qa",
    temperature: float = 0.2,
    max_tokens: int = 2048,
    response_json: bool = False,
) -> dict[str, Any]:
    """非流式统一模型调用，返回 content, reasoning, prompt_tokens, completion_tokens。"""
    clean_url = cfg["base_url"].rstrip("/")
    api_type = cfg.get("api_type", "openai")
    model = cfg["model"]
    api_key = cfg.get("api_key", "")
    is_local = bool(cfg.get("is_local"))
    kwargs = _build_httpx_kwargs(use_proxy=bool(cfg.get("use_proxy")), timeout=120.0)
    if is_local:
        kwargs["trust_env"] = False

    async with httpx.AsyncClient(**kwargs) as client:
        if api_type == "anthropic":
            system_text = "\n\n".join(m["content"] for m in messages if m["role"] == "system" and isinstance(m["content"], str))
            non_sys = [m for m in messages if m["role"] != "system"]
            headers = {
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            }
            payload: dict[str, Any] = {
                "model": model,
                "max_tokens": max_tokens,
                "temperature": temperature,
                "messages": non_sys,
            }
            if system_text:
                payload["system"] = system_text
            r = await client.post(f"{clean_url}/v1/messages", headers=headers, json=payload)
            r.raise_for_status()
            data = r.json()
            text_parts = [blk.get("text", "") for blk in data.get("content", []) if blk.get("type") == "text"]
            content = "\n".join(text_parts).strip()
            usage = data.get("usage") or {}
            pt = int(usage.get("input_tokens") or 0)
            ct = int(usage.get("output_tokens") or 0)
            record_usage(cfg.get("name", "Anthropic"), model, task_type, pt, ct, is_local=is_local)
            return {"content": content, "reasoning": "", "prompt_tokens": pt, "completion_tokens": ct}

        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        effective_max_tokens = max(max_tokens, 4096) if response_json else max_tokens

        async def _post_openai_chat(req_messages: list[dict[str, Any]], tok_budget: int, use_json_fmt: bool) -> dict[str, Any]:
            body: dict[str, Any] = {
                "model": model,
                "messages": req_messages,
                "temperature": temperature,
                "max_tokens": tok_budget,
            }
            if use_json_fmt:
                body["response_format"] = {"type": "json_object"}
            resp = await client.post(f"{clean_url}/chat/completions", headers=headers, json=body)
            if resp.status_code == 400 and (use_json_fmt or tok_budget > max_tokens):
                # 兼容不支持 response_format 或较严格 max_tokens 上限的网关/本地后端
                fallback_body = {
                    "model": model,
                    "messages": req_messages,
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                }
                resp = await client.post(f"{clean_url}/chat/completions", headers=headers, json=fallback_body)
            resp.raise_for_status()
            return resp.json()

        def _extract_choice_fields(data_obj: dict[str, Any]) -> tuple[str, str, str, int, int]:
            choice_obj = (data_obj.get("choices") or [{}])[0]
            msg_obj = choice_obj.get("message") or {}
            c_txt = (msg_obj.get("content") or "").strip()
            r_txt = (msg_obj.get("reasoning_content") or "").strip()
            think_m = re.findall(r"<think>([\s\S]*?)</think>", c_txt)
            if think_m:
                if not r_txt:
                    r_txt = "\n".join(t.strip() for t in think_m if t.strip())
                c_txt = re.sub(r"<think>[\s\S]*?</think>", "", c_txt).strip()
            f_reason = str(choice_obj.get("finish_reason") or "")
            u_obj = data_obj.get("usage") or {}
            p_tok = int(u_obj.get("prompt_tokens") or max(1, len(str(messages)) // 4))
            c_tok = int(u_obj.get("completion_tokens") or max(1, len(c_txt) // 4))
            return c_txt, r_txt, f_reason, p_tok, c_tok

        data = await _post_openai_chat(messages, effective_max_tokens, response_json)
        content, reasoning, finish_reason, pt, ct = _extract_choice_fields(data)
        record_usage(cfg.get("name", cfg.get("id", "AI")), model, task_type, pt, ct, is_local=is_local)

        # 若推理模型在思维链阶段耗尽输出额度导致正文为空，自动追加直出指令并扩大预算重试一次
        if not content and (reasoning or finish_reason == "length"):
            nudge = "请勿展开冗长推理过程，立即直接输出最终结果" + ("（仅输出合法 JSON 对象）。" if response_json else "。")
            retry_msgs = [dict(m) for m in messages]
            if retry_msgs and isinstance(retry_msgs[-1].get("content"), str):
                retry_msgs[-1]["content"] = f"{retry_msgs[-1]['content']}\n\n{nudge}"
            else:
                retry_msgs.append({"role": "user", "content": nudge})
            retry_budget = min(8192, max(6144, effective_max_tokens * 2))
            data2 = await _post_openai_chat(retry_msgs, retry_budget, response_json)
            c2, r2, _, pt2, ct2 = _extract_choice_fields(data2)
            record_usage(cfg.get("name", cfg.get("id", "AI")), model, task_type, pt2, ct2, is_local=is_local)
            if c2:
                content = c2
            if not reasoning and r2:
                reasoning = r2
            pt += pt2
            ct += ct2

        return {"content": content, "reasoning": reasoning, "prompt_tokens": pt, "completion_tokens": ct}


async def stream_chat_completion(
    cfg: dict[str, Any],
    messages: list[dict[str, Any]],
    task_type: str = "qa",
    temperature: float = 0.35,
    max_tokens: int = 2500,
) -> AsyncIterator[dict[str, Any]]:
    """流式模型调用生成器，输出 delta / reasoning / done 事件。"""
    clean_url = cfg["base_url"].rstrip("/")
    api_type = cfg.get("api_type", "openai")
    model = cfg["model"]
    api_key = cfg.get("api_key", "")
    is_local = bool(cfg.get("is_local"))
    kwargs = _build_httpx_kwargs(use_proxy=bool(cfg.get("use_proxy")), timeout=150.0)
    if is_local:
        kwargs["trust_env"] = False

    total_content = ""
    total_reasoning = ""
    prompt_tokens = max(1, sum(len(str(m.get("content", ""))) for m in messages) // 4)
    completion_tokens = 0

    async with httpx.AsyncClient(**kwargs) as client:
        if api_type == "anthropic":
            # Anthropic 简化回退到单次请求流式包装，确保稳定可用
            res = await chat_completion(cfg, messages, task_type=task_type, temperature=temperature, max_tokens=max_tokens)
            yield {"type": "delta", "text": res["content"]}
            yield {"type": "done", "prompt_tokens": res["prompt_tokens"], "completion_tokens": res["completion_tokens"]}
            return

        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
        }
        async with client.stream("POST", f"{clean_url}/chat/completions", headers=headers, json=payload) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if not line or not line.startswith("data:"):
                    continue
                data_str = line[5:].strip()
                if data_str == "[DONE]":
                    break
                try:
                    chunk = json.loads(data_str)
                except Exception:
                    continue
                usage = chunk.get("usage")
                if usage:
                    prompt_tokens = int(usage.get("prompt_tokens") or prompt_tokens)
                    completion_tokens = int(usage.get("completion_tokens") or completion_tokens)
                choices = chunk.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}
                r_txt = delta.get("reasoning_content") or ""
                if r_txt:
                    total_reasoning += r_txt
                    yield {"type": "reasoning", "text": r_txt}
                c_txt = delta.get("content") or ""
                if c_txt:
                    total_content += c_txt
                    yield {"type": "delta", "text": c_txt}

    if completion_tokens == 0:
        completion_tokens = max(1, (len(total_content) + len(total_reasoning)) // 4)
    record_usage(cfg.get("name", cfg.get("id", "AI")), model, task_type, prompt_tokens, completion_tokens, is_local=is_local)
    yield {"type": "done", "prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens}


def get_global_ai_rules_prefix() -> str:
    """获取用户全局 AI 规则并置顶格式化（最高优先级注入所有对话、快问与笔记生成）。"""
    raw = (get_setting("global_ai_rules", "") or "").strip()
    if not raw:
        return ""
    return f"【用户全局最高优先级规则（必须优先严格遵守）】\n{raw}\n\n"


_CTX_WINDOW_CACHE: dict[str, int] = {}


async def resolve_model_context_window(cfg: dict[str, Any] | None) -> int:
    """动态识别当前模型真实上下文长度（Ollama 查询 /api/show；云端按模型系列映射）。"""
    if not cfg:
        return 32_768
    model = str(cfg.get("model") or "").strip()
    base_url = str(cfg.get("base_url") or "").strip()
    cache_key = f"{base_url}::{model}"
    if cache_key in _CTX_WINDOW_CACHE:
        return _CTX_WINDOW_CACHE[cache_key]

    m_low = model.lower()
    # 1. 本地 Ollama 探测真实 context_length
    if "11434" in base_url or "ollama" in base_url.lower():
        ollama_root = base_url.rstrip("/").removesuffix("/v1")
        try:
            async with httpx.AsyncClient(timeout=1.6, trust_env=False) as client:
                r = await client.post(f"{ollama_root}/api/show", json={"model": model})
                if r.status_code == 200:
                    data = r.json()
                    model_info = data.get("model_info") or {}
                    for k, v in model_info.items():
                        if k.endswith("context_length") and isinstance(v, (int, float)) and v > 512:
                            ctx_len = int(v)
                            _CTX_WINDOW_CACHE[cache_key] = ctx_len
                            return ctx_len
                    params_txt = str(data.get("parameters") or "")
                    import re as _re
                    pm = _re.search(r"num_ctx\s+(\d+)", params_txt)
                    if pm:
                        ctx_len = int(pm.group(1))
                        _CTX_WINDOW_CACHE[cache_key] = ctx_len
                        return ctx_len
        except Exception:
            pass

    # 2. 主流模型家族上下文长度映射
    ctx_len = 32_768
    if "gemini-2" in m_low or "gemini-1.5" in m_low:
        ctx_len = 1_000_000
    elif "claude-" in m_low:
        ctx_len = 200_000
    elif "gpt-4.1" in m_low:
        ctx_len = 1_000_000
    elif any(k in m_low for k in ("gpt-4o", "o1", "o3", "o4", "deepseek")):
        ctx_len = 128_000
    elif any(k in m_low for k in ("qwen4", "qwen3", "qwen2.5")):
        ctx_len = 131_072
    elif "llama-3.1" in m_low or "llama-3.2" in m_low or "llama3.1" in m_low or "llama3.2" in m_low:
        ctx_len = 131_072

    _CTX_WINDOW_CACHE[cache_key] = ctx_len
    return ctx_len
