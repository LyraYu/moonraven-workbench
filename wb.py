#!/usr/bin/env python3
"""Moon Raven 工作台（只用 Python 自带的库）

一批任务走的路：
  任务表(CSV) --import--> 拼好提示词、挂好参考图
              --preview--> 看整批的提示词、参考图、预计花费      【第一关：等余玥确认】
              --confirm--> 确认
              --run-----> 生成（fake 出占位图；gemini 调 Google 出真图）
              --decide--> 每条：留 / 重做 / 不要，写一句为什么   【第二关：等余玥审】
              --record--> 导出这一批的记录（Markdown）
"重做"的那几条要重新 confirm 才会再生成：每花一次钱都要过第一关。

用法见同目录「说明.md」，或 python wb.py -h
"""
import argparse
import csv
import datetime
import getpass
import json
import os
import pathlib
import sqlite3
import sys

import generators

HERE = pathlib.Path(__file__).resolve().parent
DATA = pathlib.Path(os.environ.get("WB_DATA", HERE / "data"))
OUT = pathlib.Path(os.environ.get("WB_OUT", HERE / "outputs"))
LOCKS = pathlib.Path(os.environ.get("WB_LOCKS", HERE / "locks.json"))
SGT = datetime.timezone(datetime.timedelta(hours=8))

SCHEMA = """
CREATE TABLE IF NOT EXISTS batches(
  id INTEGER PRIMARY KEY, project TEXT, name TEXT, created_at TEXT, source TEXT);
CREATE TABLE IF NOT EXISTS tasks(
  id INTEGER PRIMARY KEY, batch_id INTEGER, seq TEXT, kind TEXT, generator TEXT, model TEXT,
  mode TEXT, ratio TEXT, duration INTEGER, n INTEGER, character TEXT,
  prompt_raw TEXT, prompt_final TEXT, refs TEXT, first_frame TEXT, last_frame TEXT,
  warnings TEXT, est_cost REAL, unit TEXT,
  previewed INTEGER DEFAULT 0, confirmed INTEGER DEFAULT 0,
  status TEXT DEFAULT '待生成');
CREATE TABLE IF NOT EXISTS attempts(
  id INTEGER PRIMARY KEY, task_id INTEGER, n INTEGER, started_at TEXT, finished_at TEXT,
  output_path TEXT, cost REAL, note TEXT, error TEXT,
  decision TEXT, decision_note TEXT, decided_at TEXT);
CREATE TABLE IF NOT EXISTS log(
  id INTEGER PRIMARY KEY, ts TEXT, batch_id INTEGER, task_id INTEGER, event TEXT, detail TEXT);
"""
# 任务状态：待生成 -> 待审 -> 留 / 不要；选"重做"回到 待生成（confirmed 清零）
DECISIONS = {"keep": "留", "redo": "重做", "drop": "不要"}


def now():
    return datetime.datetime.now(SGT).strftime("%Y-%m-%d %H:%M:%S")


def db():
    DATA.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DATA / "workbench.db")
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    # 老数据库补上后来加的列（AI 检查的结果）
    for table, col in [("tasks", "ai_prompt"), ("attempts", "ai_review")]:
        if col not in [r["name"] for r in con.execute(f"PRAGMA table_info({table})")]:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {col} TEXT")
    return con


def log(con, event, detail="", batch_id=None, task_id=None):
    con.execute("INSERT INTO log(ts,batch_id,task_id,event,detail) VALUES(?,?,?,?,?)",
                (now(), batch_id, task_id, event, detail))


def load_locks():
    if LOCKS.exists():
        return json.loads(LOCKS.read_text(encoding="utf-8"))
    return {"projects": {}, "characters": {}, "replace": {}}


def save_locks(data):
    """写回锁定词表。写之前把旧的存一份到「锁定词表备份」，不覆盖历史。"""
    if LOCKS.exists():
        backup = LOCKS.parent / "锁定词表备份"
        backup.mkdir(exist_ok=True)
        stamp = datetime.datetime.now(SGT).strftime("%Y%m%d_%H%M%S_%f")
        (backup / f"locks_{stamp}.json").write_text(LOCKS.read_text(encoding="utf-8"), encoding="utf-8")
    tmp = LOCKS.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, LOCKS)


class Stop(Exception):
    """流程上不允许的操作（比如没确认就生成）。"""


