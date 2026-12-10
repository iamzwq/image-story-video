# /// script
# requires-python = ">=3.10"
# dependencies = ["edge-tts>=7.2"]
# ///
"""调用生图 API，给这一集画唯一的那张竖版画面（阿里云百炼 / 火山引擎方舟）。

    npm run image -- 001                  还没有画面时出图
    npm run image -- 001 --force          已有画面也重画（会重新收费）
    npm run image -- 001 --provider ark   指定生图平台
    npm run image -- 001 --dry-run        只显示完整的提示词，不调用接口

画面存为 public/episodes/001/image.jpg（1152×2048 竖图），按电影海报的主视觉来画：主体和海报标题（posterTitle）在上半部，
标题由生图模型直接写进画面。提示词是 episode.json 里的 prompt + 海报构图 + 标题 + imageStyle。
被内容审核拦下时，配置了大模型的话会让它改写提示词再试一次，改写后的提示词写回 episode.json。
API Key 等配置写在项目根目录的 .env 里（参考 .env.example）。
"""
from __future__ import annotations

import argparse
import base64
import json
import random
import re
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_episode as be  # noqa: E402
from api_common import ApiError, LLMError, chat, classify_error, download, llm_settings, post_json  # noqa: E402
from envfile import env, load_env  # noqa: E402

# 生图分辨率在 config/defaults.json 的 poster.imageSize：9:16 竖图 1152×2048，约 236 万像素，在 Seedream 按 ≤2.61MP 计费的档位里
GEN_SIZE = be.POSTER_SIZE
# qwen-image-3.0-pro 输出面积 ≤225 万像素按 1K 档计费（0.25 元），超过按 2K 档（0.5 元），所以把尺寸控制在 1K 档以内
QWEN_PRO_1K_PIXELS = 2_250_000
# 2026-11 官网价格（元/张），只用于显示参考费用
PRICES = {
    "doubao-seedream-5-5": 0.13, "doubao-seedream-5-0-pro": 0.30, "doubao-seedream-5-0-flash": 0.12,
    "doubao-seedream-5-0-lite": 0.22, "doubao-seedream-4-5": 0.25, "doubao-seedream-4-0": 0.20,
    "z-image-turbo": 0.10, "qwen-image-2.1-turbo": 0.10, "qwen-image-2.1-pro": 0.25,
    "qwen-image-2.0-pro": 0.50, "qwen-image-2.0": 0.20, "qwen-image-3.0-pro": 0.25, "qwen-image-3.0": 0.18,
}
ALIASES = {
    "bailian": "bailian", "aliyun": "bailian", "dashscope": "bailian", "qwen": "bailian", "z-image": "bailian",
    "ark": "ark", "volc": "ark", "volcengine": "ark", "seedream": "ark", "doubao": "ark", "jimeng": "ark",
}
LABELS = {"bailian": "阿里云百炼", "ark": "火山方舟"}
REWRITE_PROMPT = (
    "下面这条中文出图提示词被生图平台的内容审核拦截了。请改写它：保留画面的主体、场景和时代特征，"
    "去掉或弱化可能被判定为暴力血腥、色情、政治敏感、真实人物肖像、商标版权的描述，换成中性、含蓄的表达。"
    "只输出改写后的提示词本身，40–90 字，不要解释，不要加引号。"
)


