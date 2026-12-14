"""生成器：工作台上的"按钮"。

每个生成器只做两件事：
  estimate(task) -> 这一条预计花多少（数字, 单位）
  generate(task, out_path_without_ext) -> {"path": 实际文件路径, "cost": 实际花费, "note": 备注}

现在有两个：
  fake   不联网、不花钱，返回一张占位图（SVG）。自查和演示用。
  gemini 调 Google 的 Gemini 出图接口，出真图，花真钱。
密钥不写在代码里：从环境变量 GEMINI_API_KEY 读，没有就读代码文件夹里的 .env。
"""
import base64
import html
import json
import os
import pathlib
import urllib.error
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
RATIOS = {"16:9": (640, 360), "9:16": (360, 640), "1:1": (480, 480),
          "4:3": (560, 420), "3:4": (420, 560)}


class FakeGenerator:
    name = "fake"
    unit = "演示点"
    # 价格只为演示"先预览花费"这一关。数字照 12-11 即梦网页版的积分：
    # 出图一次 4 张 16 积分（每张 4），5 秒视频 30 积分（每秒 6）。不是任何 API 的真实价格。
    price_image_each = 4
    price_video_per_sec = 6

    def estimate(self, task):
        if task["kind"] == "video":
            return self.price_video_per_sec * (task["duration"] or 5), self.unit
        return self.price_image_each * (task["n"] or 1), self.unit

    def generate(self, task, out_base):
        w, h = RATIOS.get(task["ratio"] or "16:9", (640, 360))
        lines = [
            f"占位图 · 任务 {task['id']} · 第 {task['attempt_n']} 次",
            f"{'视频' if task['kind'] == 'video' else '图片'} · {task['generator']}"
            f"{' / ' + task['model'] if task['model'] else ''}"
            f"{' · ' + task['mode'] if task['mode'] else ''} · {task['ratio'] or '16:9'}"
            + (f" · {task['duration']} 秒" if task["kind"] == "video" else f" · {task['n']} 张"),
        ]
        prompt = task["prompt_final"]
        for i in range(0, min(len(prompt), 26 * 5), 26):
            lines.append(prompt[i:i + 26])
        text = "".join(
            f'<text x="20" y="{34 + 24 * i}" font-size="{16 if i < 2 else 14}" '
            f'fill="{"#1f2b46" if i < 2 else "#6b7590"}">{html.escape(s)}</text>'
            for i, s in enumerate(lines))
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
               f'viewBox="0 0 {w} {h}" font-family="serif">'
               f'<rect width="{w}" height="{h}" fill="#eaf2f3"/>'
               f'<rect x="6" y="6" width="{w - 12}" height="{h - 12}" fill="none" '
               f'stroke="#4fa8c4" stroke-dasharray="6 5"/>{text}</svg>')
        path = pathlib.Path(str(out_base) + ".svg")
        path.write_text(svg, encoding="utf-8")
        cost, _ = self.estimate(task)
        return {"path": str(path), "cost": cost, "note": "假生成器的占位图，没有调用任何接口"}


def api_key():
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    env = HERE / ".env"
    if not key and env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("GEMINI_API_KEY="):
                key = line.split("=", 1)[1].strip().strip('"').strip("'")
    if not key:
        raise RuntimeError("没有找到 GEMINI_API_KEY：在代码文件夹里放一个 .env，写一行 GEMINI_API_KEY=你的key")
    return key


GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


def call_gemini(model, body, timeout=180):
    """调一次 Gemini generateContent，返回解析好的 JSON。Google 报错时抛出带原话的 RuntimeError。"""
    req = urllib.request.Request(
        GEMINI_ENDPOINT.format(model=model), data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key()})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        try:
            detail = json.loads(detail)["error"]["message"]
        except (ValueError, KeyError, TypeError):
            pass
        raise RuntimeError(f"Google 返回 {e.code}：{detail}") from None
    except urllib.error.URLError as e:
        raise RuntimeError(f"连不上 Google：{e.reason}") from None


class GeminiImageGenerator:
    """Gemini 出图（generateContent 接口）。一次调用出一张；n 张就调 n 次。

    价格是按 Google 价目表估的每张美元价，用来过第一关；实际扣费以 Google 账单为准。
    """
    name = "gemini"
    unit = "美元(估)"
    default_model = "gemini-2.5-flash-image"
    price_each = {"gemini-2.5-flash-image": 0.039}
    price_unknown = 0.07          # 价目表里没列的模型，先按这个估
    mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
    ext = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}

    def check(self, kind):
        return ["gemini 生成器只出图片，视频这一条会生成失败"] if kind == "video" else []

    def estimate(self, task):
        model = task.get("model") or self.default_model
        return round(self.price_each.get(model, self.price_unknown) * (task["n"] or 1), 3), self.unit

    def _parts(self, task):
        parts = [{"text": task["prompt_final"]}]
        for r in json.loads(task["refs"] or "[]"):
            p = pathlib.Path(r["path"])
            if not p.is_absolute() and not p.exists():
                p = HERE / p
            if not p.exists():
                raise RuntimeError(f"参考图找不到：{r['path']}")
            mt = self.mime.get(p.suffix.lower())
            if not mt:
                raise RuntimeError(f"参考图格式不支持：{r['path']}")
            parts.append({"inline_data": {"mime_type": mt,
                                          "data": base64.b64encode(p.read_bytes()).decode()}})
        return parts

    def _call(self, model, body):
        return call_gemini(model, body)

    def generate(self, task, out_base):
        if task["kind"] == "video":
            raise RuntimeError("gemini 生成器只出图片")
        model = task["model"] or self.default_model
        body = {"contents": [{"parts": self._parts(task)}],
                "generationConfig": {"responseModalities": ["IMAGE"]}}
        if task["ratio"]:
            body["generationConfig"]["imageConfig"] = {"aspectRatio": task["ratio"]}
        n = task["n"] or 1
        paths = []
        for i in range(n):
            data = self._call(model, body)
            img = None
            for cand in data.get("candidates", []):
                for part in (cand.get("content") or {}).get("parts", []):
                    blob = part.get("inlineData") or part.get("inline_data")
                    if blob and blob.get("data"):
                        img = blob
                        break
                if img:
                    break
            if not img:
                reason = (data.get("promptFeedback") or {}).get("blockReason") or \
                    ", ".join(c.get("finishReason", "") for c in data.get("candidates", [])) or "没有返回图片"
                raise RuntimeError(f"Google 没有出图：{reason}")
            suffix = f"_{i + 1}" if n > 1 else ""
            mt = img.get("mimeType") or img.get("mime_type") or "image/png"
            path = pathlib.Path(str(out_base) + suffix + self.ext.get(mt, ".png"))
            path.write_bytes(base64.b64decode(img["data"]))
            paths.append(path)
        cost, _ = self.estimate(task)
        note = f"Gemini {model}" + (f"，共 {n} 张：" + "、".join(p.name for p in paths) if n > 1 else "")
        return {"path": str(paths[0]), "cost": cost, "note": note}


REGISTRY = {"fake": FakeGenerator(), "gemini": GeminiImageGenerator()}


def get(name):
    if name not in REGISTRY:
        raise KeyError(f"没有叫「{name}」的生成器。现在有：{', '.join(REGISTRY)}")
    return REGISTRY[name]