# ---------- 导入：拼提示词、挂参考图、查毛病 ----------

def compose(row, locks, project):
    """返回 (最终提示词, 参考图列表, 警告列表)。"""
    warnings = []
    raw = row["prompt"].strip()
    text = raw
    for bad, good in locks.get("replace", {}).items():
        if bad in text:
            text = text.replace(bad, good["to"])
            warnings.append(f"已把「{bad}」换成「{good['to']}」（{good['why']}）")
    parts = []
    style = locks.get("projects", {}).get(project, {}).get("style")
    if style:
        parts.append(style)
    refs = [r.strip() for r in (row.get("refs") or "").split("|") if r.strip()]
    ref_list = [{"path": r, "from": "这一条的参考图", "status": ""} for r in refs]
    name = (row.get("character") or "").strip()
    if name:
        ch = locks.get("characters", {}).get(name)
        if not ch:
            warnings.append(f"锁定词表里没有「{name}」，这一条没有挂锁定词和基准图")
        else:
            parts.append(ch["lock"])
            for r in ch.get("refs", []):
                ref_list.insert(0, {"path": r["path"], "from": f"{name}的基准图",
                                    "status": r.get("status", "")})
                if r.get("status") != "定稿":
                    warnings.append(f"基准图「{r['path']}」还不是定稿（现在标的是：{r.get('status') or '没标'}）")
    parts.append(text)
    return "\n".join(parts), ref_list, warnings


def resolve(path):
    """任务表里的相对路径，先按当前文件夹找，找不到再按代码文件夹找。"""
    p = pathlib.Path(path)
    if p.is_absolute() or p.exists():
        return p
    return HERE / p


def import_csv(con, csv_path, project, name):
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    return create_batch(con, rows, project, name, pathlib.Path(csv_path).name)


def create_batch(con, rows, project, name, source):
    """建一批。rows 是一条条任务（和任务表的列同名的字典），来自 CSV 或审核页的表单。"""
    rows = [r for r in rows if (r.get("prompt") or "").strip()]
    if not rows:
        raise Stop("没有带提示词的任务")
    if not (project or "").strip() or not (name or "").strip():
        raise Stop("项目名和这一批的名字都要填")
    for r in rows:   # 生成器名先查一遍，写错了整批不建
        generators.get((r.get("generator") or "fake").strip())
    locks = load_locks()
    cur = con.execute("INSERT INTO batches(project,name,created_at,source) VALUES(?,?,?,?)",
                      (project.strip(), name.strip(), now(), source))
    bid = cur.lastrowid
    for i, row in enumerate(rows, 1):
        kind = (row.get("kind") or "image").strip()
        gen_name = (row.get("generator") or "fake").strip()
        gen = generators.get(gen_name)
        final, refs, warnings = compose(row, locks, project.strip())
        first = (row.get("first_frame") or "").strip()
        last = (row.get("last_frame") or "").strip()
        mode = (row.get("mode") or "").strip()
        model = (row.get("model") or "").strip()
        if kind == "video" and mode == "首尾帧" and not (first and last):
            warnings.append("模式是首尾帧，但首帧或尾帧没填")
        if kind == "video" and mode != "首尾帧" and (first or last):
            warnings.append(f"填了首帧/尾帧，但模式写的是「{mode or '空'}」")
        for p in dict.fromkeys([first, last] + [r["path"] for r in refs]):
            if p and not resolve(p).exists():
                warnings.append(f"找不到文件：{p}")
        warnings += gen.check(kind) if hasattr(gen, "check") else []
        same = con.execute(
            "SELECT t.id, t.batch_id, t.seq FROM tasks t WHERE t.prompt_raw=? AND t.batch_id<>? "
            "ORDER BY t.id DESC LIMIT 1", (row["prompt"].strip(), bid)).fetchone()
        if same:
            warnings.append(f"提示词和第 {same['batch_id']} 批第 {same['seq']} 条一字不差，"
                            "确认不是忘了改")
        task = {"kind": kind, "model": model, "duration": int(row.get("duration") or 0) or None,
                "n": int(row.get("n") or 1)}
        est, unit = gen.estimate(task)
        con.execute(
            "INSERT INTO tasks(batch_id,seq,kind,generator,model,mode,ratio,duration,n,character,"
            "prompt_raw,prompt_final,refs,first_frame,last_frame,warnings,est_cost,unit) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (bid, (row.get("seq") or str(i)).strip(), kind, gen_name, model, mode,
             (row.get("ratio") or "").strip(), task["duration"], task["n"],
             (row.get("character") or "").strip(),
             row["prompt"].strip(), final, json.dumps(refs, ensure_ascii=False), first, last,
             json.dumps(warnings, ensure_ascii=False), est, unit))
    log(con, "导入", f"{len(rows)} 条，来自 {source}", bid)
    con.commit()
    return bid


