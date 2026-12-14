"""自查审核页上的"新建一批"：不联网、不花钱（只用 fake 生成器）。

检查：表单建批次（两条任务、带角色、带上传的参考图），参考图存进「参考图」文件夹并挂到任务上；
没填提示词、没填名字、参考图格式不对时拦住并说清楚；页面上导入 CSV 也能建批次；
新建只到第一关，没确认不生成。
运行：python test_page.py
"""
import base64
import os
import tempfile
import threading
import urllib.error
import urllib.request
import uuid

os.environ["WB_DATA"] = tempfile.mkdtemp()
os.environ["WB_OUT"] = tempfile.mkdtemp()

import review_server  # noqa: E402
import wb  # noqa: E402

review_server.UPLOADS = __import__("pathlib").Path(tempfile.mkdtemp()) / "参考图"
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")

srv = review_server.ThreadingHTTPServer(("127.0.0.1", 0), review_server.H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_address[1]}"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


opener = urllib.request.build_opener(NoRedirect)


def post(fields, files=()):
    b = uuid.uuid4().hex
    body = b""
    for k, v in fields.items():
        body += (f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n").encode()
    for k, fn, data in files:
        body += (f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"; filename=\"{fn}\"\r\n"
                 f"Content-Type: application/octet-stream\r\n\r\n").encode() + data + b"\r\n"
    body += f"--{b}--\r\n".encode()
    req = urllib.request.Request(BASE + "/new", data=body,
                                 headers={"Content-Type": f"multipart/form-data; boundary={b}"})
    try:
        r = opener.open(req)
        return r.status, r.headers.get("Location"), r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Location"), e.read().decode()


ok = bad = 0


def want(cond, what):
    global ok, bad
    if cond:
        ok += 1; print("对 ", what)
    else:
        bad += 1; print("错 ", what)


html = urllib.request.urlopen(BASE + "/new").read().decode()
want("新建一批" in html and "小黑鸟" in html and "绘本小黑鸟试验" in html, "新建页列出项目和角色")

code, loc, _ = post({"project_pick": "绘本小黑鸟试验", "project_new": "", "name": "页面新建",
                     "prompt_0": "小黑鸟站在雪地里。", "character_0": "小黑鸟", "ratio_0": "1:1",
                     "n_0": "1", "generator_0": "fake",
                     "prompt_1": "一件飞爪，居中。", "character_1": "", "ratio_1": "16:9",
                     "n_1": "2", "generator_1": "fake"},
                    [("refs_1", "我的参考.png", PNG)])
want(code == 303 and loc == "/batch/1", "表单建好第 1 批，跳到第一关")
con = wb.db()
t = wb.tasks_of(con, 1)
want(len(t) == 2 and t[0]["prompt_final"].startswith("绘本插画风格"), "两条任务，提示词前面加了项目画风")
want("圆滚滚的小黑鸟" in t[0]["prompt_final"], "选了角色，挂上了锁定词")
want("三爪铁钩" in t[1]["prompt_final"] and t[1]["n"] == 2 and t[1]["ratio"] == "16:9", "替换词、张数、比例都对")
import json  # noqa: E402
refs = json.loads(t[1]["refs"])
saved = wb.resolve(refs[0]["path"]) if refs else None
want(bool(refs) and "参考图/" in refs[0]["path"] and refs[0]["path"].endswith("我的参考.png"),
     "上传的参考图挂到了第 2 条")
want(saved is not None and review_server.UPLOADS.exists() and
     any(p.read_bytes() == PNG for p in review_server.UPLOADS.iterdir()), "参考图存进了参考图文件夹")
want(all(x["status"] == "待生成" and not x["confirmed"] for x in t), "新建只到第一关，没有生成")
try:
    wb.run(con, 1); want(False, "没确认不能生成")
except wb.Stop:
    want(True, "没确认不能生成")

code, loc, body = post({"project_pick": "", "project_new": "新项目", "name": "空的", "prompt_0": "  ",
                        "generator_0": "fake"})
want(code == 400 and "没有带提示词的任务" in body, "没填提示词：拦住并说明")
code, loc, body = post({"project_pick": "", "project_new": "新项目", "name": "", "prompt_0": "一只猫",
                        "generator_0": "fake"})
want(code == 400 and "名字都要填" in body, "没填名字：拦住并说明")
code, loc, body = post({"project_pick": "", "project_new": "新项目", "name": "坏图", "prompt_0": "一只猫",
                        "generator_0": "fake"}, [("refs_0", "x.gif", b"GIF89a")])
want(code == 400 and "参考图只收" in body, "参考图格式不对：拦住并说明")
want(len(con.execute("SELECT * FROM batches").fetchall()) == 1, "被拦住的都没有建批次")

csv_text = open("tasks_example.csv", encoding="utf-8").read().encode("utf-8")
code, loc, _ = post({"project_pick": "绘本小黑鸟试验", "project_new": "", "name": "页面导入"},
                    [("csv", "tasks_example.csv", csv_text)])
want(code == 303 and loc == "/batch/2" and len(wb.tasks_of(con, 2)) == 3, "页面上导入 CSV 建好第 2 批（3 条）")

srv.shutdown()
print(f"通过 {ok} 项，没过 {bad} 项")
raise SystemExit(1 if bad else 0)
