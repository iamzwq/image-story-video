"""设置页：读写项目根目录的 .env（大模型和生图平台的 API Key 等），检查各项是否就绪。"""
from __future__ import annotations

import os
import re
import shutil
import time

import gen_image as gi
from core.api_common import LLM_VARS, ApiError, LLMError, chat, chat_endpoint
from core.envfile import read_env
from core.fsutil import atomic_output
from core.project import DATA_DIR, ROOT, data_dir

from .errors import HttpError

ENV_FILE = ROOT / ".env"
ENV_EXAMPLE = ROOT / ".env.example"

# 设置页能改的 .env 项：大模型三项、默认生图平台，加上每个生图平台的 Key、模型和接口地址（变量名见 gi.PROVIDERS）
SETTING_KEYS = (*LLM_VARS, "IMAGE_PROVIDER",
                *(p[var] for p in gi.PROVIDERS.values() for var in ("keyVar", "modelVar", "urlVar")))
SECRET_KEYS = {"LLM_API_KEY", *(p["keyVar"] for p in gi.PROVIDERS.values())}

# 接口地址和它的 Key：换了地址就要重新填 Key，免得把原来的 Key 发给别的网站
KEY_FOR_URL = {"LLM_BASE_URL": "LLM_API_KEY", **{p["urlVar"]: p["keyVar"] for p in gi.PROVIDERS.values()}}


def effective_settings() -> dict[str, str]:
    """脚本实际会用的配置：系统环境变量里有值的优先，其次是 .env（和 envfile.load_env 的规则一样）。"""
    saved = read_env(ROOT)
    return {key: (os.environ.get(key) or "").strip() or saved.get(key, "") for key in SETTING_KEYS}


NO_PROVIDER = {
    "none": "还没有填写生图平台的 API Key，请先到「设置」里填写",
    "unknown": "不认识的生图平台 {name}，请到「设置」里重新选择",
    "missing": "默认生图平台是{label}，但还没有填写它的 API Key，请到「设置」里填写或换一个平台",
    "ambiguous": "两个生图平台都填了 API Key，请到「设置」里选择默认用哪个",
}


def choose_provider(settings: dict[str, str]) -> gi.Provider:
    """按设置选出生图平台（规则见 gi.select_provider），选不出来时说明原因。"""
    found = gi.configured_providers(lambda key, default="": settings.get(key) or default)
    try:
        return gi.select_provider(found, settings.get("IMAGE_PROVIDER", ""))
    except gi.NoProvider as err:
        raise HttpError(400, err.describe(NO_PROVIDER), "settings") from None


def has_ffmpeg() -> bool:
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def readiness(settings: dict[str, str]) -> dict:
    image, image_price, image_error = None, None, ""
    try:
        provider = choose_provider(settings)
        image, image_price = provider.label, gi.estimate(provider.model)
    except HttpError as err:
        image_error = err.message
    return {"llm": all(settings.get(k) for k in LLM_VARS), "image": image, "imagePrice": image_price,
            "imageError": image_error, "ffmpeg": has_ffmpeg()}


def model_info(model: str) -> dict:
    return {"id": model, "price": gi.estimate(model)}


def get_settings() -> dict:
    """设置页显示的内容。API Key 只返回末尾几位，不把完整的 Key 发给浏览器。"""
    saved = read_env(ROOT)
    settings = effective_settings()
    values = {}
    for key in SETTING_KEYS:
        value = saved.get(key, "")
        item: dict = {"set": bool(value), "override": bool((os.environ.get(key) or "").strip())}
        if key in SECRET_KEYS:
            item["hint"] = (f"…{value[-4:]}" if len(value) > 8 else "已填写") if value else ""
        else:
            item["value"] = value
        values[key] = item
    # 设置页列出的生图模型，单价取自 gen_image.py；.env 里填了列表以外的模型时也列上
    models = {}
    for key, p in gi.PROVIDERS.items():
        current = [settings[p["modelVar"]]] if settings.get(p["modelVar"]) else []
        models[key] = [model_info(m) for m in dict.fromkeys([*p["models"], *current])]
    # 数据目录在启动时就定下了；.env 里的 DATA_DIR 改了以后要重启才生效
    configured = data_dir()
    folder = {"path": str(DATA_DIR), "custom": DATA_DIR != ROOT,
                "pending": str(configured) if configured != DATA_DIR else None}
    return {"values": values, "models": models, "ready": readiness(settings), "dataDir": folder}


