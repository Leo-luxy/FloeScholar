"""设置、模型供应商配置、本地模型探测、连接测试与用量费用统计路由。"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException

from ..config import get_data_dir
from ..db import DEFAULT_SETTINGS, db_session, get_setting, set_setting
from ..models import GatewayCreate, LocalModelCreate, SettingsUpdateRequest, TestConnectionRequest
from ..services.llm_gateway import discover_local_models, fetch_provider_models, test_endpoint_connection

router = APIRouter(prefix="/api", tags=["settings"])


def _mask_key(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 8:
        return "*" * len(key)
    return f"{key[:4]}••••{key[-4:]}"


@router.get("/settings")
async def get_all_settings() -> dict[str, Any]:
    providers = get_setting("providers", []) or []
    masked_providers = [
        {
            **p,
            "configured": bool(p.get("api_key")),
            "api_key_masked": _mask_key(p.get("api_key", "")),
            "api_key": "",  # 不向下发完整明文密钥
        }
        for p in providers
    ]
    gateways = get_setting("gateways", []) or []
    masked_gateways = [
        {
            **g,
            "configured": bool(g.get("api_key")),
            "api_key_masked": _mask_key(g.get("api_key", "")),
            "api_key": "",
        }
        for g in gateways
    ]
    local_models = get_setting("local_models", []) or []

    # 汇总用量统计（仅统计 Token，不展示预估费用）
    with db_session() as conn:
        usage_rows = conn.execute(
            """
            SELECT provider, model, task_type,
                   SUM(prompt_tokens) AS pt,
                   SUM(completion_tokens) AS ct,
                   COUNT(*) AS calls
            FROM usage_logs
            GROUP BY provider, model, task_type
            ORDER BY (SUM(prompt_tokens) + SUM(completion_tokens)) DESC, calls DESC
            """
        ).fetchall()
        total_row = conn.execute(
            "SELECT COALESCE(SUM(prompt_tokens),0) AS pt, COALESCE(SUM(completion_tokens),0) AS ct FROM usage_logs"
        ).fetchone()

    pt_sum = int(total_row["pt"])
    ct_sum = int(total_row["ct"])
    raw_general = get_setting("general", {}) or {}
    merged_general = {**DEFAULT_SETTINGS["general"], **(raw_general if isinstance(raw_general, dict) else {})}
    return {
        "general": merged_general,
        "personas": get_setting("personas", []),
        "global_ai_rules": get_setting("global_ai_rules", ""),
        "model_routing": get_setting("model_routing", {}),
        "providers": masked_providers,
        "gateways": masked_gateways,
        "local_models": local_models,
        "network": get_setting("network", {}),
        "data_dir": str(get_data_dir()),
        "usage": {
            "total_prompt_tokens": pt_sum,
            "total_completion_tokens": ct_sum,
            "total_tokens": pt_sum + ct_sum,
            "breakdown": [dict(r) for r in usage_rows],
        },
    }


@router.put("/settings/{section}")
def update_settings_section(section: str, payload: SettingsUpdateRequest) -> dict[str, Any]:
    allowed = {"general", "personas", "global_ai_rules", "model_routing", "network"}
    if section not in allowed:
        raise HTTPException(status_code=400, detail="不支持直接更新该设置分区")
    set_setting(section, payload.value)
    return {"ok": True, "section": section, "value": payload.value}


@router.put("/settings/providers/{provider_id}")
def update_provider_config(provider_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    providers = get_setting("providers", []) or []
    found = False
    for p in providers:
        if p["id"] == provider_id:
            if "api_key" in payload:
                p["api_key"] = str(payload["api_key"]).strip()
            if "base_url" in payload and str(payload["base_url"]).strip():
                p["base_url"] = str(payload["base_url"]).strip()
            if "models" in payload and isinstance(payload["models"], list):
                p["models"] = payload["models"]
            found = True
            break
    if not found:
        raise HTTPException(status_code=404, detail="未找到该供应商")
    set_setting("providers", providers)
    return {"ok": True}


@router.post("/settings/gateways")
def add_or_update_gateway(payload: GatewayCreate) -> dict[str, Any]:
    gateways = get_setting("gateways", []) or []
    gid = payload.id or f"gw_{uuid.uuid4().hex[:8]}"
    entry = {
        "id": gid,
        "name": payload.name.strip(),
        "api_type": "openai",
        "base_url": payload.base_url.strip(),
        "api_key": payload.api_key.strip(),
        "models": [m.strip() for m in payload.models if m.strip()],
        "use_proxy": payload.use_proxy,
    }
    replaced = False
    for i, g in enumerate(gateways):
        if g["id"] == gid:
            if not entry["api_key"]:
                entry["api_key"] = g.get("api_key", "")
            gateways[i] = entry
            replaced = True
            break
    if not replaced:
        gateways.append(entry)
    set_setting("gateways", gateways)
    return {"ok": True, "id": gid}


@router.delete("/settings/gateways/{gateway_id}")
def delete_gateway(gateway_id: str) -> dict[str, Any]:
    gateways = [g for g in (get_setting("gateways", []) or []) if g["id"] != gateway_id]
    set_setting("gateways", gateways)
    return {"ok": True}


@router.post("/settings/local-models")
def add_local_model(payload: LocalModelCreate) -> dict[str, Any]:
    locals_cfg = get_setting("local_models", []) or []
    lid = payload.id or f"local_{uuid.uuid4().hex[:8]}"
    entry = {
        "id": lid,
        "name": payload.name.strip(),
        "api_type": "openai",
        "base_url": payload.base_url.strip(),
        "api_key": "local",
        "models": [m.strip() for m in payload.models if m.strip()],
        "status": "configured",
    }
    locals_cfg = [x for x in locals_cfg if x["id"] != lid]
    locals_cfg.append(entry)
    set_setting("local_models", locals_cfg)
    return {"ok": True, "id": lid}


@router.delete("/settings/local-models/{local_id}")
def delete_local_model(local_id: str) -> dict[str, Any]:
    locals_cfg = [x for x in (get_setting("local_models", []) or []) if x["id"] != local_id]
    set_setting("local_models", locals_cfg)
    return {"ok": True}


@router.post("/settings/detect-local")
async def detect_local() -> dict[str, Any]:
    """一键探测本机运行的 Ollama / LM Studio 并自动更新可用列表。"""
    detected = await discover_local_models()
    existing = get_setting("local_models", []) or []
    detected_ids = {d["id"] for d in detected}
    kept = [x for x in existing if x["id"] not in detected_ids]
    merged = detected + kept
    set_setting("local_models", merged)
    return {"ok": True, "detected": detected, "local_models": merged}


@router.post("/settings/test-connection")
async def test_connection(payload: TestConnectionRequest) -> dict[str, Any]:
    api_key = payload.api_key.strip()
    if not api_key and payload.provider_id:
        for src in (get_setting("providers", []) or []) + (get_setting("gateways", []) or []):
            if src["id"] == payload.provider_id:
                api_key = src.get("api_key", "")
                break
    return await test_endpoint_connection(
        api_type=payload.api_type,
        base_url=payload.base_url,
        api_key=api_key,
        model=payload.model,
        use_proxy=payload.use_proxy,
    )


@router.post("/settings/fetch-models")
async def fetch_models_endpoint(payload: TestConnectionRequest) -> dict[str, Any]:
    api_key = payload.api_key.strip()
    if not api_key and payload.provider_id:
        for src in (get_setting("providers", []) or []) + (get_setting("gateways", []) or []):
            if src["id"] == payload.provider_id:
                api_key = src.get("api_key", "")
                break
    return await fetch_provider_models(
        api_type=payload.api_type,
        base_url=payload.base_url,
        api_key=api_key,
        use_proxy=payload.use_proxy,
    )


@router.delete("/settings/usage")
def clear_usage_logs() -> dict[str, Any]:
    with db_session() as conn:
        conn.execute("DELETE FROM usage_logs")
    return {"ok": True}
