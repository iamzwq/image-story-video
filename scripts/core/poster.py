"""出图提示词：这一集唯一的那张竖版画面按电影海报来画，海报标题由生图模型写进画面。"""
from __future__ import annotations

from .episode_json import Episode
from .project import CONFIG

ASPECT_HINT = "竖版9:16构图"

# 追加在大模型推荐的画风后面的通用要求：整张图是一幅完整的海报，不要边框和拼贴（文字的要求按有没有海报标题另加，见 image_prompt）
STYLE_SUFFIX = "整幅画面完整连续，不要边框、不要分格、不要拼贴"

# 以前的画风末尾带着「不要任何文字」，现在海报标题要画进图里，出图时把这句去掉
LEGACY_NO_TEXT = "，画面中不要出现任何文字、字母、题款、印章或水印"

# 海报构图：主体和标题在上半部，正中偏下留给字幕（subtitles.CAPTION_Y）
POSTER_LAYOUT = ("电影海报式的主视觉构图：一个醒目的视觉中心，前景、中景、远景层次分明，光影有戏剧性；"
                 "主体和标题集中在画面上半部，画面中部偏下到底部是色调统一、相对简洁的延伸背景")
POSTER_SIZE = tuple(CONFIG["poster"]["imageSize"])


def image_prompt(ep: Episode) -> str:
    """完整的出图提示词：画面描述 + 海报构图 + 标题文字 + 统一画风 + 画面比例。
    有海报标题（posterTitle）时把它写进画面，标题放在引号里，生图模型写字更准。"""
    def clean(s: str) -> str:
        return s.replace(LEGACY_NO_TEXT, "").strip().rstrip("，。,.；; ")

    if ep.poster_title:
        style = clean(ep.title_style) or "醒目的艺术字"
        text = (f"画面上方用{style}写着海报标题“{ep.poster_title}”，字形端正清晰、笔画准确，和画面融为一体；"
                "除了这几个字，画面中不要出现任何其他文字、字母、印章或水印")
    else:
        text = "画面中不要出现任何文字、字母、题款、印章或水印"
    parts = [clean(ep.prompt), POSTER_LAYOUT, text, clean(ep.image_style), ASPECT_HINT]
    return "，".join(p for p in parts if p)


def negative_prompt(ep: Episode) -> str:
    """负面提示词：没有海报标题时加上「文字」，有标题时不能排除文字。"""
    if not ep.poster_title and "文字" not in ep.negative_prompt:
        return f"文字，字母，{ep.negative_prompt}"
    return ep.negative_prompt
