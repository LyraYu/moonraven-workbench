"""自查 gemini 生成器：用假的 Google 回复，不联网、不花钱。

检查：请求发到对的地址、带上 key、提示词和画幅比例放对位置；
回复里的图片正确存成文件；Google 报错和没出图时，错误说得清楚；
生成失败的那条留在"待生成"，要重新确认才会再试。
运行：python test_gemini.py
"""
import base64
import io
import json
import os
import pathlib
import tempfile
import urllib.error
import urllib.request

os.environ["WB_DATA"] = tempfile.mkdtemp()
os.environ["WB_OUT"] = tempfile.mkdtemp()
os.environ["GEMINI_API_KEY"] = "test-key"

import wb  # noqa: E402

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
sent = []
mode = {"reply": "image"}


class FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def fake_urlopen(req, timeout=0):
    sent.append(req)
    if mode["reply"] == "image":
        body = {"candidates": [{"content": {"parts": [
            {"text": "here"}, {"inlineData": {"mimeType": "image/png",
                                              "data": base64.b64encode(PNG).decode()}}]}}]}
    elif mode["reply"] == "blocked":
        body = {"promptFeedback": {"blockReason": "SAFETY"}}
    else:
        raise urllib.error.HTTPError(req.full_url, 400, "bad", {}, io.BytesIO(json.dumps(
            {"error": {"message": "Billing is not enabled for this project."}}).encode()))
    return FakeResp(json.dumps(body).encode())


urllib.request.urlopen = fake_urlopen
ok = bad = 0


def want(cond, what):
    global ok, bad
    if cond:
        ok += 1; print("对 ", what)
    else:
        bad += 1; print("错 ", what)


con = wb.db()
bid = wb.import_csv(con, "tasks_gemini_example.csv", "工作台试跑", "自查")
tasks = wb.tasks_of(con, bid)
want(abs(sum(t["est_cost"] for t in tasks) - 0.078) < 1e-9, "两张图预计 0.078 美元")
want(any("三爪铁钩" in t["prompt_final"] for t in tasks), "飞爪被自动换成三爪铁钩")
wb.preview(con, bid); wb.confirm(con, bid)
done, total = wb.run(con, bid)
want((done, total) == (2, 2), "两条都生成了")
req = sent[0]
body = json.loads(req.data)
want("gemini-2.5-flash-image:generateContent" in req.full_url, "请求发到 generateContent")
want(req.get_header("X-goog-api-key") == "test-key", "带上了 key")
want(body["contents"][0]["parts"][0]["text"].startswith("水墨淡彩"), "提示词开头是项目画风")
want(body["generationConfig"]["imageConfig"]["aspectRatio"] == "16:9", "画幅比例 16:9")
outs = [a["output_path"] for a in con.execute("SELECT output_path FROM attempts")]
want(all(pathlib.Path(p).read_bytes() == PNG for p in outs) and all(p.endswith(".png") for p in outs),
     "图片存成 png 文件")

# 重做一条，这次 Google 报错
t1 = tasks[0]["id"]
wb.decide(con, t1, "redo", "门太新")
wb.preview(con, bid); wb.confirm(con, bid)
mode["reply"] = "error"
wb.run(con, bid)
err = con.execute("SELECT error FROM attempts WHERE task_id=? ORDER BY n DESC", (t1,)).fetchone()["error"]
want("Billing is not enabled" in err, "Google 报错原话记了下来")
st = con.execute("SELECT status, confirmed FROM tasks WHERE id=?", (t1,)).fetchone()
want(st["status"] == "待生成" and st["confirmed"] == 0, "失败的那条回到待生成，要重新确认")
try:
    wb.run(con, bid); want(False, "没重新确认不能再试")
except wb.Stop:
    want(True, "没重新确认不能再试")

mode["reply"] = "blocked"
wb.preview(con, bid); wb.confirm(con, bid); wb.run(con, bid)
err = con.execute("SELECT error FROM attempts WHERE task_id=? ORDER BY n DESC", (t1,)).fetchone()["error"]
want("SAFETY" in err, "被拦下时写明原因")
md = wb.record_md(con, bid)
want("失败" in md and "门太新" in md, "记录里有失败和重做的原因")
print(f"通过 {ok} 项，没过 {bad} 项")
raise SystemExit(1 if bad else 0)
