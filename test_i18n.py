"""自查中英切换、设置页、花费汇总、导出留下的图、只收本页发来的表单。不联网、不花钱。

Checks the English interface (no Chinese left except the user's own words), the settings page,
the spending line, the zip export of kept images, and that forms from other sites are refused.
运行 / run: python test_i18n.py
"""
import io
import json
import os
import pathlib
import tempfile
import threading
import urllib.error
import urllib.request
import zipfile

HOME = pathlib.Path(tempfile.mkdtemp())
os.environ["WB_DATA"] = str(HOME / "data")
os.environ["WB_OUT"] = str(HOME / "out")
os.environ["WB_LOCKS"] = str(HOME / "locks.json")
(HOME / "locks.json").write_text(json.dumps({
    "projects": {"画中门": {"style": "水墨淡彩插画，留白多。"}},
    "characters": {"小黑鸟": {"lock": "一只圆滚滚的小黑鸟。", "refs": [{"path": "参考图/鸟.png", "status": "试验"}]}},
    "replace": {"飞爪": {"to": "三爪铁钩", "why": "被画成船锚"}},
}, ensure_ascii=False), encoding="utf-8")

import i18n  # noqa: E402
import review_server as rs  # noqa: E402
import wb  # noqa: E402

wb.HERE = HOME          # .env 写进临时文件夹，不碰真的 / keep the test's .env out of the real folder
ok = bad = 0


def want(cond, what):
    global ok, bad
    if cond:
        ok += 1
    else:
        bad += 1
        print("没过 / FAIL:", what)


# ---- 造数据 / build data ----
con = wb.db()
rows = [
    {"seq": "1", "kind": "image", "generator": "fake", "ratio": "16:9", "n": "2", "character": "小黑鸟",
     "prompt": "小黑鸟拿着飞爪站在门口。"},
    {"seq": "2", "kind": "image", "generator": "fake", "ratio": "1:1", "n": "1", "character": "大白鹅",
     "prompt": "一扇半开的门。"},
    {"seq": "3", "kind": "video", "generator": "fake", "mode": "首尾帧", "duration": "5", "ratio": "16:9",
     "prompt": "门慢慢打开。"},
]
b1 = wb.create_batch(con, rows, "画中门", "第一轮", "test")
wb.preview(con, b1); wb.confirm(con, b1); wb.run(con, b1)
tasks = wb.tasks_of(con, b1)
wb.decide(con, tasks[0]["id"], "keep", "门的比例对了")
wb.decide(con, tasks[1]["id"], "drop", "")
b2 = wb.create_batch(con, rows[:2], "画中门", "第二轮", "test")   # 和第一批一字不差 / same prompts as batch 1
t2 = wb.tasks_of(con, b2)
con.execute("UPDATE tasks SET ai_prompt=? WHERE id=?", (json.dumps(
    {"ok": False, "for_prompt": t2[0]["prompt_raw"], "risks": [{"word": "飞爪", "why": "容易画成船锚"}],
     "rewrite": "小黑鸟拿着三爪铁钩。", "cost": 0.0004}, ensure_ascii=False), t2[0]["id"]))
con.execute("UPDATE tasks SET ai_prompt=? WHERE id=?", (json.dumps(
    {"error": "连不上 Google：timed out", "for_prompt": t2[1]["prompt_raw"]}, ensure_ascii=False), t2[1]["id"]))
a3 = con.execute("SELECT id FROM attempts WHERE task_id=?", (tasks[2]["id"],)).fetchone()
con.execute("UPDATE attempts SET ai_review=? WHERE id=?", (json.dumps(
    {"match": False, "notes": "门的方向反了", "checks": [{"item": "动作", "ok": False}], "cost": 0.0007},
    ensure_ascii=False), a3["id"]))
con.execute("INSERT INTO attempts(task_id,n,started_at,error) VALUES(?,?,?,?)",
            (t2[1]["id"], 1, wb.now(), "Google 没有出图：SAFETY"))
con.commit()

# ---- 英文页面里不能剩中文（用户自己写的除外）/ no Chinese left in English pages ----
captured = []
real_translate = i18n.translate


def spy(html, to=None):
    captured.append(html)
    return real_translate(html, to)


i18n.translate = spy
i18n.set_lang("en")
pages = {
    "index": rs.index(con), "batch1": rs.batch(con, b1), "batch2": rs.batch(con, b2),
    "new": rs.new_page(), "new_err": rs.new_page("项目名和这一批的名字都要填"),
    "locks": rs.locks_page(saved=True), "locks_err": rs.locks_page("角色「小黑鸟」没有锁定词"),
    "settings": rs.settings_page(), "settings_err": rs.settings_page(error="密钥不能有空格，也不能是空的"),
    "stop": rs.page("停", f"<h1>停</h1><p>{rs.es(wb.Stop('没有第 9 批'))}</p><p><a href='/'>回去</a></p>"),
}
for (name, out), raw in zip(pages.items(), captured):
    left = i18n.leftovers(raw)
    want(not left, f"{name} 英文页还剩中文 / Chinese left on {name}: {left}")
    want(i18n.P0 not in out.decode() and i18n.P1 not in out.decode(), f"{name} 记号没去掉 / markers left")
