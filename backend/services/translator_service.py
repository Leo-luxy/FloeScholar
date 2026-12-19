"""上下文感知 + 术语表静默注入的句子级 JSON 对齐翻译引擎。"""

from __future__ import annotations

import json
import re
from typing import Any

from .llm_gateway import chat_completion

LANG_NAMES = {
    "zh": "简体中文",
    "en": "English",
    "ja": "日本語",
    "ko": "한국어",
    "de": "Deutsch",
    "fr": "Français",
    "es": "Español",
}


def strip_json_fence(raw: str) -> str:
    s = raw.strip()
    m = re.search(r"```(?:json)?\s*([\s\S]*?)```", s)
    if m:
        return m.group(1).strip()
    # 尝试截取最外层 {...}
    first = s.find("{")
    last = s.rfind("}")
    if first != -1 and last > first:
        return s[first : last + 1]
    return s


def parse_sentence_translation_json(raw_output: str, expected_items: list[dict[str, str]]) -> dict[str, str]:
    """容错解析模型返回的句子级翻译 JSON，保证键对齐与完整覆盖。"""
    cleaned = strip_json_fence(raw_output)
    result_map: dict[str, str] = {}
    try:
        parsed = json.loads(cleaned)
        items = parsed.get("translations") if isinstance(parsed, dict) else parsed
        if isinstance(items, dict):
            for k, v in items.items():
                if isinstance(v, str) and v.strip():
                    result_map[str(k)] = v.strip()
        elif isinstance(items, list):
            for idx, entry in enumerate(items):
                if isinstance(entry, dict):
                    sid = str(entry.get("sid") or entry.get("id") or "")
                    zh = str(entry.get("zh") or entry.get("translation") or entry.get("text") or "").strip()
                    if sid and zh:
                        result_map[sid] = zh
                    elif zh and idx < len(expected_items):
                        result_map[expected_items[idx]["sid"]] = zh
    except Exception:
        # 兜底正则提取 `"sid": "...", "zh": "..."`
        pairs = re.findall(r'"sid"\s*:\s*"([^"]+)"[\s\S]*?"zh"\s*:\s*"((?:\\.|[^"\\])*)"', cleaned)
        for sid, zh in pairs:
            try:
                result_map[sid] = bytes(zh, "utf-8").decode("unicode_escape").strip()
            except Exception:
                result_map[sid] = zh.strip()
    return result_map


async def extract_paper_glossary(cfg: dict[str, Any], title: str, abstract: str, target_lang: str = "zh") -> dict[str, str]:
    """静默提取论文核心专业术语表，用于全文翻译术语统一。"""
    if not title and not abstract:
        return {}
    lang_name = LANG_NAMES.get(target_lang, "简体中文")
    prompt = (
        f"你是一位资深学术文献翻译专家。请根据以下论文标题与摘要，提取 8-15 个最核心的专业术语及其规范的{lang_name}译法"
        "（对于 Transformer、Multi-Head Attention、LayerNorm、BLEU、Token 等行业惯用英文缩写或专有架构名可保留英文或中英并用）。\n"
        "请只输出严格 JSON 对象，格式为 {\"glossary\": {\"English Term\": \"译法\"}}。\n\n"
        f"Title: {title}\nAbstract: {abstract[:1600]}"
    )
    try:
        res = await chat_completion(
            cfg,
            [{"role": "user", "content": prompt}],
            task_type="translation",
            temperature=0.1,
            max_tokens=700,
            response_json=True,
        )
        data = json.loads(strip_json_fence(res["content"]))
        g = data.get("glossary") or data
        if isinstance(g, dict):
            return {str(k): str(v) for k, v in list(g.items())[:20] if isinstance(v, str)}
    except Exception:
        pass
    return {}


