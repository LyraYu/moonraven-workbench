"""页面的中英切换。

页面代码照常写中文。切到英文时，整页 HTML 出来以后再按下面的表换成英文。
用户自己写的东西（提示词、项目名、角色名、AI 的回答）由 review_server.e() 包上记号，换的时候跳过，
所以不会被误改。系统自己的话（提醒、报错、状态）不包记号，按表翻译。

The page code is written in Chinese. In English mode the finished HTML is translated with the tables
below. Text the user wrote (prompts, names, AI answers) is wrapped in marker characters by
review_server.e() and is never touched.
"""
import re
import threading

P0, P1 = "", ""          # 用户内容的起止记号 / markers around user content
CJK = re.compile(r"[　-〿一-鿿＀-￯]")
LANGS = ("zh", "en")
_state = threading.local()


def set_lang(lang):
    _state.lang = lang if lang in LANGS else "zh"


def lang():
    return getattr(_state, "lang", "zh")


STATUS_EN = {"待生成": "to generate", "待审": "to review", "留": "kept", "不要": "dropped", "重做": "redo"}

# 先换带数字、带用户词的句子，再换固定句子（长的在前），最后换中文标点。
def _q(n):
    """把第 n 组（用户写的词）加上引号并包上记号，后面的翻译不会动它。"""
    return f"“{P0}\\{n}{P1}”"


def _raw(n):
    return f"{P0}\\{n}{P1}"


PATTERNS = [
    (r"(一共|这一批)约花了 ([\d.]+) 美元（出图 ([\d.]+)，AI 检查 ([\d.]+)）。按 Google 价目表估算，实际以 Google 账单为准。",
     lambda m: (("Spent so far" if m.group(1) == "一共" else "This batch cost") +
                f": about ${m.group(2)} (images ${m.group(3)}, AI checks ${m.group(4)}). "
                "Estimated from Google's price list; your Google bill is what counts.")),
    (r"没有第 (\d+) 批", r"There is no batch \1"),
    (r"第 (\d+) 次生成失败：", r"Attempt \1 failed: "),
    (r"AI 看图（第 (\d+) 次）", r"AI image check (attempt \1)"),
    (r"第 (\d+) 次：", r"Attempt \1: "),
    (r"第 (\d+) 次", r"Attempt \1"),
    (r"第一关：这 (\d+) 条要生成，预计 ", r"Gate 1: \1 to generate, est. "),
    (r"第二关：(\d+) 条等你看", r"Gate 2: \1 waiting for your review"),
    (r"第 (<span class=num>\d+</span>) 条", r"Item \1"),
    (r"提示词和第 (\d+) 批第 (\S+?) 条一字不差，确认不是忘了改",
     r"Same prompt as batch \1, item \2. Make sure you didn't forget to change it"),
    (r"第 (\d+) 批", r"Batch \1"),
    (r"第 (\S+?) 条", r"Item \1"),
    (r"(\d+) 秒", r"\1 s"),
    (r"(\d+) 张", lambda m: f"{m.group(1)} image" + ("" if m.group(1) == "1" else "s")),
    (r"已把「(.+?)」换成「(.+?)」（(.+?)）", f"Replaced {_q(1)} with {_q(2)}: {_q(3)}"),
    (r"锁定词表里没有「(.+?)」，这一条没有挂锁定词和基准图",
     f"{_q(1)} is not in the lock list, so no lock words or base images were added"),
    (r"基准图「(.+?)」还不是定稿（现在标的是：(.+?)）", f"Base image {_q(1)} is not final yet (marked: \\2)"),
    (r"填了首帧/尾帧，但模式写的是「(.*?)」", f"First/last frame given, but the mode is {_q(1)}"),
    (r"角色「(.+?)」没有锁定词", f"Character {_q(1)} has no lock words"),
    (r"替换词「(.+?)」没写换成什么", f"Replacement {_q(1)} has nothing to replace it with"),
    (r"没有叫「(.+?)」的生成器。现在有：", f"No generator called {_q(1)}. Available: "),
    (r"项目名重复：([^<]+)", f"Duplicate project name: {_q(1)}"),
    (r"角色名重复：([^<]+)", f"Duplicate character name: {_q(1)}"),
    (r"没有任务 (\d+)", r"There is no task \1"),
    (r"任务 (\d+) 现在是「(.+?)」，不在待审", r"Task \1 is “\2”, not waiting for review"),
    (r"Google 返回 (\d+)：", r"Google returned \1: "),
    (r"找不到文件：([^<]+)", f"File not found: {_raw(1)}"),
    (r"参考图找不到：([^<]+)", f"Reference not found: {_raw(1)}"),
    (r"参考图格式不支持：([^<]+)", f"Unsupported reference format: {_raw(1)}"),
    (r"参考图只收 png / jpg / webp：([^<]+)", f"References must be png / jpg / webp: {_raw(1)}"),
    (r"([^\s（(<>“]+?)的基准图", f"base image of {_q(1)}"),
]