# ---------- 两道关 ----------

def tasks_of(con, bid):
    rows = con.execute("SELECT * FROM tasks WHERE batch_id=? ORDER BY id", (bid,)).fetchall()
    if not rows:
        raise Stop(f"没有第 {bid} 批")
    return rows


def pending(con, bid):
    return [t for t in tasks_of(con, bid) if t["status"] == "待生成"]


def preview(con, bid):
    """第一关的前半：把这一批要生成的东西摆出来，并记下"已预览"。"""
    todo = pending(con, bid)
    con.execute("UPDATE tasks SET previewed=1 WHERE batch_id=? AND status='待生成'", (bid,))
    log(con, "预览", f"{len(todo)} 条待生成", bid)
    con.commit()
    return todo


def spending(con, bid=None):
    """真花的钱（美元，按价目表估）：出图 + AI 检查。占位图的"演示点"不算。"""
    where, args = ("WHERE t.batch_id=?", (bid,)) if bid else ("", ())
    images = con.execute(f"SELECT COALESCE(SUM(a.cost),0) FROM attempts a JOIN tasks t ON t.id=a.task_id "
                         f"{where}{' AND' if where else 'WHERE'} t.unit LIKE '美元%'", args).fetchone()[0]
    ai = 0.0
    for (j,) in con.execute(f"SELECT t.ai_prompt FROM tasks t {where}", args):
        ai += (json.loads(j).get("cost", 0) if j else 0)
    for (j,) in con.execute(f"SELECT a.ai_review FROM attempts a JOIN tasks t ON t.id=a.task_id {where}", args):
        ai += (json.loads(j).get("cost", 0) if j else 0)
    images, ai = round(images, 4), round(ai, 4)
    return {"images": images, "ai": ai, "total": round(images + ai, 4)}


def kept_images(con, bid):
    """这一批标了"留"的图：[(第几条, 文件路径)]。"""
    out = []
    for t in tasks_of(con, bid):
        if t["status"] != "留":
            continue
        a = con.execute("SELECT output_path FROM attempts WHERE task_id=? AND decision='留' "
                        "AND output_path IS NOT NULL ORDER BY n DESC LIMIT 1", (t["id"],)).fetchone()
        if a and pathlib.Path(a["output_path"]).is_file():
            out.append((t["seq"], a["output_path"]))
    return out


def totals(tasks):
    out = {}
    for t in tasks:
        out[t["unit"]] = out.get(t["unit"], 0) + t["est_cost"]
    return out


def confirm(con, bid, who=None):
    who = who or os.environ.get("WB_USER") or getpass.getuser()
    todo = pending(con, bid)
    if not todo:
        raise Stop("这一批没有待生成的任务")
    if any(not t["previewed"] for t in todo):
        raise Stop("还有任务没预览过。先 preview，看过提示词和花费再确认")
    con.execute("UPDATE tasks SET confirmed=1 WHERE batch_id=? AND status='待生成'", (bid,))
    cost = "、".join(f"{v:g} {k}" for k, v in totals(todo).items())
    log(con, "确认生成", f"{who} 确认 {len(todo)} 条，预计 {cost}", bid)
    con.commit()
    return len(todo)


