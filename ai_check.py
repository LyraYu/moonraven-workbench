"""AI 先看一遍：出图前查提示词，出图后看图。两样都只给意见，最后由人定。

  check_prompt(task, locks) -> {"ok", "risks": [{"word", "why"}], "rewrite", "cost", "model"}
  review_image(task, image_path) -> {"match", "notes", "checks": [{"item", "ok"}], "cost", "model"}

用 Gemini 的文字/看图模型（默认 gemini-3.5-flash-lite，可用环境变量 WB_CHECK_MODEL 换），
要求它按固定格式（JSON）回答，所以结果能直接显示在审核页上。
花费按 Google 返回的 token 数和价目表算，是估算；实际以 Google 账单为准。
"""
import base64
import json
import os
import pathlib

import generators

MODEL = os.environ.get("WB_CHECK_MODEL", "gemini-3.5-flash-lite")
# 每百万 token 的美元价（输入, 输出，输出含思考的 token）。价目表里没有的模型按 3.5 flash-lite 的价估。
PRICES = {"gemini-3.5-flash-lite": (0.30, 2.50), "gemini-2.5-flash": (0.30, 2.50)}
MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}

PROMPT_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "ok": {"type": "BOOLEAN"},
        "risks": {"type": "ARRAY", "items": {
            "type": "OBJECT",
            "properties": {"word": {"type": "STRING"}, "why": {"type": "STRING"}},
            "required": ["word", "why"]}},
        "rewrite": {"type": "STRING"},
    },
    "required": ["ok", "risks", "rewrite"],
}
REVIEW_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "match": {"type": "BOOLEAN"},
        "notes": {"type": "STRING"},
        "checks": {"type": "ARRAY", "items": {
            "type": "OBJECT",
            "properties": {"item": {"type": "STRING"}, "ok": {"type": "BOOLEAN"}},
            "required": ["item", "ok"]}},
    },
    "required": ["match", "notes", "checks"],
}

PROMPT_RULES = """你是出图前的检查员。下面是一条要交给图像模型的提示词，分成两部分：
【固定部分】是项目画风和角色锁定词，不要改；【这一条】是这次要画的内容。
只检查【这一条】，找出图像模型容易画错或拒绝的地方：
1. 名字有歧义、冷门或古代的物件（模型可能画成别的东西），说明它可能被画成什么；
2. 可能触发拒绝的词；
3. 和【固定部分】矛盾的描述；
4. 太含糊、模型只能乱猜的位置、数量、动作。
没有问题就 ok=true、risks 为空、rewrite 为空字符串。
有问题就把【这一条】改写成更不容易画错的说法，放进 rewrite。改写的规矩：
- 作者要的东西一样都不能少：具体的物件、数量、位置、动作都要保留，不能换成更笼统的说法，也不能删掉；
- 冷门物件保留原名，在后面补上画得出来的外形特征（形状、长短、材质、怎么拿），让模型不会画成别的东西；
- 数量和位置写得更清楚（比如"并排挂着三盏"），而不是去掉；
- 用和原文一样的语言，不加原文没有的新元素，不要把【固定部分】抄进来。
why 用一句中文说清楚风险。"""

REVIEW_RULES = """你是出图后的初审。对照提示词看这张图，逐项检查它有没有画对：主体、关键物件、动作、构图和比例、画风。
"比例"要看物件之间的大小合不合常理（比如一把刀不该比门还高、人不该比房子大），不合理就算没对上。
如果另外给了角色基准图，再检查角色的外形是否和基准图一致。
只说对没对上，不评好不好看。checks 每项一句短语；notes 用一句中文（不超过 40 字）说最要紧的没对上的地方，
全部对上就写"都对上了"。match 表示整体是否符合提示词。"""


def _cost(data, model):
    u = data.get("usageMetadata") or {}
    pin, pout = PRICES.get(model, PRICES["gemini-3.5-flash-lite"])
    tin = u.get("promptTokenCount", 0)
    tout = u.get("candidatesTokenCount", 0) + u.get("thoughtsTokenCount", 0)
    return round(tin * pin / 1e6 + tout * pout / 1e6, 5)


def _json_answer(data):
    for cand in data.get("candidates", []):
        for part in (cand.get("content") or {}).get("parts", []):
            if part.get("text"):
                try:
                    return json.loads(part["text"])
                except ValueError:
                    continue
    reason = (data.get("promptFeedback") or {}).get("blockReason") or "没有返回可读的结果"
    raise RuntimeError(f"AI 检查没有结果：{reason}")


def _ask(parts, schema, model=MODEL):
    config = {"responseMimeType": "application/json", "responseSchema": schema, "temperature": 0.2}
    if model.startswith("gemini-2.5"):   # 2.5 默认会思考，关掉省钱；3.x 的 flash-lite 默认就是最少思考
        config["thinkingConfig"] = {"thinkingBudget": 0}
    body = {"contents": [{"parts": parts}], "generationConfig": config}
    data = generators.call_gemini(model, body, timeout=90)
    out = _json_answer(data)
    out["cost"] = _cost(data, model)
    out["model"] = model
    return out


def _image_part(path):
    p = pathlib.Path(path)
    mt = MIME.get(p.suffix.lower())
    if not mt or not p.exists():
        return None
    return {"inline_data": {"mime_type": mt, "data": base64.b64encode(p.read_bytes()).decode()}}


IN_ENGLISH = "\n\n（界面是英文：why 用一句英文写；rewrite 仍然用和原文一样的语言。）"
REVIEW_IN_ENGLISH = "\n\n（界面是英文：checks 和 notes 都用英文写；全部对上就写 \"All match\"。）"


def check_prompt(task, locks, lang="zh"):
    """task 至少要有 prompt_final、prompt_raw。"""
    fixed = task["prompt_final"].replace(task["prompt_raw"], "").strip()
    past = "；".join(f"「{k}」{v.get('why', '')}" for k, v in locks.get("replace", {}).items())
    rules = PROMPT_RULES + (IN_ENGLISH if lang == "en" else "")
    text = (f"{rules}\n\n以前出过的错（供参考）：{past or '无'}\n\n"
            f"【固定部分】\n{fixed or '（无）'}\n\n【这一条】\n{task['prompt_raw']}")
    out = _ask([{"text": text}], PROMPT_SCHEMA)
    if out.get("rewrite", "").strip() == task["prompt_raw"].strip():
        out["rewrite"] = ""
    return out


def review_image(task, image_path, ref_paths=(), lang="zh"):
    img = _image_part(image_path)
    if not img:
        raise RuntimeError("这张图打不开，或者不是 png / jpg / webp")
    rules = REVIEW_RULES + (REVIEW_IN_ENGLISH if lang == "en" else "")
    parts = [{"text": f"{rules}\n\n提示词：\n{task['prompt_final']}\n\n下面第一张是要检查的图。"}, img]
    refs = [r for r in (_image_part(p) for p in ref_paths) if r][:3]
    if refs:
        parts.append({"text": "下面是角色基准图："})
        parts += refs
    return _ask(parts, REVIEW_SCHEMA)
