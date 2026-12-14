#!/usr/bin/env python3
"""工作台的审核页：只在本机打开（127.0.0.1）。

  python review_server.py          然后浏览器开 http://127.0.0.1:8765

页面上能做的和命令行一样：看一批的提示词和花费、确认生成、逐条 留/重做/不要。
"""
import csv
import datetime
import html
import io
import json
import os
import pathlib
import re
import sys
import urllib.parse
import zipfile
from email.parser import BytesParser
from email.policy import HTTP
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import i18n
import wb

CSS = """
:root{--ink:#1f2b46;--ink2:#4b5770;--dim:#8a93a3;--line:#e1e7e9;--line2:#cbd5d9;--sky:#e3edf0;--blue:#4fa8c4;--gold:#c2a066;--ok:#3f7a6a;--no:#a2563f;--page:#f7f9f9;
--serif:Georgia,"Songti SC","Noto Serif CJK SC","Source Han Serif SC","Noto Serif SC","Microsoft YaHei","PingFang SC",serif}
*{box-sizing:border-box}
body{margin:0;background:var(--page);color:var(--ink);font-family:"PingFang SC","Microsoft YaHei","Noto Sans CJK SC",sans-serif;font-size:14.5px;line-height:1.7}
.side{position:fixed;left:0;top:0;bottom:0;width:240px;background:var(--sky);display:flex;flex-direction:column;padding:30px 0 22px}
.brand{display:flex;align-items:center;gap:12px;text-decoration:none;color:var(--ink);padding:0 24px}
.brand img{width:42px;height:42px}
.brand .name{font-family:Georgia,"Times New Roman",serif;font-size:18px;letter-spacing:.04em;line-height:1.2}
.brand .sub{display:block;text-transform:uppercase;font-family:"PingFang SC","Microsoft YaHei",sans-serif;font-size:10.5px;letter-spacing:.22em;color:var(--dim);margin-top:2px}
.nav{display:flex;flex-direction:column;margin:34px 0 0;padding:0 24px}
.nav a,.side .head{font-size:14px;color:var(--ink2);text-decoration:none;padding:5px 0}
.nav a:hover,.side .head:hover{color:var(--ink)}
.nav a.on,.side .head.on{color:var(--ink)}
.nav a.on:before,.side .head.on:before{content:"";display:inline-block;width:5px;height:5px;border-radius:50%;background:var(--gold);margin:0 8px 0 -13px;vertical-align:3px}
.side .head{display:block;margin:26px 24px 6px;padding:0 0 8px;border-bottom:1px solid rgba(31,43,70,.1);font-size:12px;letter-spacing:.14em;color:var(--dim)}
.blist{flex:1;overflow-y:auto;padding:0 12px}
.blist a.b{display:flex;gap:9px;align-items:baseline;padding:7px 12px;border-radius:3px;text-decoration:none;color:var(--ink2);font-size:13.5px;line-height:1.45}
.blist a.b:hover{background:rgba(255,255,255,.45);color:var(--ink)}
.blist a.b.on{background:rgba(255,255,255,.75);color:var(--ink)}
.blist a.b small{display:block;font-size:11.5px;color:var(--dim);margin-top:1px}
.blist .none{color:var(--dim);font-size:13px;padding:6px 12px}
.dot{flex:none;display:inline-block;width:6px;height:6px;border-radius:50%;transform:translateY(-2px)}
.dot.s-review{background:var(--blue)}.dot.s-done{background:var(--ink)}.dot.s-todo{box-shadow:inset 0 0 0 1px var(--dim)}
.side .lang{margin:14px 24px 0;font-size:12.5px;color:var(--dim);text-decoration:none;letter-spacing:.04em}
.side .lang:hover{color:var(--ink)}
main{margin-left:240px;max-width:1080px;padding:46px 64px 110px}
h1{font-family:var(--serif);font-size:25px;font-weight:500;margin:0 0 6px;letter-spacing:.02em}
h2{font-family:var(--serif);font-size:16.5px;font-weight:500;margin:52px 0 6px}
a{color:var(--ink);text-decoration:underline;text-decoration-color:var(--line2);text-underline-offset:3px}
.dim{color:var(--dim);font-size:13px}
.back{margin:0 0 10px;font-size:13px}.back a{color:var(--dim);text-decoration:none}
.gate{margin:30px 0 6px;padding:22px 0 18px;border-top:1px solid var(--line);border-bottom:1px solid var(--line)}
.gate b{font-family:var(--serif);font-size:17.5px;font-weight:500}
.card{display:grid;grid-template-columns:minmax(0,340px) 1fr;gap:34px;padding:34px 0;border-bottom:1px solid var(--line)}
.card img{max-width:100%;max-height:340px;display:block}
.card b{font-family:var(--serif);font-weight:500;font-size:16px}
.tag{font-size:12.5px;color:var(--ink2);margin-right:14px;white-space:nowrap}
.tag:before{content:"";display:inline-block;width:6px;height:6px;border-radius:50%;background:var(--line2);margin-right:7px;vertical-align:2px}
.tag.s-review:before{background:var(--blue)}.tag.s-kept:before{background:var(--ink)}.tag.s-dropped{color:var(--dim)}
.tag.s-todo:before{background:transparent;box-shadow:inset 0 0 0 1px var(--dim)}
.prompt{font-size:14.5px;line-height:1.95;margin:14px 0 10px;white-space:pre-wrap}
ul{padding-left:18px;font-size:13px;line-height:1.85;margin:6px 0;color:var(--ink2)}
.warn{color:#9a6a4a;font-size:13px;margin:3px 0}
.ai{margin:18px 0 6px;font-size:13.5px;color:var(--ink2);line-height:1.8}
.ai>b:first-child{display:block;font-weight:400;font-size:12px;letter-spacing:.08em;color:var(--dim);margin-bottom:2px}
.ai b{font-weight:500;color:var(--ink)}.ai .ok{color:var(--ok)}.ai .no{color:var(--no)}
.ai ul{list-style:none;padding:0;margin:4px 0}.ai li b{margin-right:4px}
button{font:inherit;font-size:13.5px;padding:6px 20px;border:1px solid var(--line2);border-radius:2px;background:transparent;color:var(--ink);cursor:pointer;margin:0 8px 0 0;transition:border-color .2s,background .2s}
button:hover{border-color:var(--ink)}
button.main{background:var(--ink);border-color:var(--ink);color:#f7f9f9}
button.main:hover{background:#2b3a5c}
input[type=text],input[type=password]{font:inherit;font-size:14px;width:100%;border:0;border-bottom:1px solid var(--line2);background:transparent;padding:8px 0;margin:10px 0 14px;color:var(--ink);border-radius:0}
input:focus,textarea:focus,select:focus{outline:none;border-color:var(--ink)}
textarea,select,input[type=number]{font:inherit;font-size:14px;padding:7px 10px;border:1px solid var(--line2);border-radius:2px;background:#fff;color:var(--ink)}
textarea{width:100%;min-height:80px;margin:6px 0;line-height:1.8}
input[type=file]{font-size:13px;color:var(--ink2)}
.row{border-top:1px solid var(--line);padding:22px 0}
.row .opts{display:flex;flex-wrap:wrap;gap:18px;align-items:center;font-size:13px;color:var(--ink2)}
.row .opts label{display:flex;gap:6px;align-items:center}
.field{margin:12px 0}.field b{display:inline-block;width:110px;font-weight:500}
.err{color:var(--no);padding:12px 0;margin:14px 0;border-top:1px solid #e8d3cb;border-bottom:1px solid #e8d3cb}
.inline{display:inline}
.batch{display:flex;align-items:baseline;gap:6px;flex-wrap:wrap;padding:16px 0;border-bottom:1px solid var(--line)}
.batch:first-of-type{border-top:1px solid var(--line)}
.batch a.t{font-family:var(--serif);font-size:16px;color:var(--ink);text-decoration:none;margin-right:16px}
.batch a.t:hover{text-decoration:underline;text-decoration-color:var(--gold)}
.batch .dim{margin-left:auto}
.empty{color:var(--dim);padding:20px 0}
.langs a.on{text-decoration-color:var(--gold)}
@media (max-width:820px){.side{position:static;width:auto;padding:18px 0}.blist{max-height:220px}main{margin-left:0;padding:28px 22px 80px}.card{grid-template-columns:1fr}}
"""