def run(con, bid):
    todo = pending(con, bid)
    if not todo:
        raise Stop("这一批没有待生成的任务")
    if any(not t["confirmed"] for t in todo):
        raise Stop("这一批还没确认。生成会花钱，先 preview 再 confirm")
    batch = con.execute("SELECT * FROM batches WHERE id=?", (bid,)).fetchone()
    folder = OUT / batch["project"] / f"{bid:03d}_{batch['name']}"
    folder.mkdir(parents=True, exist_ok=True)
    done = 0
    for t in todo:
        n = con.execute("SELECT COUNT(*) FROM attempts WHERE task_id=?", (t["id"],)).fetchone()[0] + 1
        base = folder / f"{t['seq']}_{'视频' if t['kind'] == 'video' else '图'}_第{n}次"
        task = dict(t, attempt_n=n)
        started = now()
        try:
            res = generators.get(t["generator"]).generate(task, base)
            con.execute(
                "INSERT INTO attempts(task_id,n,started_at,finished_at,output_path,cost,note) "
                "VALUES(?,?,?,?,?,?,?)",
                (t["id"], n, started, now(), res["path"], res["cost"], res.get("note", "")))
            con.execute("UPDATE tasks SET status='待审', confirmed=0, previewed=0 WHERE id=?", (t["id"],))
            log(con, "生成", f"第 {n} 次，花费 {res['cost']:g} {t['unit']}，{res['path']}", bid, t["id"])
            done += 1
        except Exception as e:  # 一条失败不拖累整批，记下来；它留在"待生成"，要重新确认
            con.execute("INSERT INTO attempts(task_id,n,started_at,finished_at,error) VALUES(?,?,?,?,?)",
                        (t["id"], n, started, now(), str(e)))
            con.execute("UPDATE tasks SET confirmed=0, previewed=0 WHERE id=?", (t["id"],))
            log(con, "生成失败", str(e), bid, t["id"])
        con.commit()
    return done, len(todo)


def decide(con, task_id, decision, note="", who="余玥"):
    if decision not in DECISIONS:
        raise Stop("取舍只能是 keep（留）/ redo（重做）/ drop（不要）")
    t = con.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
    if not t:
        raise Stop(f"没有任务 {task_id}")
    if t["status"] != "待审":
        raise Stop(f"任务 {task_id} 现在是「{t['status']}」，不在待审")
    a = con.execute("SELECT * FROM attempts WHERE task_id=? AND error IS NULL ORDER BY n DESC LIMIT 1",
                    (task_id,)).fetchone()
    word = DECISIONS[decision]
    con.execute("UPDATE attempts SET decision=?, decision_note=?, decided_at=? WHERE id=?",
                (word, note, now(), a["id"]))
    con.execute("UPDATE tasks SET status=? WHERE id=?",
                ("待生成" if decision == "redo" else word, task_id))
    log(con, "审核", f"{who}：{word}" + (f"，{note}" if note else ""), t["batch_id"], task_id)
    con.commit()


def edit_prompt(con, task_id, new_raw):
    """重做之前改提示词。改完要重新预览、确认。"""
    t = con.execute("SELECT t.*, b.project FROM tasks t JOIN batches b ON b.id=t.batch_id WHERE t.id=?",
                    (task_id,)).fetchone()
    if not t or t["status"] != "待生成":
        raise Stop("只能改待生成的任务")
    final, _, _ = compose({"prompt": new_raw, "character": t["character"], "refs": ""},
                          load_locks(), t["project"])
    con.execute("UPDATE tasks SET prompt_raw=?, prompt_final=?, previewed=0, confirmed=0 WHERE id=?",
                (new_raw.strip(), final, task_id))
    log(con, "改提示词", new_raw.strip(), t["batch_id"], task_id)
    con.commit()


# ---------- AI 先看一遍（只给意见，不替人定） ----------

def ai_check_prompts(con, bid, lang="zh"):
    """第一关：让 AI 查这一批还没生成的提示词。返回 (查了几条, 花了多少美元)。"""
    import importlib
    import ai_check
    importlib.reload(ai_check)   # 改了检查规则不用重启
    locks = load_locks()
    todo = pending(con, bid)
    if not todo:
        raise Stop("这一批没有待生成的任务")
    n, spent = 0, 0.0
    for t in todo:
        try:
            res = ai_check.check_prompt(t, locks, lang)
            spent += res.get("cost", 0)
            res["for_prompt"] = t["prompt_raw"]
            log(con, "AI查提示词", ("没看出问题" if res.get("ok") and not res.get("risks") else
                                   "；".join(f"{r['word']}：{r['why']}" for r in res.get("risks", [])))
                + f"（约 {res.get('cost', 0):g} 美元）", bid, t["id"])
            n += 1
        except Exception as e:  # 查不了不影响出图，记下原因
            res = {"error": str(e), "for_prompt": t["prompt_raw"]}
            log(con, "AI查提示词失败", str(e), bid, t["id"])
        con.execute("UPDATE tasks SET ai_prompt=? WHERE id=?", (json.dumps(res, ensure_ascii=False), t["id"]))
        con.commit()
    return n, round(spent, 5)