PHRASES = {
    # 顶栏 / header
    "· Moon Raven 工作台": "· Moon Raven Workbench",
    "设置": "Settings",
    # 首页 / index
    "所有批次": "All batches",
    "生成器选 gemini 的出真图、花真钱；选 fake 的出占位图。":
        "The gemini generator makes real images and costs real money; fake makes placeholders. ",
    "每一批先过第一关（看提示词和花费），出完再过第二关（留、重做、不要）。":
        "Each batch passes two gates: first you check the prompts and the cost, then you review the images "
        "(keep, redo, drop).",
    "锁定词表（画风、角色、替换词）": "Lock list (styles, characters, replacements)",
    "还没有批次。点上面的「新建一批」。": "No batches yet. Click “New batch” above.",
    "还没有批次": "No batches yet",
    "一共花了": "Spent so far",
    "其中 AI 检查": "of which AI checks",
    "出图": "images",
    # 一条 / one item
    "首帧：": "First frame: ", "尾帧：": "Last frame: ", "参考图：": "Reference: ",
    "这一条的参考图": "added to this item",
    "还没生成": "Not generated yet",
    "（没出图；要重试，回到上面重新确认）": " (no image; to try again, confirm again above)",
    "AI 查提示词": "AI prompt check", "没查成，": "Check failed: ",
    "提示词改过了，上次的意见是针对旧版的，要的话再查一遍。":
        "The prompt changed after the last check. Run the check again if you want.",
    "没看出容易画错的地方": "Nothing likely to be drawn wrong",
    "建议改成：": "Suggested rewrite: ", "用这个改写": "Use this rewrite",
    "AI 看图": "AI image check", "没看成，": "Check failed: ",
    "有没对上的地方": "Some things don't match", "对上了": "Matches",
    "为什么（会记进这一批的记录）": "Why? (saved to this batch's record)",
    "改这一条的提示词": "Change this prompt",
    "首尾帧": "first/last frame", "视频": "video", "图片": "image", "· 预计": "· est.", "美元(估)": "USD (est.)", "美元（估）": "USD (est.)", "美元": "USD", "演示点": "demo points",
    # 一批 / batch
    "先看下面每一条的提示词、参考图和提醒。确认之后才会生成；真图一张要等十几秒到一分钟，点了之后页面会转一会儿。":
        "Check each prompt, reference and warning below. Nothing is generated until you confirm. "
        "A real image takes 10 to 60 seconds, so the page will load for a while.",
    "确认，开始生成": "Confirm and generate",
    "先让 AI 查一遍提示词（每条约 0.0005 美元）": "Ask AI to check the prompts first (about $0.0005 each)",
    "只给意见，用不用由你定；查提示词不会出图。": "only gives advice; you decide. Checking prompts makes no images.",
    "每条选 留 / 重做 / 不要，写一句为什么。": "For each one, choose keep / redo / drop and write one line on why.",
    "先让 AI 看一遍这批图（每张约 0.001 美元）": "Ask AI to look at these images first (about $0.001 each)",
    "对照提示词和角色基准图，说哪里没对上；留不留还是你定。":
        "compares each image with its prompt and character base images and says what doesn't match. "
        "You still decide what to keep.",
    "这一批审完了": "This batch is fully reviewed",
    "导出留下的图": "Download kept images",
    "← 所有批次": "← All batches", "建于": "Created", "这一批的记录": "Batch record",
    # 新建一批 / new batch
    "这一张要画什么（画风句和角色锁定词会自动加在前面）":
        "What should this image show? (The style line and character lock words are added in front automatically)",
    "（新项目，填右边）": "(new project, type on the right)",
    "新项目名": "New project name", "这一批的名字": "Batch name",
    "比如：女科角色立绘第一轮": "e.g. Character sheets, round 1",
    "选了项目，项目的画风句会加在每条提示词前面；选了角色，角色的锁定词和基准图会自动挂上。":
        "The project's style line goes in front of every prompt. If you pick a character, its lock words and "
        "base images are added too. ",
    "建好之后先到第一关看提示词和花费，确认了才会出图。要加项目画风或新角色，去":
        "After you create the batch, Gate 1 shows the prompts and the cost; nothing is generated until you "
        "confirm. To add a project style or a new character, go to the ",
    "加一条": "Add item", "建好这一批，去第一关": "Create batch and go to Gate 1",
    "或者导入一张任务表": "Or import a task sheet", "任务表 CSV": "Task sheet (CSV)", "导入": "Import",
    "（真图）": " (real)", "（占位图）": " (placeholder)",
    "张数": "Count", "比例": "Ratio", "生成器": "Generator",
    # 锁定词表 / lock list
    "已保存。": "Saved.", "旧版本存进了「锁定词表备份」文件夹。": "The old version was copied to the backup folder.",
    "这个项目每条提示词前面都会加的画风句": "The style line added in front of every prompt in this project",
    "找不到文件": "File not found",
    "从这个角色拿掉": "Remove from this character",
    "角色名": "Character name", "新角色名": "New character name", "项目名": "Project name",
    "锁定词：每次都逐字加进提示词的外形描述": "Lock words: the look, added word for word to every prompt",
    "加基准图": "Add base images", "新图的状态": "Status of new images",
    "容易出错的词": "Word that goes wrong", "换成": "Replace with",
    "为什么（会显示在提醒里）": "Why (shown in the warnings)",
    "改完点最下面的「保存」。要删掉一个项目、角色或替换词，把它的名字清空再保存。":
        "Click “Save” at the bottom when you are done. To delete a project, character or replacement, "
        "clear its name and save. ",
    "每次保存前，旧的版本会自动备份。": "The old version is backed up every time you save.",
    "项目画风": "Project styles", "替换词": "Replacements",
    "提示词里出现左边的词，导入时自动换成右边的，并在第一关提醒。":
        "When a prompt contains the word on the left, it is replaced with the word on the right, "
        "and Gate 1 tells you.",
    "定稿": "Final", "试验": "Trial", "没标": "not marked", "手动加的替换": "added by hand",
    # 设置 / settings
    "Gemini 密钥": "Gemini API key",
    "已设置，结尾是": "Set, ending in",
    "还没设置。没有密钥也能用 fake 生成器试流程，出真图要密钥。":
        "Not set. You can try the whole flow with the fake generator; real images need a key.",
    "密钥在 Google AI Studio 免费申请：": "Get a key for free in Google AI Studio: ",
    "出图按张收费，大约 0.04 美元一张；用之前先在 Google 那边设好预算上限。":
        "Images are paid per image, about $0.04 each. Set a budget limit on Google's side first.",
    "粘贴新的密钥": "Paste a new key",
    "密钥只存在这台电脑上代码文件夹里的 .env 文件，不会上传。":
        "The key is saved only in the .env file in the program folder on this computer. It is never uploaded.",
    "保存密钥": "Save key", "密钥已保存。": "Key saved.",
    "界面语言": "Language",
    "密钥不能有空格，也不能是空的": "The key can't be empty or contain spaces",
    # 报错 / errors
    "停": "Stopped", "回去": "Back",
    "没有带提示词的任务": "No task has a prompt",
    "项目名和这一批的名字都要填": "Fill in both the project and the batch name",
    "模式是首尾帧，但首帧或尾帧没填": "The mode is first/last frame, but a frame is missing",
    "gemini 生成器只出图片，视频这一条会生成失败": "The gemini generator only makes images; this video item will fail",
    "这一批没有待生成的任务": "This batch has nothing to generate",
    "这一批没有等审的图": "This batch has no images waiting for review",
    "只能改待生成的任务": "Only items that are not generated yet can be changed",
    "这一条还没有 AI 的意见": "This item has no AI advice yet",
    "AI 没有给改写": "AI did not suggest a rewrite",
    "没有找到 GEMINI_API_KEY：在代码文件夹里放一个 .env，写一行 GEMINI_API_KEY=你的key":
        "No Gemini API key yet. Add one in Settings.",
    "连不上 Google：": "Can't reach Google: ",
    "gemini 生成器只出图片": "The gemini generator only makes images",
    "Google 没有出图：": "Google returned no image: ",
    "AI 检查没有结果：": "The AI check returned nothing: ",
    "没有返回可读的结果": "no readable answer",
    "这张图打不开，或者不是 png / jpg / webp": "This image can't be opened, or is not png / jpg / webp",
    # 短词放最后 / short words last
    "新建一批": "New batch", "锁定词表": "Lock list", "批次": "Batches", "工作台": "Workbench",
    "参考图": "References", "角色": "Character", "项目": "Project", "状态": "Status", "无": "None",
    "保存": "Save", "留": "Keep", "重做": "Redo", "不要": "Drop",
}
PUNCT = {"（": " (", "）": ")", "：": ": ", "，": ", ", "。": ". ", "；": "; ", "、": ", ",
         "「": "“", "」": "”", "——": " — ", "　": "   "}