UPLOADS = wb.HERE / "参考图"
RATIOS = ["16:9", "9:16", "1:1", "4:3", "3:4"]



def e(s):
    """用户写的内容：转义，并包上记号，英文界面时不翻译。"""
    return i18n.protect(html.escape(str(s if s is not None else "")))


def es(s):
    """系统自己的话（提醒、报错）：只转义，英文界面时按表翻译。"""
    return html.escape(str(s if s is not None else ""))


STATUS_KEY = {"待生成": "todo", "待审": "review", "留": "kept", "不要": "dropped"}


def st(s):
    """状态、取舍的显示文字。"""
    return i18n.STATUS_EN.get(s, s) if i18n.lang() == "en" else s


NAV = [("/new", "新建一批"), ("/locks", "锁定词表"), ("/settings", "设置")]


def batch_list(active_batch=None):
    """侧栏里的批次列表，像对话应用左边的历史对话。小圆点：蓝=有图等审，空心=还有没生成的，深色=审完了。"""
    con = wb.db()
    items = ""
    for b in con.execute("SELECT * FROM batches ORDER BY id DESC LIMIT 60"):
        sts = {t["status"] for t in wb.tasks_of(con, b["id"])}
        key = "review" if "待审" in sts else "todo" if "待生成" in sts else "done"
        on = " on" if b["id"] == active_batch else ""
        items += (f'<a class="b{on}" href="/batch/{b["id"]}"><i class="dot s-{key}"></i>'
                  f'<span>{e(b["name"])}<small>第 {b["id"]} 批 · {e(b["project"])}</small></span></a>')
    return items or '<p class=none>还没有批次</p>'


