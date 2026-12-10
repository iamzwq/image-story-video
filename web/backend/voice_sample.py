"""选音色时的试听：用 edge-tts 念一句固定的话，同样的音色和语速只合成一次。"""
from __future__ import annotations

import asyncio

import edge_tts
from core.episode_json import RATE_RE, VOICE_RE

from .errors import HttpError

SAMPLE_TEXT = "这是配音试听。一篇文案配上插画和字幕，就能做成一条口播视频。"
_voice_samples: dict[tuple[str, str], bytes] = {}


def voice_sample(voice: str, rate: str) -> bytes:
    if not VOICE_RE.fullmatch(voice) or not RATE_RE.fullmatch(rate):
        raise HttpError(400, "音色或语速的格式不对")
    if (voice, rate) not in _voice_samples:
        async def synth() -> bytes:
            audio = bytearray()
            async for chunk in edge_tts.Communicate(SAMPLE_TEXT, voice, rate=rate).stream():
                if chunk["type"] == "audio":
                    audio.extend(chunk["data"])
            return bytes(audio)

        try:
            data = asyncio.run(synth())
        except Exception as err:  # edge-tts 的网络错误类型很多
            raise HttpError(502, f"试听生成失败（配音服务需要联网）：{err}") from None
        if not data:
            raise HttpError(502, "试听生成失败：没有收到音频")
        _voice_samples[(voice, rate)] = data
    return _voice_samples[(voice, rate)]
