"""文案（Markdown）：找到这一集的文案文件，去掉格式符号，拆成要朗读的章节和句子。"""
from __future__ import annotations

import re
from pathlib import Path

from .cli import UserError
from .project import ROOT, SCRIPTS_DIR, rel

SECTION_WORDS = {"开场": "开场", "引言": "引言", "前言": "前言", "结尾": "结语", "结语": "结语", "总结": "总结", "尾声": "尾声"}
HEADING_RE = re.compile(r"^(第[一二三四五六七八九十百零〇两\d]+(?:阶段|部分|章|节|集|回|篇|幕))\s*[：:、.．\s]\s*(.+)$")

# 小标题开头的序号（一、 / （一） / 1、），只显示在章节卡上，不朗读
ORDINAL_RE = re.compile(r"^(?:[（(]\s*[一二三四五六七八九十百零〇两\d]+\s*[)）]|[一二三四五六七八九十百零〇两]+\s*[、.．]|\d+\s*[、.．)）])\s*")
FENCE_RE = re.compile(r"^(?:```|~~~)")
HR_RE = re.compile(r"^([-*_])(?:\s*\1){2,}$")  # 分隔线 --- *** ___
SETEXT_RE = re.compile(r"^=+$")
TABLE_SEP_RE = re.compile(r"^\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)*\|?$")
LINK_DEF_RE = re.compile(r"^\[[^\]]+\]:\s*\S")  # [id]: 网址、[^1]: 脚注
HASHTAG_LINE_RE = re.compile(r"^#[^\s#]+#?(?:\s*#[^\s#]+#?)+$|^#[^#]+#$")  # 整行都是话题标签
YAML_LINE_RE = re.compile(r"^(?:[A-Za-z_][A-Za-z0-9_-]*:(?:\s|$)|\s+\S|-\s)")
URL_RE = re.compile(r"https?://[^\s\u3000-\u303f\uff00-\uffef\u4e00-\u9fff]+")
EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200D\u20E3]")
SENTENCE_RE = re.compile(r"[^。！？!?]+[。！？!?]*[”’」』）)]*")

# 断句和字幕切分共用的标点
BREAK_CHARS = set("，。！？；：、,.!?;:…—")
CLOSERS = set("”’」』）)》")
PUNCT = BREAK_CHARS | CLOSERS | set("“‘「『（(《·\"' 　")
TRAILING = "，。、；：,.;:—"
OPEN_QUOTES = {"“": "”", "「": "」", "『": "』", "（": "）"}
CLOSE_QUOTES = set(OPEN_QUOTES.values())


def clean_md_line(line: str) -> tuple[str, int]:
    """去掉一行文案里的 Markdown / HTML 格式符号、网址和 Emoji，返回 (文字, 标题级别)，不是标题时级别为 0。"""
    s = line.strip().lstrip("\ufeff")
    level = 0
    m = re.match(r"^(#{1,6})\s+", s)
    if m:
        level = len(m.group(1))
        s = re.sub(r"\s+#+\s*$", "", s[m.end():])
    else:
        s = re.sub(r"^(?:>\s*)+", "", s)
        s = re.sub(r"^(?:[-*+]|\d+[.)、])\s+", "", s)
        s = re.sub(r"^\[[ xX]\]\s+", "", s)
    if s.startswith("|") and s.endswith("|"):  # 表格行：各单元格用逗号连起来
        s = "，".join(c.strip() for c in s.strip("|").split("|") if c.strip())
    s = re.sub(r"\\([!-/:-@\[-`{-~])", r"\1", s)
    s = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", s)  # 图片
    s = re.sub(r"\[\^[^\]]*\]", "", s)  # 脚注
    s = re.sub(r"\[([^\]]*)\]\([^)]*\)|\[([^\]]*)\]\[[^\]]*\]", lambda mm: mm.group(1) or mm.group(2) or "", s)  # 链接只留文字
    s = re.sub(r"</?[A-Za-z][^>]*>", "", s)  # HTML 标签、<网址>
    s = URL_RE.sub("", s)
    s = re.sub(r"[（(]\s*[)）]|【\s*】|\[\s*\]", "", s)  # 去掉网址后留下的空括号
    while True:  # 加粗、斜体、删除线、高亮：去掉符号，保留文字
        t = re.sub(r"(?<!\d)(\*{1,3}|~~|==)(?=\S)(.+?)(?<=\S)\1", r"\2", s)
        t = re.sub(r"(?<![A-Za-z0-9])(_{1,3})(?=\S)(.+?)(?<=\S)\1(?![A-Za-z0-9])", r"\2", t)
        if t == s:
            break
        s = t
    s = re.sub(r"(?<!\d)\*|\*(?!\d)", "", s)  # 落单的星号（3*4 这样的算式不动）
    s = re.sub(r"_{2,}|~~|==|`|#", "", s)
    s = EMOJI_RE.sub("", s)
    return re.sub(r"[ \t]{2,}", " ", s).strip(), level


def front_matter_end(lines: list[str]) -> int:
    """文件开头 --- 之间的 YAML 头信息（title: xxx 这类）不是文案，返回正文开始的行号。"""
    if not lines or lines[0].strip() != "---":
        return 0
    for i in range(1, min(len(lines), 60)):
        s = lines[i]
        if s.strip() in ("---", "..."):
            return i + 1 if i > 1 else 0
        if s.strip() and not YAML_LINE_RE.match(s):
            return 0
    return 0


def is_layout_line(s: str) -> bool:
    """只用来排版、没有台词的行：代码块围栏、分隔线、表格分隔行、链接定义、整行话题标签。"""
    return bool(FENCE_RE.match(s) or HR_RE.match(s) or SETEXT_RE.match(s) or LINK_DEF_RE.match(s)
                or HASHTAG_LINE_RE.match(s) or ("|" in s and TABLE_SEP_RE.match(s)))