def page(title, body, active=None, active_batch=None):
    """每一页都套同一个侧栏：logo、入口、批次列表、语言。"""
    if active is None:
        active = {"新建一批": "/new", "锁定词表": "/locks", "设置": "/settings"}.get(title, "/")
    nav = "".join(f'<a href="{href}" class="{"on" if href == active else ""}">{name}</a>' for href, name in NAV)
    other = "en" if i18n.lang() == "zh" else "zh"
    lang_link = f'<a class=lang href="/lang/{other}">{"English" if other == "en" else i18n.protect("中文")}</a>'
    side = (f'<aside class=side><a class=brand href="/"><img src="/static/logo.png" alt="">'
            f'<span class=name>Moon Raven<span class=sub>工作台</span></span></a>'
            f'<nav class=nav>{nav}</nav>'
            f'<a class="head{" on" if active == "/" and not active_batch else ""}" href="/">批次</a>'
            f'<div class=blist>{batch_list(active_batch)}</div>{lang_link}</aside>')
    out = (f'<!doctype html><html lang="{"zh-CN" if i18n.lang() == "zh" else "en"}"><meta charset=utf-8>'
           f'<meta name=viewport content="width=device-width,initial-scale=1">'
           f'<title>{es(title)} · Moon Raven 工作台</title><link rel=icon href="/static/favicon.png">'
           f"<style>{CSS}</style>{side}<main>{body}</main>")
    return i18n.translate(out).encode("utf-8")


def cost_text(tasks):
    return "、".join(f"{v:g} {k}" for k, v in wb.totals(tasks).items()) or "0"


def spent_line(sp, scope="一共"):
    if not sp["total"]:
        return ""
    return (f'<p class=dim>{scope}约花了 {sp["total"]:g} 美元（出图 {sp["images"]:g}，AI 检查 {sp["ai"]:g}）。'
            f'按 Google 价目表估算，实际以 Google 账单为准。</p>')


def index(con):
    rows = ""
    for b in con.execute("SELECT * FROM batches ORDER BY id DESC"):
        count = {}
        for t in wb.tasks_of(con, b["id"]):
            count[t["status"]] = count.get(t["status"], 0) + 1
        tags = "".join(f'<span class="tag s-{STATUS_KEY.get(k, "x")}">{st(k)} {v}</span>' for k, v in count.items())
        rows += (f'<div class=batch><a class=t href="/batch/{b["id"]}">第 {b["id"]} 批 · {e(b["project"])} · {e(b["name"])}</a>'
                 f'{tags}<span class="dim">{e(b["created_at"])}</span></div>')
    return page("工作台", f'<h1>所有批次</h1><p class=dim>生成器选 gemini 的出真图、花真钱；选 fake 的出占位图。'
                         f'每一批先过第一关（看提示词和花费），出完再过第二关（留、重做、不要）。</p>'
                         f'<p><a href="/new"><button class=main>新建一批</button></a></p>'
                         f'{spent_line(wb.spending(con))}'
                         f'<h2>批次</h2>{rows or "<div class=empty>还没有批次。点上面的「新建一批」。</div>"}')


def card(con, t):
    refs = json.loads(t["refs"])
    items = ""
    if t["first_frame"] or t["last_frame"]:
        items += f"<li>首帧：{e(t['first_frame'] or '—')}　尾帧：{e(t['last_frame'] or '—')}</li>"
    items += "".join(f"<li>参考图：{e(r['path'])}（{es(r['from'])}）</li>" for r in refs)
    warns = "".join(f'<div class=warn>⚠ {es(w)}</div>' for w in json.loads(t["warnings"]))
    atts = con.execute("SELECT * FROM attempts WHERE task_id=? ORDER BY n DESC", (t["id"],)).fetchall()
    img = '<div class=dim>还没生成</div>'
    hist = ""
    shown = next((a for a in atts if a["output_path"]), None)
    if shown:
        rel = pathlib.Path(shown["output_path"]).resolve().relative_to(wb.OUT.resolve())
        url = "/out/" + urllib.parse.quote(rel.as_posix())
        img = f'<a href="{url}" target=_blank><img src="{url}"></a><div class=dim>第 {shown["n"]} 次</div>'
    if atts and atts[0]["error"]:
        warns += (f'<div class=warn>第 {atts[0]["n"]} 次生成失败：{es(atts[0]["error"])}'
                  f'（没出图；要重试，回到上面重新确认）</div>')
    ai = ""
    if t["status"] == "待生成" and t["ai_prompt"]:
        r = json.loads(t["ai_prompt"])
        stale = r.get("for_prompt") and r["for_prompt"] != t["prompt_raw"]
        if r.get("error"):
            ai = f'<div class=ai><b>AI 查提示词</b>没查成，{es(r["error"])}</div>'
        elif stale:
            ai = '<div class=ai><b>AI 查提示词</b>提示词改过了，上次的意见是针对旧版的，要的话再查一遍。</div>'
        elif r.get("ok") and not r.get("risks"):
            ai = '<div class=ai><b>AI 查提示词</b><span class=ok>没看出容易画错的地方</span></div>'
        else:
            risks = "".join(f"<li><b>{e(x['word'])}</b>：{e(x['why'])}</li>" for x in r.get("risks", []))
            rw = ""
            if r.get("rewrite"):
                rw = (f'<div>建议改成：{e(r["rewrite"])}</div>'
                      f'<form class=inline method=post action="/ai/apply/{t["id"]}"><button>用这个改写</button></form>')
            ai = f'<div class=ai><b>AI 查提示词</b><ul>{risks}</ul>{rw}</div>'
    if shown and shown["ai_review"]:
        r = json.loads(shown["ai_review"])
        if r.get("error"):
            ai += f'<div class=ai><b>AI 看图</b>没看成，{es(r["error"])}</div>'
        else:
            checks = "".join(f'<li class={"ok" if c.get("ok") else "no"}>{"✓" if c.get("ok") else "✗"} {e(c.get("item", ""))}</li>'
                             for c in r.get("checks", []))
            head = '<span class=ok>对上了</span>' if r.get("match") else '<span class=no>有没对上的地方</span>'
            ai += f'<div class=ai><b>AI 看图（第 {shown["n"]} 次）</b>{head}。{e(r.get("notes", ""))}<ul>{checks}</ul></div>'
    for a in atts:
        if a["decision"]:
            hist += (f"<li>第 {a['n']} 次：{st(a['decision'])}"
                     + (f"——{e(a['decision_note'])}" if a["decision_note"] else "") + "</li>")
    form = ""
    if t["status"] == "待审":
        form = (f'<form method=post action="/decide/{t["id"]}">'
                f'<input type=text name=note placeholder="为什么（会记进这一批的记录）">'
                f'<button class=main name=d value=keep>留</button><button name=d value=redo>重做</button>'
                f'<button name=d value=drop>不要</button></form>')
    elif t["status"] == "待生成" and atts:
        form = (f'<form method=post action="/edit/{t["id"]}">'
                f'<input type=text name=prompt value="{e(t["prompt_raw"])}">'
                f'<button>改这一条的提示词</button></form>')
    spec = " · ".join(x for x in [
        "视频" if t["kind"] == "video" else "图片", t["generator"], t["model"], t["mode"], t["ratio"],
        f"{t['duration']} 秒" if t["duration"] else "", f"{t['n']} 张" if t["kind"] != "video" else ""] if x)
    spec = es(spec) if i18n.lang() == "en" else e(spec)
    return (f'<div class=card><div>{img}</div><div>'
            f'<span class="tag s-{STATUS_KEY.get(t["status"], "x")}">{st(t["status"])}</span><b>第 {es(t["seq"])} 条</b> '
            f'<span class=dim>{spec} · 预计 {t["est_cost"]:g} {es(t["unit"])}</span>'
            f'<div class=prompt>{e(t["prompt_final"])}</div><ul>{items}{hist}</ul>{warns}{ai}{form}</div></div>')