_PATTERNS = [(re.compile(p), r) for p, r in PATTERNS]
_PHRASES = sorted(PHRASES.items(), key=lambda kv: -len(kv[0]))
_SPLIT = re.compile(f"({P0}.*?{P1})", re.S)


def protect(text):
    """包住用户写的内容（只在含中文时需要）。"""
    return f"{P0}{text}{P1}" if CJK.search(text) else text


def _phrases(chunk):
    for zh, en in _PHRASES:
        chunk = chunk.replace(zh, en)
    for zh, en in PUNCT.items():
        chunk = chunk.replace(zh, en)
    return chunk


def _en(chunk):
    """先套句式（用户的词会被包上记号），再换固定说法；包了记号的部分不动。"""
    for rx, rep in _PATTERNS:
        chunk = rx.sub(rep, chunk)
    return "".join(p if p.startswith(P0) else _phrases(p) for p in _SPLIT.split(chunk))


def translate(html, to=None):
    """整页换语言，并去掉记号。"""
    to = to or lang()
    if to == "zh":
        return html.replace(P0, "").replace(P1, "")
    out = "".join(p if p.startswith(P0) else _en(p) for p in _SPLIT.split(html))
    return out.replace(P0, "").replace(P1, "")


def leftovers(html):
    """英文模式下还没翻到的中文（测试用）。"""
    parts = _SPLIT.split(html)
    text = "".join(_SPLIT.sub("", _en(p)) for p in parts if not p.startswith(P0))
    return sorted({m for m in re.findall(r"[^\x00-\x7f—×]+", text) if CJK.search(m)})