async def translate_sentence_batch(
    cfg: dict[str, Any],
    items: list[dict[str, str]],
    glossary: dict[str, str],
    prev_context: str = "",
    target_lang: str = "zh",
) -> dict[str, str]:
    """批量翻译一组句子（带上下文语境与术语表），返回 {sid: translated_text}。"""
    if not items:
        return {}
    lang_name = LANG_NAMES.get(target_lang, "简体中文")
    glossary_str = json.dumps(glossary, ensure_ascii=False) if glossary else "{}"
    input_json = json.dumps(items, ensure_ascii=False)

    sys_msg = (
        f"你是顶级的学术文献翻译引擎，擅长将英文学术论文准确、流畅、地道地翻译为{lang_name}。\n"
        "严格遵循以下规则：\n"
        "1. 必须逐句一一对应翻译输入的每一条 `sid`，绝不能合并、遗漏或跳过任何一条；\n"
        "2. 保留原文中的 LaTeX 公式（$...$）、数学符号（如 d_model, Q, K, V）、引用编号（如 [12]）、图表编号（如 Fig. 1 -> 图 1）；\n"
        "3. 严格遵守提供的术语表保持全文用词一致；\n"
        "4. 只输出严格合法的 JSON，格式为：{\"translations\": [{\"sid\": \"...\", \"zh\": \"...\"}]}，不要输出多余解释。"
    )
    user_msg = (
        f"术语表参考：{glossary_str}\n"
        f"前文语境（供理解代词指代，无需翻译）：{prev_context[-280:] if prev_context else '无'}\n\n"
        f"请翻译以下句子数组：\n{input_json}"
    )

    res = await chat_completion(
        cfg,
        [{"role": "system", "content": sys_msg}, {"role": "user", "content": user_msg}],
        task_type="translation",
        temperature=0.15,
        max_tokens=4096,
        response_json=True,
    )
    mapped = parse_sentence_translation_json(res["content"], items)

    # 第一轮容错补翻：对遗漏的 sid 做 JSON 重试
    missing = [it for it in items if not mapped.get(it["sid"])]
    if missing:
        retry_res = await chat_completion(
            cfg,
            [
                {"role": "system", "content": sys_msg},
                {"role": "user", "content": f"术语表：{glossary_str}\n请补全翻译以下全部遗漏句子，一条不漏：\n{json.dumps(missing, ensure_ascii=False)}"},
            ],
            task_type="translation",
            temperature=0.15,
            max_tokens=2400,
            response_json=True,
        )
        mapped.update(parse_sentence_translation_json(retry_res["content"], missing))

    # 第二轮逐句纯文本兜底：彻底避免思考截断或 JSON 异常导致的漏译句
    still_missing = [it for it in items if not mapped.get(it["sid"])]
    for it in still_missing:
        try:
            single_res = await chat_completion(
                cfg,
                [
                    {
                        "role": "system",
                        "content": f"将以下英文学术句子精准翻译为{lang_name}。保留公式、数学符号与引用编号，只输出纯中文译文正文，不要加引号或多余说明。",
                    },
                    {"role": "user", "content": f"术语参考：{glossary_str}\n\n原文：{it['en']}"},
                ],
                task_type="translation",
                temperature=0.1,
                max_tokens=900,
                response_json=False,
            )
            txt = (single_res.get("content") or "").strip().strip('"').strip("'")
            if txt:
                mapped[it["sid"]] = txt
        except Exception:
            pass

    return mapped


async def translate_table_cells(
    cfg: dict[str, Any],
    rows_en: list[list[str]],
    glossary: dict[str, str],
    target_lang: str = "zh",
) -> list[list[str]]:
    """逐格翻译纯文本表格，保留数值与专有名词结构。"""
    flat_items: list[dict[str, str]] = []
    coord_map: dict[str, tuple[int, int]] = {}
    for r_idx, row in enumerate(rows_en):
        for c_idx, cell in enumerate(row):
            val = cell.strip()
            # 纯数字/小数/符号无需浪费翻译请求
            if not val or re.fullmatch(r"[\d.,+\-%±×/()\[\]\s]+", val):
                continue
            sid = f"r{r_idx}_c{c_idx}"
            flat_items.append({"sid": sid, "en": val})
            coord_map[sid] = (r_idx, c_idx)

    rows_zh = [list(r) for r in rows_en]
    if not flat_items:
        return rows_zh

    for i in range(0, len(flat_items), 30):
        chunk = flat_items[i : i + 30]
        translated = await translate_sentence_batch(cfg, chunk, glossary, target_lang=target_lang)
        for sid, zh in translated.items():
            if sid in coord_map and zh:
                r_i, c_i = coord_map[sid]
                rows_zh[r_i][c_i] = zh
    return rows_zh