def image_kind(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8"):
        return "jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def image_complete(data: bytes) -> bool:
    """校验图片头与尾结构是否完整，防止网络截断保存半张花屏残图。"""
    kind = image_kind(data)
    if kind == "jpeg":
        return data.rstrip(b"\x00").endswith(b"\xff\xd9")
    if kind == "png":
        return b"IEND" in data[-32:]
    if kind == "webp":
        return len(data) >= int.from_bytes(data[4:8], "little") + 8
    return False


@dataclass
class Provider:
    key: str
    model: str
    api_key: str
    base_url: str

    @property
    def label(self) -> str:
        return f"{LABELS[self.key]}（{self.model}）"

    def generate(self, prompt: str, negative: str, size: tuple[int, int]) -> bytes:
        if self.key == "bailian":
            return self._bailian(prompt, negative, size)
        return self._ark(prompt, size)

    def _bailian(self, prompt: str, negative: str, size: tuple[int, int]) -> bytes:
        w, h = size
        if self.model.startswith("qwen-image-3.0-pro") and w * h > QWEN_PRO_1K_PIXELS:
            k = (QWEN_PRO_1K_PIXELS / (w * h)) ** 0.5
            w, h = int(w * k) // 16 * 16, int(h * k) // 16 * 16
        params: dict = {
            "size": f"{w}*{h}",
            "prompt_extend": env("DASHSCOPE_PROMPT_EXTEND", "false").lower() in ("1", "true", "yes"),
        }
        # 千问 2.1 系列不支持负面提示词（3.0 系列和更早的 2.0 等支持）
        if self.model.startswith("qwen-image") and not self.model.startswith("qwen-image-2.1") and negative:
            params["negative_prompt"] = negative[:500]
        payload = {
            "model": self.model,
            "input": {"messages": [{"role": "user", "content": [{"text": prompt[:800]}]}]},
            "parameters": params,
        }
        data = post_json(f"{self.base_url}/api/v1/services/aigc/multimodal-generation/generation", payload, self.api_key)
        if data.get("code"):
            raise classify_error(400, json.dumps(data, ensure_ascii=False))
        try:
            content = data["output"]["choices"][0]["message"]["content"]
            url = next(part["image"] for part in content if part.get("image"))
        except (KeyError, IndexError, TypeError, StopIteration):
            raise ApiError(f"返回结果里没有图片：{json.dumps(data, ensure_ascii=False)[:300]}") from None
        return download(url, validator=image_complete)

    def _ark(self, prompt: str, size: tuple[int, int]) -> bytes:
        payload: dict = {
            "model": self.model,
            "prompt": prompt,
            "size": f"{size[0]}x{size[1]}",
            "response_format": "url",  # 先拿链接再下载：网络不稳定时可以断点续传，不用重新生成
            "watermark": False,  # 默认会在右下角加「AI 生成」水印
        }
        if self.model.startswith("doubao-seedream-5"):
            payload["output_format"] = "jpeg"
        data = post_json(f"{self.base_url}/images/generations", payload, self.api_key)
        if isinstance(data.get("error"), dict):
            raise classify_error(400, json.dumps(data, ensure_ascii=False))
        items = data.get("data") or []
        if not items:
            raise ApiError(f"返回结果里没有图片：{json.dumps(data, ensure_ascii=False)[:300]}")
        item = items[0]
        if isinstance(item.get("error"), dict):
            raise classify_error(400, json.dumps(item, ensure_ascii=False))
        if item.get("b64_json"):
            return base64.b64decode(item["b64_json"])
        if item.get("url"):
            return download(item["url"], validator=image_complete)
        raise ApiError("返回结果里没有图片数据")


def configured_providers(get: Callable[..., str] = env) -> dict[str, Provider]:
    """已经填了 Key 的生图平台。get(变量名, 默认值) 读取配置，默认读环境变量（网页版传入它读到的设置）。
    没填模型和接口地址时用 config/defaults.json 里 imageProviders 的默认值。"""
    found: dict[str, Provider] = {}
    defaults = be.CONFIG["imageProviders"]
    if get("DASHSCOPE_API_KEY"):
        d = defaults["bailian"]
        found["bailian"] = Provider(
            "bailian", get("DASHSCOPE_IMAGE_MODEL", d["model"]), get("DASHSCOPE_API_KEY"),
            get("DASHSCOPE_BASE_URL", d["baseUrl"]).rstrip("/"),
        )
    if get("ARK_API_KEY"):
        d = defaults["ark"]
        found["ark"] = Provider(
            "ark", get("ARK_IMAGE_MODEL", d["model"]), get("ARK_API_KEY"),
            get("ARK_BASE_URL", d["baseUrl"]).rstrip("/"),
        )
    return found


def pick_provider(name: str | None) -> Provider:
    found = configured_providers()
    if not found:
        be.die("还没有配置生图 API Key：把项目根目录的 .env.example 复制为 .env，填写 DASHSCOPE_API_KEY 或 ARK_API_KEY")
    name = (name or env("IMAGE_PROVIDER")).strip().lower()
    if name:
        key = ALIASES.get(name)
        if key is None:
            be.die(f"不认识的生图平台 {name!r}，可选：bailian（阿里云百炼）或 ark（火山方舟）")
        if key not in found:
            var = "DASHSCOPE_API_KEY" if key == "bailian" else "ARK_API_KEY"
            be.die(f"{LABELS[key]} 还没有配置 API Key：请在 .env 里填写 {var}")
        return found[key]
    if len(found) == 1:
        return next(iter(found.values()))
    be.die("两个生图平台都配置了：请在 .env 里设置 IMAGE_PROVIDER=bailian 或 IMAGE_PROVIDER=ark，或运行时加 --provider ark")
    raise AssertionError


def estimate(model: str) -> float | None:
    """单张图的参考价（元）：按模型名最长前缀查表，点和横线视为相同，如 doubao-seedream-5-5-261028 → doubao-seedream-5-5。"""
    norm = model.replace(".", "-")
    best = max((k for k in PRICES if norm.startswith(k.replace(".", "-"))), key=len, default=None)
    return PRICES[best] if best else None


def save_image(data: bytes, folder: Path) -> Path:
    """存成 image.jpg（PNG 转成 JPEG，体积小很多），先写临时文件再替换，最后删掉其他扩展名的旧图。"""
    kind = image_kind(data)
    if kind is None:
        raise ApiError("平台返回的数据不是图片")
    if not image_complete(data):
        raise ApiError("图片数据不完整（可能传输中断），没有保存")
    folder.mkdir(parents=True, exist_ok=True)
    stem = be.IMAGE_STEM
    if kind == "png":
        src = folder / f".{stem}.download.png"
        tmp = folder / f".{stem}.tmp.jpg"
        src.write_bytes(data)
        result = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-q:v", "2", "-f", "image2", str(tmp)],
                                capture_output=True, text=True)
        src.unlink(missing_ok=True)
        if result.returncode != 0:
            tmp.unlink(missing_ok=True)
            raise ApiError(f"PNG 转 JPEG 失败：{result.stderr.strip()[:200]}")
        final = folder / f"{stem}.jpg"
    else:
        tmp = folder / f".{stem}.tmp.bin"
        tmp.write_bytes(data)
        final = folder / f"{stem}.{'jpg' if kind == 'jpeg' else kind}"
    be.replace_file(tmp, final)
    for ext in be.IMAGE_EXTS:
        for old in (folder / f"{stem}{ext}", folder / f"{stem}{ext.upper()}"):
            if old != final and old.exists():
                old.unlink(missing_ok=True)
    return final