def batch(con, bid):
    b = con.execute("SELECT * FROM batches WHERE id=?", (bid,)).fetchone()
    tasks = wb.tasks_of(con, bid)
    todo = [t for t in tasks if t["status"] == "待生成"]
    review = [t for t in tasks if t["status"] == "待审"]
    gate = ""
    if todo:
        wb.preview(con, bid)
        gate = (f'<div class=gate><b>第一关：这 {len(todo)} 条要生成，预计 {es(cost_text(todo))}</b>'
                f'<p class=dim>先看下面每一条的提示词、参考图和提醒。确认之后才会生成；'
                f'真图一张要等十几秒到一分钟，点了之后页面会转一会儿。</p>'
                f'<form class=inline method=post action="/confirm/{bid}"><button class=main>确认，开始生成</button></form> '
                f'<form class=inline method=post action="/ai/prompts/{bid}"><button>先让 AI 查一遍提示词（每条约 0.0005 美元）</button></form>'
                f'<p class=dim>AI 只给意见，用不用由你定；查提示词不会出图。</p></div>')
    elif review:
        gate = (f'<div class=gate><b>第二关：{len(review)} 条等你看</b><p class=dim>每条选 留 / 重做 / 不要，写一句为什么。</p>'
                f'<form class=inline method=post action="/ai/review/{bid}"><button>先让 AI 看一遍这批图（每张约 0.001 美元）</button></form>'
                f'<p class=dim>AI 对照提示词和角色基准图，说哪里没对上；留不留还是你定。</p></div>')
    else:
        gate = '<div class=gate><b>这一批审完了</b></div>'
    kept = wb.kept_images(con, bid)
    export = (f' · <a href="/export/{bid}">导出留下的图（{len(kept)} 张）</a>' if kept else "")
    cards = "".join(card(con, t) for t in tasks)
    return page(f"第 {bid} 批", f'<p class=back><a href="/">← 所有批次</a></p>'
                f'<h1>第 {bid} 批 · {e(b["project"])} · {e(b["name"])}</h1>'
                f'<p class=dim>建于 {e(b["created_at"])} · <a href="/record/{bid}">这一批的记录</a>{export}</p>'
                f'{spent_line(wb.spending(con, bid), "这一批")}{gate}{cards}', active_batch=bid)


def task_row(i, locks):
    chars = "".join(f"<option>{e(c)}</option>" for c in locks.get("characters", {}))
    ratios = "".join(f"<option{' selected' if r == '16:9' else ''}>{r}</option>" for r in RATIOS)
    return (f'<div class=row data-i="{i}"><b>第 <span class=num>{i + 1}</span> 条</b>'
            f'<textarea name="prompt_{i}" placeholder="这一张要画什么（画风句和角色锁定词会自动加在前面）"></textarea>'
            f'<div class=opts>'
            f'<label>角色 <select name="character_{i}"><option value="">无</option>{chars}</select></label>'
            f'<label>比例 <select name="ratio_{i}">{ratios}</select></label>'
            f'<label>张数 <input type=number name="n_{i}" value=1 min=1 max=4 style="width:64px"></label>'
            f'<label>生成器 <select name="generator_{i}"><option value=gemini>gemini（真图）</option>'
            f'<option value=fake>fake（占位图）</option></select></label>'
            f'<label>参考图 <input type=file name="refs_{i}" accept="image/png,image/jpeg,image/webp" multiple></label>'
            f'</div></div>')


