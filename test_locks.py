"""自查审核页上的"锁定词表"：不联网、不花钱。

检查：页面列出现有项目、角色、替换词；改画风句、加新项目、加新角色并上传定稿基准图、
加替换词、清空名字删掉一条，都写进 locks.json，旧版本进了备份；
重名、角色没锁定词、替换词没写换成什么时拦住且不改文件；
新角色马上能在新建一批里用上，定稿基准图不再报"不是定稿"。
运行：python test_locks.py
"""
import base64
import json
import os
import pathlib
import shutil
import tempfile
import threading
import urllib.error
import urllib.request
import uuid

tmp = pathlib.Path(tempfile.mkdtemp())
os.environ["WB_DATA"] = str(tmp / "data")
os.environ["WB_OUT"] = str(tmp / "out")
os.environ["WB_LOCKS"] = str(tmp / "locks.json")
shutil.copy(pathlib.Path(__file__).with_name("locks.json"), tmp / "locks.json")

import review_server  # noqa: E402
import wb  # noqa: E402

review_server.UPLOADS = tmp / "参考图"
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")

srv = review_server.ThreadingHTTPServer(("127.0.0.1", 0), review_server.H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_address[1]}"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


opener = urllib.request.build_opener(NoRedirect)


def post(path, fields, files=()):
    b = uuid.uuid4().hex
    body = b""
    for k, v in fields.items():
        body += (f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n").encode()
    for k, fn, data in files:
        body += (f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"; filename=\"{fn}\"\r\n"
                 f"Content-Type: application/octet-stream\r\n\r\n").encode() + data + b"\r\n"
    body += f"--{b}--\r\n".encode()
    req = urllib.request.Request(BASE + path, data=body,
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


html = urllib.request.urlopen(BASE + "/locks").read().decode()
want("绘本小黑鸟试验" in html and "小黑鸟" in html and "飞爪" in html, "页面列出项目、角色、替换词")

L = wb.load_locks()
base_fields = {
    "proj_name_0": "绘本小黑鸟试验", "proj_style_0": "改过的画风句。",
    "proj_name_1": "工作台试跑", "proj_style_1": L["projects"]["工作台试跑"]["style"],
    "proj_name_2": "女科", "proj_style_2": "古风工笔，淡彩。",
    "ch_name_0": "小黑鸟", "ch_lock_0": L["characters"]["小黑鸟"]["lock"],
    "ch_ref_path_0_0": L["characters"]["小黑鸟"]["refs"][0]["path"],
    "ch_ref_note_0_0": L["characters"]["小黑鸟"]["refs"][0].get("note", ""),
    "ch_ref_status_0_0": "试验",
    "ch_name_1": "沈棠", "ch_lock_1": "十六岁女子，青色窄袖衫，发髻一支木簪。", "ch_newref_status_1": "定稿",
    "rep_from_0": "iron grappling claw", "rep_to_0": "climbing hook with three curved prongs", "rep_why_0": "x",
    "rep_from_1": "", "rep_to_1": "三爪铁钩", "rep_why_1": "",   # 清空名字 = 删掉"飞爪"
    "rep_from_2": "锦衣卫", "rep_to_2": "宫中侍卫", "rep_why_2": "试验",
}
code, loc, _ = post("/locks", base_fields, [("ch_newref_1", "沈棠_定稿.png", PNG)])
want(code == 303 and loc == "/locks?saved=1", "保存成功，回到锁定词表")
L2 = json.loads((tmp / "locks.json").read_text(encoding="utf-8"))
want(L2["projects"]["绘本小黑鸟试验"]["style"] == "改过的画风句。" and "女科" in L2["projects"], "改了画风句，加了新项目")
ch = L2["characters"].get("沈棠", {})
want(ch.get("refs") and ch["refs"][0]["status"] == "定稿" and ch["refs"][0]["path"].endswith("沈棠_定稿.png"),
     "新角色带上了上传的定稿基准图")
want(L2["characters"]["小黑鸟"]["refs"][0].get("note"), "旧基准图的备注保留着")
want("飞爪" not in L2["replace"] and L2["replace"]["锦衣卫"]["to"] == "宫中侍卫", "删掉一条替换词，加了一条")
want("_说明" in L2, "文件开头的说明保留着")
backups = list((tmp / "锁定词表备份").glob("locks_*.json"))
want(len(backups) == 1 and "飞爪" in backups[0].read_text(encoding="utf-8"), "旧版本进了备份")

before = (tmp / "locks.json").read_text(encoding="utf-8")
for fields, words, what in [
    ({**base_fields, "proj_name_2": "工作台试跑"}, "项目名重复", "项目重名：拦住"),
    ({**base_fields, "ch_lock_1": ""}, "没有锁定词", "角色没锁定词：拦住"),
    ({**base_fields, "rep_to_2": ""}, "没写换成什么", "替换词没写换成什么：拦住"),
]:
    code, loc, body = post("/locks", fields)
    want(code == 400 and words in body, what)
want((tmp / "locks.json").read_text(encoding="utf-8") == before, "被拦住的都没有改文件")

con = wb.db()
bid = wb.create_batch(con, [{"prompt": "沈棠站在考场门口。", "character": "沈棠", "generator": "fake"}],
                      "女科", "用新角色", "测试")
t = wb.tasks_of(con, bid)[0]
w = json.loads(t["warnings"])
want(t["prompt_final"].startswith("古风工笔") and "青色窄袖衫" in t["prompt_final"], "新项目画风和新角色锁定词马上用上")
want(not any("不是定稿" in x for x in w) and not any("找不到" in x for x in w), "定稿基准图不再报不是定稿或找不到")

srv.shutdown()
print(f"通过 {ok} 项，没过 {bad} 项")
raise SystemExit(1 if bad else 0)