def ai_apply_rewrite(con, task_id):
    """把 AI 建议的改写用到这一条上（等于改提示词，要重新预览、确认）。"""
    t = con.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
    if not t or not t["ai_prompt"]:
        raise Stop("这一条还没有 AI 的意见")
    rewrite = json.loads(t["ai_prompt"]).get("rewrite", "").strip()
    if not rewrite:
        raise Stop("AI 没有给改写")
    edit_prompt(con, task_id, rewrite)
    log(con, "用了AI的改写", rewrite, t["batch_id"], task_id)
    con.commit()


def ai_review_batch(con, bid, lang="zh"):
    """第二关：让 AI 先看一遍这一批等审的图。返回 (看了几张, 花了多少美元)。"""
    import importlib
    import ai_check
    importlib.reload(ai_check)   # 改了检查规则不用重启
    review = [t for t in tasks_of(con, bid) if t["status"] == "待审"]
    if not review:
        raise Stop("这一批没有等审的图")
    n, spent = 0, 0.0
    for t in review:
        a = con.execute("SELECT * FROM attempts WHERE task_id=? AND output_path IS NOT NULL "
                        "ORDER BY n DESC LIMIT 1", (t["id"],)).fetchone()
        refs = [str(resolve(r["path"])) for r in json.loads(t["refs"])]
        try:
            res = ai_check.review_image(t, a["output_path"], refs, lang)
            spent += res.get("cost", 0)
            log(con, "AI看图", f"第 {a['n']} 次：{res.get('notes', '')}（约 {res.get('cost', 0):g} 美元）",
                bid, t["id"])
            n += 1
        except Exception as e:
            res = {"error": str(e)}
            log(con, "AI看图失败", str(e), bid, t["id"])
        con.execute("UPDATE attempts SET ai_review=? WHERE id=?", (json.dumps(res, ensure_ascii=False), a["id"]))
        con.commit()
    return n, round(spent, 5)


# ---------- 记录 ----------

def record_md(con, bid):
    b = con.execute("SELECT * FROM batches WHERE id=?", (bid,)).fetchone()
    tasks = tasks_of(con, bid)
    lines = [f"# 第 {bid} 批：{b['project']} · {b['name']}", "",
             f"建于 {b['created_at']}（新加坡时间）。任务表：{b['source']}", ""]
    spent = {}
    for t in tasks:
        lines += [f"## 第 {t['seq']} 条（任务 {t['id']}）· {'视频' if t['kind'] == 'video' else '图片'} · 现在：{t['status']}", "",
                  f"- 工具：{t['generator']}" + (f"，模型 {t['model']}" if t["model"] else "")
                  + (f"，模式 {t['mode']}" if t["mode"] else "") + (f"，比例 {t['ratio']}" if t["ratio"] else "")
                  + (f"，{t['duration']} 秒" if t["duration"] else "") + f"，{t['n']} 张" * (t["kind"] != "video"),
                  "- 提示词原话：", ""]
        lines += ["  > " + s for s in t["prompt_final"].split("\n")] + [""]
        refs = json.loads(t["refs"])
        if t["first_frame"]:
            lines.append(f"- 首帧：{t['first_frame']}")
        if t["last_frame"]:
            lines.append(f"- 尾帧：{t['last_frame']}")
        for r in refs:
            lines.append(f"- 参考图：{r['path']}（{r['from']}" + (f"，{r['status']}" if r["status"] else "") + "）")
        for w in json.loads(t["warnings"]):
            lines.append(f"- 提醒：{w}")
        for a in con.execute("SELECT * FROM attempts WHERE task_id=? ORDER BY n", (t["id"],)):
            if a["error"]:
                lines.append(f"- 第 {a['n']} 次（{a['started_at']}）：失败，{a['error']}")
                continue
            spent[t["unit"]] = spent.get(t["unit"], 0) + (a["cost"] or 0)
            verdict = a["decision"] or "还没审"
            if a["decision_note"]:
                verdict += f"——{a['decision_note']}"
            lines.append(f"- 第 {a['n']} 次（{a['started_at']}）：花费 {a['cost']:g} {t['unit']}，"
                         f"文件 {a['output_path']}。{a['note']}。审核：{verdict}")
            if a["ai_review"]:
                r = json.loads(a["ai_review"])
                lines.append(f"  - AI 看图：{r.get('notes') or r.get('error', '')}")
        lines.append("")
    lines += ["## 花费合计", ""] + [f"- {v:g} {k}" for k, v in spent.items()] + ["", "## 流水", ""]
    for l in con.execute("SELECT * FROM log WHERE batch_id=? ORDER BY id", (bid,)):
        lines.append(f"- {l['ts']} {l['event']}" + (f"（任务 {l['task_id']}）" if l["task_id"] else "")
                     + (f"：{l['detail']}" if l["detail"] else ""))
    return "\n".join(lines) + "\n"