def new_page(error="", locks=None):
    locks = locks or wb.load_locks()
    projects = "".join(f"<option>{e(p)}</option>" for p in locks.get("projects", {}))
    err = f'<div class=err>{es(error)}</div>' if error else ""
    script = """<script>
function addRow(){const rows=document.getElementById('rows');const last=rows.lastElementChild;
const i=rows.children.length;const n=last.cloneNode(true);n.dataset.i=i;n.querySelector('.num').textContent=i+1;
n.querySelectorAll('[name]').forEach(el=>{el.name=el.name.replace(/_\\d+$/,'_'+i);
if(el.tagName==='TEXTAREA'||el.type==='file')el.value='';});rows.appendChild(n);}
</script>"""
    return page("新建一批", f'<h1>新建一批</h1>{err}'
                f'<form method=post action="/new" enctype="multipart/form-data">'
                f'<div class=field><b>项目</b><select name=project_pick><option value="">（新项目，填右边）</option>{projects}</select> '
                f'<input type=text name=project_new placeholder="新项目名" style="width:220px;display:inline-block"></div>'
                f'<div class=field><b>这一批的名字</b><input type=text name=name placeholder="比如：女科角色立绘第一轮" '
                f'style="width:420px;display:inline-block"></div>'
                f'<p class=dim>选了项目，项目的画风句会加在每条提示词前面；选了角色，角色的锁定词和基准图会自动挂上。'
                f'建好之后先到第一关看提示词和花费，确认了才会出图。要加项目画风或新角色，去<a href="/locks">锁定词表</a>。</p>'
                f'<div id=rows>{task_row(0, locks)}</div>'
                f'<p><button type=button onclick="addRow()">加一条</button></p>'
                f'<p><button class=main>建好这一批，去第一关</button></p></form>'
                f'<h2>或者导入一张任务表</h2>'
                f'<form method=post action="/new" enctype="multipart/form-data">'
                f'<div class=field><b>项目</b><select name=project_pick><option value="">（新项目，填右边）</option>{projects}</select> '
                f'<input type=text name=project_new placeholder="新项目名" style="width:220px;display:inline-block"></div>'
                f'<div class=field><b>这一批的名字</b><input type=text name=name style="width:420px;display:inline-block"></div>'
                f'<div class=field><b>任务表 CSV</b><input type=file name=csv accept=".csv"></div>'
                f'<p><button>导入</button></p></form>{script}')


def parse_multipart(ctype, body):
    """用自带的 email 模块拆 multipart 表单。返回 (文字字段, 文件列表[(字段名, 文件名, 内容)])。"""
    msg = BytesParser(policy=HTTP).parsebytes(
        b"Content-Type: " + ctype.encode("latin-1") + b"\r\n\r\n" + body)
    fields, files = {}, []
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        filename = part.get_filename()
        data = part.get_payload(decode=True) or b""
        if filename is not None:
            if data:
                files.append((name, filename, data))
        else:
            fields[name] = data.decode("utf-8")
    return fields, files


def save_ref(filename, data):
    UPLOADS.mkdir(parents=True, exist_ok=True)
    ext = pathlib.Path(filename).suffix.lower()
    if ext not in (".png", ".jpg", ".jpeg", ".webp"):
        raise wb.Stop(f"参考图只收 png / jpg / webp：{filename}")
    stem = re.sub(r"[^\w一-鿿-]+", "_", pathlib.Path(filename).stem)[:40] or "ref"
    stamp = datetime.datetime.now(wb.SGT).strftime("%m%d_%H%M%S")
    path = UPLOADS / f"{stamp}_{stem}{ext}"
    k = 1
    while path.exists():
        k += 1
        path = UPLOADS / f"{stamp}_{stem}_{k}{ext}"
    path.write_bytes(data)
    try:   # 放在代码文件夹里时存相对路径，整个文件夹挪走也找得到
        return path.relative_to(wb.HERE).as_posix()
    except ValueError:
        return path.as_posix()


def create_from_form(con, fields, files):
    project = (fields.get("project_pick") or fields.get("project_new") or "").strip()
    name = (fields.get("name") or "").strip()
    csv_file = next((f for f in files if f[0] == "csv"), None)
    if csv_file:
        rows = list(csv.DictReader(io.StringIO(csv_file[2].decode("utf-8-sig"))))
        return wb.create_batch(con, rows, project, name, csv_file[1])
    rows = []
    idx = sorted({int(k.rsplit("_", 1)[1]) for k in fields if k.startswith("prompt_")})
    for i in idx:
        if not fields.get(f"prompt_{i}", "").strip():
            continue
        refs = [save_ref(fn, data) for field, fn, data in files if field == f"refs_{i}"]
        rows.append({"seq": str(len(rows) + 1), "kind": "image",
                     "generator": fields.get(f"generator_{i}", "gemini"),
                     "model": "", "ratio": fields.get(f"ratio_{i}", ""),
                     "n": fields.get(f"n_{i}", "1"), "character": fields.get(f"character_{i}", ""),
                     "prompt": fields[f"prompt_{i}"], "refs": "|".join(refs)})
    return wb.create_batch(con, rows, project, name, "审核页表单")


STATUSES = ["定稿", "试验"]