def speakable(text: str) -> bool:
    # 只剩标点、符号的行没有可读的内容，还会让配音报错
    return any(ch.isalnum() for ch in text)


def parse_script(md_path: Path) -> list[dict]:
    """返回按顺序排列的单元：{"kind": "line"|"chapter", "text", "kicker", "title"}，text 是要朗读的文字。"""
    raw = md_path.read_text(encoding="utf-8-sig")
    raw = re.sub(r"<!--.*?-->", "", raw, flags=re.S)  # HTML 注释
    raw = re.sub(r"<br\s*/?>", "\n", raw, flags=re.I)
    lines = raw.splitlines()
    units: list[dict] = []
    in_fence = False
    for raw_line in lines[front_matter_end(lines):]:
        s = raw_line.strip()
        if FENCE_RE.match(s):
            in_fence = not in_fence
            continue
        if in_fence or not s or is_layout_line(s):
            continue
        text, level = clean_md_line(s)
        if not speakable(text):
            continue
        bare = ORDINAL_RE.sub("", text)
        m = HEADING_RE.match(text)
        section = SECTION_WORDS.get(bare.rstrip("：:。.！!"))
        if m:
            units.append({"kind": "chapter", "text": text, "kicker": m.group(1), "title": m.group(2).strip()})
        elif section:
            units.append({"kind": "chapter", "text": "", "kicker": "", "title": section})
        elif level:
            if level == 1 and not units:  # 文档最开头的一级标题视为整篇标题，不朗读
                continue
            units.append({"kind": "chapter", "text": bare if speakable(bare) else "", "kicker": "", "title": text})
        else:
            units.append({"kind": "line", "text": text})
    return units


def titles_from_filename(md_path: Path) -> tuple[str, str]:
    name = re.sub(r"^\d+[.\s_-]*", "", md_path.stem)
    title, _, subtitle = name.partition("——")
    return title.strip() or name, subtitle.strip()


def script_matches(filename: str, episode: str) -> bool:
    """判断文案文件名是否属于 episode，避免 01 误匹配到 010.xxx.md 或 001 误匹配到 001-2.md。"""
    stem = filename[:-3] if filename.lower().endswith(".md") else filename
    ep = episode.lower()
    low = stem.lower()
    if not low.startswith(ep):
        return False
    rest = low[len(ep):]
    if not rest:
        return True
    if rest[0].isascii() and rest[0].isalnum():
        return False
    if rest[0] == "-" and len(rest) > 1 and rest[1].isascii() and rest[1].isalnum():
        return False
    return True


def find_script(episode: str, explicit: str | None) -> Path | None:
    if explicit:
        p = Path(explicit)
        return p if p.is_absolute() else (Path.cwd() / p)
    for folder in (SCRIPTS_DIR, ROOT):  # 根目录：兼容旧的存放位置
        found = sorted(p for p in folder.glob(f"{episode}*.md") if p.is_file() and script_matches(p.name, episode))
        if found:
            return found[0]
    return None


def missing_script(episode: str) -> str:
    return (f"没找到第 {episode} 集的文案：请把文案放进 {rel(SCRIPTS_DIR)}/ 文件夹，"
            f"文件名以 {episode} 开头（如 {episode}.标题.md），或用 --script 指定")


def split_sentences(text: str) -> list[str]:
    """按句末标点拆分长段，优先不在中文引号/括号内部拆断，避免出现孤立的半边引号。"""
    parts: list[str] = []
    start = 0
    depth = 0
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch in OPEN_QUOTES:
            depth += 1
        elif ch in CLOSE_QUOTES and depth > 0:
            depth -= 1
            # 引号内以句末标点收尾（如「……。”」），闭合后若回到引号外就是一个完整句子断点
            if depth == 0 and i > start and text[i - 1] in "。！？!?":
                j = i + 1
                while j < n and text[j] in CLOSERS:
                    j += 1
                seg = text[start:j].strip()
                if seg:
                    parts.append(seg)
                start = i = j
                continue
        elif ch in "。！？!?" and depth == 0:
            j = i + 1
            while j < n and (text[j] in "。！？!?" or text[j] in CLOSERS):
                j += 1
            seg = text[start:j].strip()
            if seg:
                parts.append(seg)
            start = i = j
            continue
        i += 1
    tail = text[start:].strip()
    if tail:
        parts.append(tail)
    # 若引号未闭合或单段引语特别长（>120 字），再按常规句号拆分
    out: list[str] = []
    for p in parts:
        if len(p) > 120:
            sub = [s.strip() for s in SENTENCE_RE.findall(p) if s.strip()]
            out.extend(sub or [p])
        else:
            out.append(p)
    return out or [text]


def script_pieces(md_path: Path) -> list[tuple[dict, list[str]]]:
    """文案单元 + 每个单元要朗读的句子（过长的段落按句拆开，句间停顿和字幕都按句来）。"""
    units = parse_script(md_path)
    if not any(u["kind"] == "line" for u in units):
        raise UserError(f"{md_path.name} 里没有读到正文")
    pieces: list[tuple[dict, list[str]]] = []
    for u in units:
        if u["kind"] == "line" and len(u["text"]) > 45:
            pieces.append((u, split_sentences(u["text"])))
        else:
            pieces.append((u, [u["text"]] if u["text"] else []))
    return pieces


def chapter_label(unit: dict) -> str:
    return f"{unit['kicker']}：{unit['title']}" if unit["kicker"] else unit["title"]