b1_en = pages["batch1"].decode()
want("小黑鸟拿着三爪铁钩站在门口" in b1_en, "用户的提示词原样保留 / user prompt kept as written")
want("Batch 1" in b1_en and "Gate" not in b1_en or "reviewed" in b1_en or "Gate 2" in b1_en, "批次标题翻成英文")
want('class="tag s-kept"' in b1_en, "状态的样式名是英文，不受翻译影响 / status class is ascii")
want("kept" in b1_en and "dropped" in b1_en, "状态显示成英文 / statuses in English")
want("Download kept images (1 image)" in b1_en, "导出链接显示留下几张 / export link shows the count")
want("参考图/鸟.png" in b1_en and "References/鸟.png" not in b1_en, "提醒里的文件路径不被翻译 / paths in warnings untouched")
want("“大白鹅” is not in the lock list" in b1_en, "提醒翻成英文，用户的词保留 / warning translated, name kept")
b2_en = pages["batch2"].decode()
want("Gate 1: 2 to generate, est. 12 demo points" in b2_en, "第一关的花费单位翻成英文")
want("Same prompt as batch 1, item 1" in b2_en, "一字不差的提醒翻成英文")
want("Check failed: Can't reach Google: timed out" in b2_en, "AI 报错翻成英文")
want("Attempt 1 failed: Google returned no image: SAFETY" in b2_en, "生成失败翻成英文")
want("USD (est.)" in i18n.translate("0.039 美元(估)", "en"), "gemini 的单位翻成英文")
want("容易画成船锚" in b2_en, "AI 的原话不动 / AI's own words untouched")
locks_en = pages["locks"].decode()
want('value="试验"' in locks_en and ">Trial<" in locks_en, "下拉框提交的值还是中文，显示的是英文 / option value kept")
want("Spent so far" in pages["index"].decode() or "spent" in pages["index"].decode().lower(), "首页有花费")

i18n.set_lang("zh")
zh = rs.batch(con, b1).decode()
want("第 1 批" in zh and i18n.P0 not in zh, "中文页正常、没有记号 / Chinese page clean")
i18n.translate = real_translate

# ---- 花费 / spending ----
con.execute("UPDATE tasks SET unit='美元(估)' WHERE id=?", (tasks[0]["id"],))
con.execute("UPDATE attempts SET cost=0.039 WHERE task_id=?", (tasks[0]["id"],))
con.commit()
sp = wb.spending(con)
want(abs(sp["images"] - 0.039) < 1e-9, f"gemini 出图的花费算进去 / gemini image cost counted: {sp}")
want(abs(sp["ai"] - 0.0011) < 1e-9, f"AI 检查的花费加起来 / AI cost sums: {sp}")
want(abs(sp["total"] - 0.0401) < 1e-9, "占位图的演示点不算钱 / placeholder points are not money")

# ---- 导出 / export ----
data, name = rs.export_zip(con, b1)
names = zipfile.ZipFile(io.BytesIO(data)).namelist()
want(len(names) == 1 and names[0].startswith("1_"), f"只导出留下的那张 / only the kept image: {names}")
want(name.endswith(".zip") and "画中门" in name, "压缩包名字带项目名")

# ---- 设置：存密钥 / save key ----
rs.save_key("AIza-test-1234")
env = (HOME / ".env").read_text(encoding="utf-8")
want("GEMINI_API_KEY=AIza-test-1234" in env, "密钥写进 .env")
rs.save_key("AIza-new-9999")
env = (HOME / ".env").read_text(encoding="utf-8")
want(env.count("GEMINI_API_KEY=") == 1 and "9999" in env, "再存一次只留一行")
try:
    rs.save_key("has space")
    want(False, "带空格的密钥要拦住")
except wb.Stop:
    want(True, "")

# ---- 网页：语言 cookie、别的网站发来的表单 / HTTP: language cookie, cross-site forms ----
srv = rs.ThreadingHTTPServer(("127.0.0.1", 0), rs.H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_address[1]}"


def get(path, headers=None):
    r = urllib.request.urlopen(urllib.request.Request(BASE + path, headers=headers or {}))
    return r.read().decode()


want("所有批次" in get("/", {"Accept-Language": "zh-CN,zh"}), "中文浏览器默认中文")
want("All batches" in get("/", {"Accept-Language": "en-US,en"}), "英文浏览器默认英文")
want("All batches" in get("/", {"Cookie": "wb_lang=en", "Accept-Language": "zh-CN"}), "cookie 优先")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


opener = urllib.request.build_opener(NoRedirect)
try:
    opener.open(urllib.request.Request(BASE + "/lang/en"))
except urllib.error.HTTPError as e:
    want(e.code == 303 and "wb_lang=en" in e.headers.get("Set-Cookie", ""), "切换语言设 cookie")


def post(path, origin):
    req = urllib.request.Request(BASE + path, data=b"x=1", headers={"Origin": origin} if origin else {})
    try:
        return opener.open(req).status
    except urllib.error.HTTPError as e:
        return e.code


want(post(f"/confirm/{b2}", "https://evil.example") == 403, "别的网站发来的表单被拒绝")
want(post(f"/confirm/{b2}", BASE) != 403, "本页发来的表单照常处理")
r = urllib.request.urlopen(BASE + f"/export/{b1}")
want(r.headers.get("Content-Type") == "application/zip", "导出是 zip")

print(f"通过 {ok} 项，没过 {bad} 项")
raise SystemExit(1 if bad else 0)