def locks_page(error="", saved=False):
    L = wb.load_locks()
    msg = f'<div class=err>{es(error)}</div>' if error else (
        '<div class=gate><b>已保存。</b> 旧版本存进了「锁定词表备份」文件夹。</div>' if saved else "")
    # 项目画风
    prow = ""
    projects = list(L.get("projects", {}).items()) + [("", {"style": ""})]
    for i, (name, p) in enumerate(projects):
        prow += (f'<div class=row><div class=field><b>项目名</b><input type=text name="proj_name_{i}" value="{e(name)}" '
                 f'placeholder="{"新项目名" if not name else ""}" style="width:280px;display:inline-block"></div>'
                 f'<textarea name="proj_style_{i}" placeholder="这个项目每条提示词前面都会加的画风句">{e(p.get("style", ""))}</textarea></div>')
    # 角色
    crow = ""
    chars = list(L.get("characters", {}).items()) + [("", {"lock": "", "refs": []})]
    for i, (name, c) in enumerate(chars):
        refs = ""
        for j, r in enumerate(c.get("refs", [])):
            opts = "".join(f'<option value="{e(x)}"{" selected" if r.get("status") == x else ""}>{x}</option>' for x in STATUSES)
            exists = wb.resolve(r["path"]).exists()
            thumb = (f'<img src="/ref/{urllib.parse.quote(r["path"])}" style="max-width:90px;max-height:90px;'
                     f'vertical-align:middle;margin-right:10px">' if exists else
                     '<span class=warn>找不到文件</span> ')
            refs += (f'<div class=opts style="margin:6px 0">{thumb}<span class=dim>{e(r["path"])}</span>'
                     f'<input type=hidden name="ch_ref_path_{i}_{j}" value="{e(r["path"])}">'
                     f'<input type=hidden name="ch_ref_note_{i}_{j}" value="{e(r.get("note", ""))}">'
                     f'<label>状态 <select name="ch_ref_status_{i}_{j}">{opts}</select></label>'
                     f'<label><input type=checkbox name="ch_ref_drop_{i}_{j}"> 从这个角色拿掉</label></div>')
        crow += (f'<div class=row><div class=field><b>角色名</b><input type=text name="ch_name_{i}" value="{e(name)}" '
                 f'placeholder="{"新角色名" if not name else ""}" style="width:280px;display:inline-block"></div>'
                 f'<textarea name="ch_lock_{i}" placeholder="锁定词：每次都逐字加进提示词的外形描述">{e(c.get("lock", ""))}</textarea>'
                 f'{refs}<div class=opts><label>加基准图 <input type=file name="ch_newref_{i}" '
                 f'accept="image/png,image/jpeg,image/webp" multiple></label>'
                 f'<label>新图的状态 <select name="ch_newref_status_{i}">'
                 + "".join(f'<option value="{e(x)}">{x}</option>' for x in STATUSES) + '</select></label></div></div>')
    # 替换词
    rrow = ""
    reps = list(L.get("replace", {}).items()) + [("", {"to": "", "why": ""})]
    for i, (bad, r) in enumerate(reps):
        rrow += (f'<div class=opts style="margin:8px 0">'
                 f'<input type=text name="rep_from_{i}" value="{e(bad)}" placeholder="容易出错的词" style="width:200px">'
                 f'→<input type=text name="rep_to_{i}" value="{e(r.get("to", ""))}" placeholder="换成" style="width:240px">'
                 f'<input type=text name="rep_why_{i}" value="{e(r.get("why", ""))}" placeholder="为什么（会显示在提醒里）" '
                 f'style="width:300px"></div>')
    return page("锁定词表", f'<h1>锁定词表</h1>{msg}'
                f'<p class=dim>改完点最下面的「保存」。要删掉一个项目、角色或替换词，把它的名字清空再保存。'
                f'每次保存前，旧的版本会自动备份。</p>'
                f'<form method=post action="/locks" enctype="multipart/form-data">'
                f'<h2>项目画风</h2>{prow}<h2>角色</h2>{crow}'
                f'<h2>替换词</h2><p class=dim>提示词里出现左边的词，导入时自动换成右边的，并在第一关提醒。</p>{rrow}'
                f'<p><button class=main>保存</button></p></form>')