def rewrite_prompt(llm: tuple[str, str, str], prompt: str, reason: str) -> str | None:
    """让大模型改写被内容审核拦下的提示词；失败时返回 None。"""
    try:
        text = chat(llm, [{"role": "system", "content": REWRITE_PROMPT},
                          {"role": "user", "content": f"原提示词：{prompt}\n拦截原因：{reason[:200]}"}], timeout=300)
    except (ApiError, LLMError):
        return None
    text = re.sub(r"\s+", "", text).strip("“”\"'「」『』")
    text = re.sub(r"^(?:改写后的?)?提示词[:：]", "", text)
    return text[:300] or None


def generate(provider: Provider, prompt: str, negative: str) -> bytes:
    """出一张图，平台繁忙、限流时等一会儿重试，最多 4 次。"""
    for i in range(4):
        try:
            return provider.generate(prompt, negative, GEN_SIZE)
        except ApiError as err:
            if err.fatal or not err.retry or i == 3:
                raise
            time.sleep(2 ** (i + 1) + random.random())
    raise ApiError("重试次数已用完")


def run(args: argparse.Namespace) -> dict:
    """出图主流程，返回 {"done": 画了没有, "spent": 参考费用, "fixed": 提示词有没有被改写}。一键生成也调用这里。"""
    load_env(be.ROOT)
    ep_dir = be.EPISODES_DIR / args.episode
    path = ep_dir / be.EPISODE_FILE
    result = {"done": False, "spent": 0.0, "fixed": False}
    if not path.exists():
        be.die(f"还没有 {be.rel(path)}：先运行 npm run ai -- {args.episode} 让大模型设计画面")
    data = be.load_episode(path)
    be.validate(data)
    existing = be.find_image(args.episode)
    if existing and not args.force and not args.dry_run:
        print(f"已经有画面了（{existing}），要重画请加 --force")
        return result
    if not str(data.get("prompt") or "").strip():
        be.die(f"episode.json 里还没有画面提示词（prompt）：运行 npm run ai -- {args.episode} 让大模型来写，或者自己填写")
    prompt = be.image_prompt(data)
    negative = be.negative_prompt(data)
    if args.dry_run:
        print(f"提示词：{prompt}\n负面提示词（只有千问生图会用）：{negative}\n尺寸：{GEN_SIZE[0]}×{GEN_SIZE[1]}（未调用接口）")
        return result

    provider = pick_provider(args.provider)
    price = estimate(provider.model)
    print(f"{provider.label}：画 1 张 {GEN_SIZE[0]}×{GEN_SIZE[1]} 的画面" + (f"，约 {price:.2f} 元" if price else "，单价未知"),
          flush=True)
    started = time.time()
    try:
        image = generate(provider, prompt, negative)
    except ApiError as err:
        llm = llm_settings()
        if not (err.moderation and llm):
            be.die(str(err))
        print("被内容审核拦下了，正在让大模型改写提示词后重试…", flush=True)
        new_prompt = rewrite_prompt(llm, str(data.get("prompt")), str(err))
        if not new_prompt:
            be.die(f"{err}\n  大模型没能改写提示词，请自己修改 episode.json 里的 prompt 后重试")
        try:
            image = generate(provider, be.image_prompt({**data, "prompt": new_prompt}), negative)
        except ApiError as err2:
            be.die(f"改写提示词后仍然没有成功：{err2}")
        # 重新读取最新的 episode.json 再写回，避免覆盖出图期间的其他改动
        latest = be.load_episode(path)
        latest["prompt"] = new_prompt
        be.write_json(path, latest)
        result["fixed"] = True
        print(f"改写后的提示词已写回 episode.json：{new_prompt}")
    try:
        saved = save_image(image, ep_dir)
    except ApiError as err:
        be.die(str(err))
    title = be.poster_title(data)
    be.write_image_meta(args.episode, saved, title)
    result.update(done=True, spent=price or 0.0)
    print(f"已保存 {be.rel(saved)}（{time.time() - started:.0f} 秒）", flush=True)
    if title:
        print(f"图里画着标题「{title}」，请看一眼字有没有写错；写错了就重画（npm run image -- {args.episode} --force）")
    if getattr(args, "rebuild", True):
        be.build(args.episode, verbose=False)
        print(f"下一步：npm run dev 预览（刷新浏览器即可看到新画面），满意后 npm run render -- {args.episode}")
    return result


def main() -> None:
    be.fix_stdio()
    parser = argparse.ArgumentParser(description="调用生图 API 给这一集画竖版画面")
    parser.add_argument("episode", help="集数编号，例如 001")
    parser.add_argument("--provider", help="生图平台：bailian（阿里云百炼）或 ark（火山方舟），默认读 .env 的 IMAGE_PROVIDER")
    parser.add_argument("--force", action="store_true", help="已有画面也重画（会重新收费）")
    parser.add_argument("--dry-run", action="store_true", help="只显示完整的提示词，不调用接口")
    args = parser.parse_args()
    be.check_episode_id(args.episode)
    run(args)


if __name__ == "__main__":
    main()