# ---------- 命令行 ----------

def show_preview(todo):
    for t in todo:
        print(f"\n[任务 {t['id']}] 第 {t['seq']} 条 · {'视频' if t['kind'] == 'video' else '图片'} · "
              f"{t['generator']} {t['model']} {t['mode']} {t['ratio']} · 预计 {t['est_cost']:g} {t['unit']}")
        print("  提示词：" + t["prompt_final"].replace("\n", "\n          "))
        if t["first_frame"] or t["last_frame"]:
            print(f"  首帧：{t['first_frame'] or '—'}   尾帧：{t['last_frame'] or '—'}")
        for r in json.loads(t["refs"]):
            print(f"  参考图：{r['path']}（{r['from']}）")
        for w in json.loads(t["warnings"]):
            print(f"  ⚠ {w}")
    print("\n这一批预计：" + "、".join(f"{v:g} {k}" for k, v in totals(todo).items())
          + f"（{len(todo)} 条）。没问题就 confirm。")


def main(argv=None):
    p = argparse.ArgumentParser(description="Moon Raven 工作台")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("import", help="导入一张任务表，建一批")
    s.add_argument("csv"); s.add_argument("--project", required=True); s.add_argument("--name", required=True)
    for c, h in [("preview", "第一关：看整批的提示词和花费"), ("confirm", "第一关：确认"),
                 ("run", "生成（要先确认）"), ("record", "导出这一批的记录")]:
        s = sub.add_parser(c, help=h); s.add_argument("batch", type=int)
        if c == "record":
            s.add_argument("-o", "--out")
    s = sub.add_parser("decide", help="第二关：留 / 重做 / 不要")
    s.add_argument("task", type=int); s.add_argument("decision", choices=list(DECISIONS))
    s.add_argument("--note", default="")
    s = sub.add_parser("edit", help="改一条待生成任务的提示词")
    s.add_argument("task", type=int); s.add_argument("prompt")
    sub.add_parser("status", help="所有批次现在到哪了")
    a = p.parse_args(argv)
    con = db()
    try:
        if a.cmd == "import":
            bid = import_csv(con, a.csv, a.project, a.name)
            print(f"建了第 {bid} 批。下一步：python wb.py preview {bid}")
        elif a.cmd == "preview":
            show_preview(preview(con, a.batch))
        elif a.cmd == "confirm":
            print(f"已确认 {confirm(con, a.batch)} 条。下一步：python wb.py run {a.batch}")
        elif a.cmd == "run":
            done, total = run(con, a.batch)
            print(f"生成了 {done}/{total} 条，等审核。")
        elif a.cmd == "decide":
            decide(con, a.task, a.decision, a.note)
            print("记下了。")
        elif a.cmd == "edit":
            edit_prompt(con, a.task, a.prompt)
            print("改了。要重新 preview、confirm。")
        elif a.cmd == "record":
            md = record_md(con, a.batch)
            if a.out:
                pathlib.Path(a.out).write_text(md, encoding="utf-8"); print(f"写到 {a.out}")
            else:
                print(md)
        elif a.cmd == "status":
            for b in con.execute("SELECT * FROM batches ORDER BY id"):
                count = {}
                for t in tasks_of(con, b["id"]):
                    count[t["status"]] = count.get(t["status"], 0) + 1
                print(f"第 {b['id']} 批 {b['project']} · {b['name']}：" + "，".join(f"{k} {v}" for k, v in count.items()))
    except (Stop, KeyError) as e:
        print("停：" + str(e).strip("'\""), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