def locks_from_form(fields, files):
    def idx(prefix):
        return sorted({int(k[len(prefix):].split("_")[0]) for k in fields if k.startswith(prefix)})
    old = wb.load_locks()
    out = {k: v for k, v in old.items() if k.startswith("_")}
    out["projects"], out["characters"], out["replace"] = {}, {}, {}
    for i in idx("proj_name_"):
        name = fields.get(f"proj_name_{i}", "").strip()
        if not name:
            continue
        if name in out["projects"]:
            raise wb.Stop(f"项目名重复：{name}")
        out["projects"][name] = {"style": fields.get(f"proj_style_{i}", "").strip()}
    for i in idx("ch_name_"):
        name = fields.get(f"ch_name_{i}", "").strip()
        if not name:
            continue
        if name in out["characters"]:
            raise wb.Stop(f"角色名重复：{name}")
        lock = fields.get(f"ch_lock_{i}", "").strip()
        if not lock:
            raise wb.Stop(f"角色「{name}」没有锁定词")
        refs = []
        js = sorted({int(k.rsplit("_", 1)[1]) for k in fields if k.startswith(f"ch_ref_path_{i}_")})
        for j in js:
            if fields.get(f"ch_ref_drop_{i}_{j}"):
                continue
            ref = {"path": fields[f"ch_ref_path_{i}_{j}"], "status": fields.get(f"ch_ref_status_{i}_{j}", "")}
            if fields.get(f"ch_ref_note_{i}_{j}"):
                ref["note"] = fields[f"ch_ref_note_{i}_{j}"]
            refs.append(ref)
        for field, fn, data in files:
            if field == f"ch_newref_{i}":
                refs.append({"path": save_ref(fn, data), "status": fields.get(f"ch_newref_status_{i}", "试验")})
        out["characters"][name] = {"lock": lock, "refs": refs}
    for i in idx("rep_from_"):
        bad = fields.get(f"rep_from_{i}", "").strip()
        if not bad:
            continue
        to = fields.get(f"rep_to_{i}", "").strip()
        if not to:
            raise wb.Stop(f"替换词「{bad}」没写换成什么")
        out["replace"][bad] = {"to": to, "why": fields.get(f"rep_why_{i}", "").strip() or "手动加的替换"}
    return out


def key_status():
    import generators
    try:
        return generators.api_key()
    except RuntimeError:
        return ""


def save_key(key):
    """把密钥写进代码文件夹的 .env（只改 GEMINI_API_KEY 这一行，其他行不动）。"""
    key = key.strip()
    if not key or any(c.isspace() for c in key):
        raise wb.Stop("密钥不能有空格，也不能是空的")
    env = wb.HERE / ".env"
    lines = env.read_text(encoding="utf-8").splitlines() if env.exists() else []
    lines = [l for l in lines if not l.strip().startswith("GEMINI_API_KEY=")] + [f"GEMINI_API_KEY={key}"]
    env.write_text("\n".join(lines) + "\n", encoding="utf-8")


def settings_page(saved=False, error=""):
    key = key_status()
    state = (f'已设置，结尾是 <b>…{es(key[-4:])}</b>' if key else
             '还没设置。没有密钥也能用 fake 生成器试流程，出真图要密钥。')
    msg = (f'<div class=err>{es(error)}</div>' if error else
           '<div class=gate><b>密钥已保存。</b></div>' if saved else "")
    zh_on, en_on = ("on", "") if i18n.lang() == "zh" else ("", "on")
    return page("设置", f'<h1>设置</h1>{msg}'
                f'<h2>Gemini 密钥</h2><p>{state}</p>'
                f'<p class=dim>密钥在 Google AI Studio 免费申请：'
                f'<a href="https://aistudio.google.com/apikey" target=_blank rel=noopener>aistudio.google.com/apikey</a>。'
                f'出图按张收费，大约 0.04 美元一张；用之前先在 Google 那边设好预算上限。</p>'
                f'<form method=post action="/settings"><input type=password name=key autocomplete=off '
                f'placeholder="粘贴新的密钥" style="max-width:420px">'
                f'<p><button class=main>保存密钥</button></p></form>'
                f'<p class=dim>密钥只存在这台电脑上代码文件夹里的 .env 文件，不会上传。</p>'
                f'<h2>界面语言</h2><p class=langs><a class="{zh_on}" href="/lang/zh">{i18n.protect("中文")}</a>'
                f' · <a class="{en_on}" href="/lang/en">English</a></p>')


def export_zip(con, bid):
    b = con.execute("SELECT * FROM batches WHERE id=?", (bid,)).fetchone()
    if not b:
        raise wb.Stop(f"没有第 {bid} 批")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        for seq, path in wb.kept_images(con, bid):
            z.write(path, f"{seq}_{pathlib.Path(path).name}")
    name = f"{bid:03d}_{b['project']}_{b['name']}.zip"
    return buf.getvalue(), name


