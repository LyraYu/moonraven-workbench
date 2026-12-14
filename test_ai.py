"""自查"AI 先看一遍"：用假的 Google 回复，不联网、不花钱。

检查：查提示词时只把"这一条"交给 AI 改，固定的画风句不让改；意见、花费存下来并显示在第一关；
"用这个改写"会改掉提示词并要求重新确认；改过之后旧意见标成过期；Google 报错时写明原因、不影响出图；
看图时把生成的图和角色基准图一起交给 AI；结果显示在第二关并写进记录；查和看都不会自己出图或替人审。
运行：python test_ai.py
"""
import base64
import io
import json
import os
import pathlib
import tempfile
import urllib.error
import urllib.request

tmp = pathlib.Path(tempfile.mkdtemp())
os.environ["WB_DATA"] = str(tmp / "data")
os.environ["WB_OUT"] = str(tmp / "out")
os.environ["GEMINI_API_KEY"] = "test-key"

import review_server  # noqa: E402
import wb  # noqa: E402

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
ref = tmp / "沈棠_定稿.png"
ref.write_bytes(PNG)
sent = []
mode = {"check": "risky"}


class FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def text_reply(obj):
    return {"candidates": [{"content": {"parts": [{"text": json.dumps(obj, ensure_ascii=False)}]}}],
            "usageMetadata": {"promptTokenCount": 1000, "candidatesTokenCount": 200}}


def fake_urlopen(req, timeout=0):
    sent.append(req)
    body = json.loads(req.data)
    if "flash-image" in req.full_url:          # 出图
        out = {"candidates": [{"content": {"parts": [{"inlineData": {
            "mimeType": "image/png", "data": base64.b64encode(PNG).decode()}}]}}]}
    elif mode["check"] == "error":
        raise urllib.error.HTTPError(req.full_url, 429, "x", {}, io.BytesIO(json.dumps(
            {"error": {"message": "Resource has been exhausted"}}).encode()))
    elif body["generationConfig"]["responseSchema"]["required"] == ["match", "notes", "checks"]:
        out = text_reply({"match": False, "notes": "像三叉戟，不像飞爪",
                          "checks": [{"item": "三个爪", "ok": True}, {"item": "攀爬用的绳子", "ok": False}]})
    elif mode["check"] == "risky":
        out = text_reply({"ok": False, "risks": [{"word": "飞爪", "why": "可能被画成船锚"}],
                          "rewrite": "一件攀爬用的三爪铁钩，顶端系着绳子，居中。"})
    else:
        out = text_reply({"ok": True, "risks": [], "rewrite": ""})
    return FakeResp(json.dumps(out).encode())


urllib.request.urlopen = fake_urlopen
ok = bad = 0


def want(cond, what):
    global ok, bad
    if cond:
        ok += 1; print("对 ", what)
    else:
        bad += 1; print("错 ", what)


con = wb.db()
bid = wb.create_batch(con, [
    {"prompt": "一件攀爬用的钩子，居中。", "generator": "gemini", "ratio": "1:1"},
    {"prompt": "沈棠站在考场门口。", "generator": "gemini", "ratio": "16:9", "refs": str(ref)},
], "工作台试跑", "AI 自查", "测试")
t1, t2 = wb.tasks_of(con, bid)

n, cost = wb.ai_check_prompts(con, bid)
body = json.loads(sent[0].data)
text = body["contents"][0]["parts"][0]["text"]
want(n == 2 and abs(cost - 2 * (1000 * 0.30 + 200 * 2.50) / 1e6) < 1e-9, "两条都查了，花费按 token 算对")
want("【这一条】\n一件攀爬用的钩子，居中。" in text and "水墨淡彩" in text.rsplit("【这一条】", 1)[0].rsplit("【固定部分】", 1)[1],
     "画风句放在固定部分，这一条单独交给 AI")
want(body["generationConfig"]["responseMimeType"] == "application/json"
     and "gemini-3.5-flash-lite:generateContent" in sent[0].full_url, "用 3.5 flash-lite、要求按固定格式回答")
want("飞爪" in text and "船锚" in text, "以前出过的错也一起给 AI 参考")
html = review_server.batch(con, bid).decode()
want("可能被画成船锚" in html and "用这个改写" in html, "第一关显示 AI 的意见和改写按钮")
want(all(t["status"] == "待生成" for t in wb.tasks_of(con, bid)) and
     not con.execute("SELECT * FROM attempts").fetchall(), "查提示词没有出图")

wb.preview(con, bid)
wb.ai_apply_rewrite(con, t1["id"])
t1n = con.execute("SELECT * FROM tasks WHERE id=?", (t1["id"],)).fetchone()
want(t1n["prompt_raw"] == "一件攀爬用的三爪铁钩，顶端系着绳子，居中。" and t1n["prompt_final"].startswith("水墨淡彩"),
     "用了改写：提示词换了，画风句还在")
want(t1n["previewed"] == 0 and t1n["confirmed"] == 0, "用了改写要重新预览、确认")
html = review_server.batch(con, bid).decode()
want("针对旧版" in html, "改过之后旧意见标成过期")

mode["check"] = "error"
wb.ai_check_prompts(con, bid)
html = review_server.batch(con, bid).decode()
want("没查成" in html and "Resource has been exhausted" in html, "Google 报错时写明原因")
wb.preview(con, bid); wb.confirm(con, bid)
done, total = wb.run(con, bid)
want((done, total) == (2, 2), "AI 查不成也不影响出图")

mode["check"] = "risky"
sent.clear()
n, cost = wb.ai_review_batch(con, bid)
review_req = [json.loads(r.data) for r in sent if "flash-image" not in r.full_url]
parts2 = review_req[1]["contents"][0]["parts"]
want(n == 2 and sum(1 for p in parts2 if "inline_data" in p) == 2, "看图时把生成的图和角色基准图一起交给 AI")
html = review_server.batch(con, bid).decode()
want("像三叉戟，不像飞爪" in html and "✗ 攀爬用的绳子" in html, "第二关显示 AI 看图的结果")
want(all(t["status"] == "待审" for t in wb.tasks_of(con, bid)), "AI 看图不替人审，两张还在等你定")
md = wb.record_md(con, bid)
want("AI 看图：像三叉戟" in md and "AI查提示词" in md, "AI 的意见写进了这一批的记录")

print(f"通过 {ok} 项，没过 {bad} 项")
raise SystemExit(1 if bad else 0)