def env_line(key: str, value: str) -> str:
    if value and (" #" in value or value[0] in "'\"" or value[-1] in "'\""):
        value = f"'{value}'" if '"' in value else f'"{value}"'
    return f"{key}={value}"


def save_settings(values) -> None:
    """把设置写进 .env：改动原有的行，保留其他内容和注释；还没有 .env 时以 .env.example 为模板。"""
    if not isinstance(values, dict):
        raise HttpError(400, "设置的格式不对")
    updates: dict[str, str] = {}
    for key, value in values.items():
        if key not in SETTING_KEYS or not isinstance(value, str):
            raise HttpError(400, f"不认识的设置项：{key}")
        value = value.strip()
        if "\n" in value or "\r" in value:
            raise HttpError(400, f"{key} 里不能有换行")
        if key.endswith("_BASE_URL") and value and not re.match(r"https?://", value):
            raise HttpError(400, "接口地址要以 http:// 或 https:// 开头")
        if key == "IMAGE_PROVIDER" and value and value not in gi.PROVIDERS:
            raise HttpError(400, f"默认生图平台只能是 {' 或 '.join(gi.PROVIDERS)}")
        updates[key] = value
    saved = read_env(ENV_FILE.parent)
    for url_key, key_key in KEY_FOR_URL.items():
        if (url_key in updates and updates[url_key].rstrip("/") != saved.get(url_key, "").rstrip("/")
                and saved.get(key_key) and key_key not in updates):
            raise HttpError(400, f"换了接口地址（{url_key}），请重新填写对应的 API Key（{key_key}），原来的 Key 不会发给新地址")
    source = ENV_FILE if ENV_FILE.exists() else ENV_EXAMPLE
    raw = source.read_bytes() if source.exists() else b""
    newline = "\r\n" if b"\r\n" in raw else "\n"  # 保留原来的换行符（read_text 会把 \r\n 统一成 \n）
    lines = raw.decode("utf-8-sig").splitlines()
    for key, value in updates.items():
        active = [i for i, s in enumerate(lines) if re.match(rf"\s*(?:export\s+)?{key}\s*=", s)]
        if active:
            lines[active[0]] = env_line(key, value)
            for i in reversed(active[1:]):  # 同一项写了好几次时只留一处，免得改了不生效
                del lines[i]
        elif value:
            commented = next((i for i, s in enumerate(lines) if re.match(rf"\s*#\s*{key}\s*=", s)), None)
            if commented is None:
                lines.append(env_line(key, value))
            else:
                lines[commented] = env_line(key, value)
    with atomic_output(ENV_FILE) as tmp:
        tmp.write_text(newline.join(lines) + newline, encoding="utf-8", newline="")


def test_llm(body: dict) -> dict:
    """用表单里填的（还没保存的）大模型配置发一句话试试。"""
    saved = effective_settings()
    base = str(body.get("LLM_BASE_URL") or "").strip()
    key = str(body.get("LLM_API_KEY") or "").strip()
    model = str(body.get("LLM_MODEL") or "").strip()
    if not key and base.rstrip("/") == saved["LLM_BASE_URL"].rstrip("/"):
        key = saved["LLM_API_KEY"]  # 没改 Key 就用已保存的；换了接口地址则要重新填，免得把 Key 发给别的网站
    if not base or not model:
        raise HttpError(400, "接口地址和模型都要填写")
    if not re.match(r"https?://", base):
        raise HttpError(400, "接口地址要以 http:// 或 https:// 开头")
    if not key:
        raise HttpError(400, "请填写 API Key")
    started = time.time()
    try:
        reply = chat((chat_endpoint(base), key, model),
                     [{"role": "user", "content": "这是连接测试，请只回复「收到」两个字。"}], timeout=30)
    except (ApiError, LLMError) as err:
        # 代理、网关出错时返回的是网页，只留下里面的文字
        return {"ok": False, "error": " ".join(re.sub(r"<[^>]*>", " ", str(err)).split())[:300]}
    return {"ok": True, "reply": reply[:60], "seconds": round(time.time() - started, 1)}