class H(BaseHTTPRequestHandler):
    def pick_lang(self):
        """先看 cookie；没有就看浏览器语言（中文浏览器给中文，其他给英文）。"""
        for part in self.headers.get("Cookie", "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "wb_lang" and v in i18n.LANGS:
                return v
        default = os.environ.get("WB_LANG")
        if default in i18n.LANGS:
            return default
        return "zh" if self.headers.get("Accept-Language", "zh").lower().startswith("zh") else "en"

    def same_origin(self):
        """只接受从这个页面自己发来的表单，别的网站不能借你的浏览器来点"生成"。"""
        origin = self.headers.get("Origin")
        if not origin or origin == "null":
            return origin is None
        host = urllib.parse.urlparse(origin)
        return host.hostname in ("127.0.0.1", "localhost") and host.port == self.server.server_address[1]

    def send(self, body, ctype="text/html; charset=utf-8", code=200):
        self.send_response(code); self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    def back(self, where):
        self.send_response(303); self.send_header("Location", where); self.end_headers()

    def do_GET(self):
        i18n.set_lang(self.pick_lang())
        con = wb.db()
        parts = urllib.parse.unquote(self.path.split("?")[0]).strip("/").split("/")
        try:
            if parts == [""]:
                self.send(index(con))
            elif parts[0] == "new":
                self.send(new_page())
            elif parts[0] == "settings":
                self.send(settings_page(saved="saved" in self.path))
            elif parts[0] == "lang" and len(parts) == 2 and parts[1] in i18n.LANGS:
                ref = self.headers.get("Referer", "/")
                where = urllib.parse.urlparse(ref).path or "/"
                self.send_response(303)
                self.send_header("Set-Cookie", f"wb_lang={parts[1]}; Path=/; Max-Age=31536000; SameSite=Lax")
                self.send_header("Location", where if not where.startswith("/lang/") else "/")
                self.end_headers()
            elif parts[0] == "export":
                data, name = export_zip(con, int(parts[1]))
                self.send_response(200)
                self.send_header("Content-Type", "application/zip")
                self.send_header("Content-Disposition",
                                 f"attachment; filename=\"batch_{int(parts[1]):03d}.zip\"; "
                                 f"filename*=UTF-8''{urllib.parse.quote(name)}")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            elif parts[0] == "static" and len(parts) == 2:
                f = (wb.HERE / "static" / parts[1]).resolve()
                if f.parent != (wb.HERE / "static").resolve() or not f.is_file():
                    return self.send(b"not found", "text/plain; charset=utf-8", 404)
                self.send(f.read_bytes(), {".png": "image/png", ".svg": "image/svg+xml"}.get(f.suffix, "application/octet-stream"))
            elif parts[0] == "locks":
                self.send(locks_page(saved="saved" in self.path))
            elif parts[0] == "ref":
                f = wb.resolve("/".join(parts[1:])).resolve()
                if wb.HERE.resolve() not in f.parents or not f.is_file():
                    return self.send(b"not found", code=404)
                ctype = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                         ".webp": "image/webp"}.get(f.suffix.lower(), "application/octet-stream")
                self.send(f.read_bytes(), ctype)
            elif parts[0] == "batch":
                self.send(batch(con, int(parts[1])))
            elif parts[0] == "record":
                self.send(wb.record_md(con, int(parts[1])).encode("utf-8"), "text/plain; charset=utf-8")
            elif parts[0] == "out":
                f = (wb.OUT / "/".join(parts[1:])).resolve()
                if wb.OUT.resolve() not in f.parents or not f.is_file():
                    return self.send(b"not found", code=404)
                ctype = {".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg",
                         ".webp": "image/webp", ".mp4": "video/mp4"}.get(f.suffix.lower(), "application/octet-stream")
                self.send(f.read_bytes(), ctype)
            else:
                self.send(b"not found", code=404)
        except (wb.Stop, ValueError, IndexError) as err:
            self.send(page("停", f"<h1>停</h1><p>{es(err)}</p><p><a href='/'>回去</a></p>"), code=400)

    def do_POST(self):
        i18n.set_lang(self.pick_lang())
        if not self.same_origin():
            return self.send(b"forbidden: this form must be sent from the workbench page itself",
                             "text/plain; charset=utf-8", 403)
        con = wb.db()
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        parts = self.path.strip("/").split("/")
        if parts[0] == "settings":
            try:
                save_key(urllib.parse.parse_qs(body.decode("utf-8")).get("key", [""])[0])
                return self.back("/settings?saved=1")
            except wb.Stop as err:
                return self.send(settings_page(error=str(err)), code=400)
        if parts[0] == "locks":
            try:
                fields, files = parse_multipart(self.headers.get("Content-Type", ""), body)
                wb.save_locks(locks_from_form(fields, files))
                return self.back("/locks?saved=1")
            except (wb.Stop, KeyError, ValueError, UnicodeDecodeError) as err:
                return self.send(locks_page(str(err).strip("'\"")), code=400)
        if parts[0] == "new":
            try:
                fields, files = parse_multipart(self.headers.get("Content-Type", ""), body)
                bid = create_from_form(con, fields, files)
                return self.back(f"/batch/{bid}")
            except (wb.Stop, KeyError, ValueError, UnicodeDecodeError) as err:
                return self.send(new_page(str(err).strip("'\"")), code=400)
        form = urllib.parse.parse_qs(body.decode("utf-8"))
        try:
            if parts[0] == "confirm":
                bid = int(parts[1]); wb.confirm(con, bid); wb.run(con, bid)
                return self.back(f"/batch/{bid}")
            if parts[0] == "ai" and parts[1] in ("prompts", "review"):
                bid = int(parts[2])
                (wb.ai_check_prompts if parts[1] == "prompts" else wb.ai_review_batch)(con, bid, i18n.lang())
                return self.back(f"/batch/{bid}")
            if parts[0] == "ai" and parts[1] == "apply":
                tid = int(parts[2])
                wb.ai_apply_rewrite(con, tid)
                t = con.execute("SELECT batch_id FROM tasks WHERE id=?", (tid,)).fetchone()
                return self.back(f"/batch/{t['batch_id']}")
            tid = int(parts[1])
            t = con.execute("SELECT batch_id FROM tasks WHERE id=?", (tid,)).fetchone()
            if parts[0] == "decide":
                wb.decide(con, tid, form["d"][0], form.get("note", [""])[0].strip())
            elif parts[0] == "edit":
                wb.edit_prompt(con, tid, form["prompt"][0])
            self.back(f"/batch/{t['batch_id']}")
        except (wb.Stop, KeyError, ValueError, TypeError) as err:
            self.send(page("停", f"<h1>停</h1><p>{es(err)}</p><p><a href='/'>回去</a></p>"), code=400)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    print(f"审核页：http://127.0.0.1:{port}  （关掉这个黑窗口就停）")
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
