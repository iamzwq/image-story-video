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
import dataclasses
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
from build_episode import build  # noqa: E402
from core.cli import run_cli, UserError  # noqa: E402
from core.episode_json import load_episode, read_episode  # noqa: E402
from core.fsutil import atomic_output, write_json  # noqa: E402
from core.image_files import find_image, write_image_meta  # noqa: E402
from core.poster import image_prompt, negative_prompt, POSTER_SIZE  # noqa: E402
from core.project import (  # noqa: E402
    check_episode_id, CONFIG, EPISODE_FILE, EPISODES_DIR, IMAGE_EXTS, IMAGE_STEM, rel, ROOT,
)
from core.api_common import ApiError, LLMError, chat, classify_error, download, llm_settings, post_json  # noqa: E402
from core.envfile import env, load_env  # noqa: E402

# 生图分辨率在 config/defaults.json 的 poster.imageSize：9:16 竖图 1152×2048，约 236 万像素，在 Seedream 按 ≤2.61MP 计费的档位里
GEN_SIZE = POSTER_SIZE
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
# 各平台的显示名、.env 里的变量名、默认模型和接口地址
PROVIDERS: dict[str, dict] = CONFIG["imageProviders"]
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
        return f"{PROVIDERS[self.key]['label']}（{self.model}）"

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
    变量名和没填模型、接口地址时的默认值都在 config/defaults.json 的 imageProviders。"""
    found: dict[str, Provider] = {}
    for key, p in PROVIDERS.items():
        api_key = get(p["keyVar"])
        if api_key:
            found[key] = Provider(key, get(p["modelVar"], p["models"][0]), api_key, get(p["urlVar"], p["baseUrl"]).rstrip("/"))
    return found


class NoProvider(Exception):
    """选不出生图平台。reason：none 一个都没配置、unknown 不认识的平台名、missing 指定的平台没填 Key、ambiguous 配了两个但没指定。"""

    def __init__(self, reason: str, name: str = "", key: str = "") -> None:
        super().__init__(reason)
        self.reason, self.name, self.key = reason, name, key

    def describe(self, templates: dict[str, str]) -> str:
        """按调用方自己的说法写出原因，模板里可以用 {name}（写错的平台名）、{label}、{var}（没填 Key 的平台和它的变量名）。"""
        p = PROVIDERS.get(self.key, {})
        return templates[self.reason].format(name=self.name, label=p.get("label", ""), var=p.get("keyVar", ""))


def select_provider(found: dict[str, Provider], name: str) -> Provider:
    """按名字（可以是别名）从已经填了 Key 的平台里选一个；没指定时只有一个可用的就用它。
    命令行和网页共用这套规则，选不出来时抛出 NoProvider，由各自的调用方说明怎么解决。"""
    if not found:
        raise NoProvider("none")
    name = name.strip().lower()
    if name:
        key = ALIASES.get(name)
        if key is None:
            raise NoProvider("unknown", name=name)
        if key not in found:
            raise NoProvider("missing", key=key)
        return found[key]
    if len(found) == 1:
        return next(iter(found.values()))
    raise NoProvider("ambiguous")


CLI_NO_PROVIDER = {
    "none": "还没有配置生图 API Key：把项目根目录的 .env.example 复制为 .env，填写 DASHSCOPE_API_KEY 或 ARK_API_KEY",
    "unknown": "不认识的生图平台 {name!r}，可选：bailian（阿里云百炼）或 ark（火山方舟）",
    "missing": "{label} 还没有配置 API Key：请在 .env 里填写 {var}",
    "ambiguous": "两个生图平台都配置了：请在 .env 里设置 IMAGE_PROVIDER=bailian 或 IMAGE_PROVIDER=ark，或运行时加 --provider ark",
}


def pick_provider(name: str | None) -> Provider:
    try:
        return select_provider(configured_providers(), name or env("IMAGE_PROVIDER"))
    except NoProvider as err:
        raise UserError(err.describe(CLI_NO_PROVIDER)) from None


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
    stem = IMAGE_STEM
    final = folder / f"{stem}.{'jpg' if kind in ('png', 'jpeg') else kind}"
    with atomic_output(final) as tmp:
        if kind == "png":
            src = folder / f".{stem}.download.png"
            src.write_bytes(data)
            try:
                result = subprocess.run(
                    ["ffmpeg", "-v", "error", "-y", "-i", str(src), "-q:v", "2", "-f", "image2", str(tmp)],
                    capture_output=True, text=True)
            finally:
                src.unlink(missing_ok=True)
            if result.returncode != 0:
                raise ApiError(f"PNG 转 JPEG 失败：{result.stderr.strip()[:200]}")
        else:
            tmp.write_bytes(data)
    for ext in IMAGE_EXTS:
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


def run(episode: str, *, provider_name: str | None = None, force: bool = False, dry_run: bool = False,
        rebuild: bool = True) -> dict:
    """出图主流程，返回 {"done": 画了没有, "spent": 参考费用, "fixed": 提示词有没有被改写}。一键生成也调用这里。
    rebuild：画好以后更新时间线（一键生成接下来要导出，导出前本来就会更新，所以传 False）。"""
    load_env(ROOT)
    ep_dir = EPISODES_DIR / episode
    path = ep_dir / EPISODE_FILE
    result = {"done": False, "spent": 0.0, "fixed": False}
    if not path.exists():
        raise UserError(f"还没有 {rel(path)}：先运行 npm run ai -- {episode} 让大模型设计画面")
    ep = read_episode(path)
    existing = find_image(episode)
    if existing and not force and not dry_run:
        print(f"已经有画面了（{existing}），要重画请加 --force")
        return result
    if not ep.prompt:
        raise UserError(f"episode.json 里还没有画面提示词（prompt）：运行 npm run ai -- {episode} 让大模型来写，或者自己填写")
    prompt = image_prompt(ep)
    negative = negative_prompt(ep)
    if dry_run:
        print(f"提示词：{prompt}\n负面提示词（只有千问生图会用）：{negative}\n尺寸：{GEN_SIZE[0]}×{GEN_SIZE[1]}（未调用接口）")
        return result

    provider = pick_provider(provider_name)
    price = estimate(provider.model)
    print(f"{provider.label}：画 1 张 {GEN_SIZE[0]}×{GEN_SIZE[1]} 的画面" + (f"，约 {price:.2f} 元" if price else "，单价未知"),
          flush=True)
    started = time.time()
    try:
        image = generate(provider, prompt, negative)
    except ApiError as err:
        llm = llm_settings()
        if not (err.moderation and llm):
            raise UserError(str(err)) from None
        print("被内容审核拦下了，正在让大模型改写提示词后重试…", flush=True)
        new_prompt = rewrite_prompt(llm, ep.prompt, str(err))
        if not new_prompt:
            raise UserError(f"{err}\n  大模型没能改写提示词，请自己修改 episode.json 里的 prompt 后重试")
        try:
            image = generate(provider, image_prompt(dataclasses.replace(ep, prompt=new_prompt)), negative)
        except ApiError as err2:
            raise UserError(f"改写提示词后仍然没有成功：{err2}") from None
        # 重新读取最新的 episode.json 再写回，避免覆盖出图期间的其他改动
        latest = load_episode(path)
        latest["prompt"] = new_prompt
        write_json(path, latest)
        result["fixed"] = True
        print(f"改写后的提示词已写回 episode.json：{new_prompt}")
    try:
        saved = save_image(image, ep_dir)
    except ApiError as err:
        raise UserError(str(err)) from None
    title = ep.poster_title
    write_image_meta(episode, saved, title)
    result.update(done=True, spent=price or 0.0)
    print(f"已保存 {rel(saved)}（{time.time() - started:.0f} 秒）", flush=True)
    if title:
        print(f"图里画着标题「{title}」，请看一眼字有没有写错；写错了就重画（npm run image -- {episode} --force）")
    if rebuild:
        build(episode, verbose=False)
        print(f"下一步：npm run dev 预览（刷新浏览器即可看到新画面），满意后 npm run render -- {episode}")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="调用生图 API 给这一集画竖版画面")
    parser.add_argument("episode", help="集数编号，例如 001")
    parser.add_argument("--provider", help="生图平台：bailian（阿里云百炼）或 ark（火山方舟），默认读 .env 的 IMAGE_PROVIDER")
    parser.add_argument("--force", action="store_true", help="已有画面也重画（会重新收费）")
    parser.add_argument("--dry-run", action="store_true", help="只显示完整的提示词，不调用接口")
    args = parser.parse_args()
    check_episode_id(args.episode)
    run(args.episode, provider_name=args.provider, force=args.force, dry_run=args.dry_run)


if __name__ == "__main__":
    run_cli(main)
