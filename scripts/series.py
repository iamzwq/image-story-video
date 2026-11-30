# /// script
# requires-python = ">=3.10"
# dependencies = ["edge-tts>=7.2"]
# ///
"""系列角色库：同一个系列的视频共用一个画风和一套人物造型，人物跨集长得一样。

    npm run series                                        列出所有系列
    npm run series -- 中国历史                              查看系列「中国历史」的画风和角色库
    npm run series -- 中国历史 --add 002                    把第 002 集角色表里的角色（外貌设定和定妆图）加入角色库
    npm run series -- 中国历史 --add 002 --only 廉颇,蔺相如   只加这几个角色

每个系列是 public/series/<系列名>/ 这个文件夹：series.json 里是系列的画风（imageStyle）和角色库（cast），
cast/ 里是角色库的定妆图。写分镜时加 --series <系列名>（网页上在「系列」里选），这一集就属于这个系列：
画风用系列的；角色库里有、造型合适的人物直接沿用；出图时外貌设定和画风都和库里一样的角色直接用库里的定妆图，
库里有这个人物、但这一集换了造型的，画定妆图时参考库里他的定妆图，保持长相一致。
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_episode as be  # noqa: E402

SERIES_DIR = be.ROOT / "public" / "series"
SERIES_FILE = "series.json"
NAME_MAX = 20
BAD_NAME_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
# 角色库里一个造型的定妆图状态
SHEET_STATES = {"ok": "", "none": "还没有定妆图", "look": "定妆图是按改之前的外貌画的", "style": "定妆图是按别的画风画的"}


@dataclass
class Series:
    name: str
    style: str  # 系列的画风，加入这个系列的视频写分镜时都用它
    cast: dict[str, dict[str, str]]  # 角色库：造型名 → {"person": 人物名, "look": 外貌设定, "note": 说明}

    @property
    def folder(self) -> Path:
        return SERIES_DIR / self.name

    @property
    def sheet_dir(self) -> Path:
        return self.folder / be.CAST_DIR

    def sheet(self, look_name: str) -> Path | None:
        return be.find_cast_image(self.sheet_dir, look_name)

    def manifest(self) -> dict:
        """定妆图的生成记录：造型名 → {"look", "style", "model", "time", "episode", …}"""
        return be.read_json(self.sheet_dir / "_generated.json")


def name_error(name: str) -> str | None:
    """系列名也是文件夹名，不能用时返回原因。"""
    if not name.strip():
        return "系列名不能是空的"
    if len(name) > NAME_MAX:
        return f"系列名太长了（最多 {NAME_MAX} 个字）"
    if BAD_NAME_RE.search(name) or name != name.strip(" .") or name.startswith("."):
        return '系列名会用作文件夹名，不能有 \\ / : * ? " < > | 这些符号，也不能以点开头、以点或空格结尾'
    if name.split(".")[0].strip().upper() in RESERVED_NAMES:
        return f"「{name}」不能用作文件夹名，换一个系列名"
    return None


def same_text(a, b) -> bool:
    """比较外貌设定、画风：只差空白也算一样。"""
    return " ".join(str(a or "").split()) == " ".join(str(b or "").split())


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def parse(name: str, data) -> Series:
    """检查 series.json 的内容；格式不对时 be.die。"""
    where = be.rel(SERIES_DIR / name / SERIES_FILE)
    style, cast = (data.get("imageStyle") or "", data.get("cast") or {}) if isinstance(data, dict) else (None, None)
    if not isinstance(style, str) or not isinstance(cast, dict):
        be.die(f'{where} 的格式不对，应该是 {{"imageStyle": "画风", "cast": {{"造型名": {{…}}}}}}')
    looks: dict[str, dict[str, str]] = {}
    stems: dict[str, str] = {}
    for look_name, entry in cast.items():
        if not (look_name.strip() and isinstance(entry, dict) and isinstance(entry.get("look"), str)
                and entry["look"].strip()):
            be.die(f'{where} 里「{look_name}」的格式不对，应该是 {{"person": "人物名", "look": "外貌设定", "note": "说明"}}')
        other = stems.setdefault(be.cast_filename(look_name), look_name)
        if other != look_name:
            be.die(f"{where} 里「{look_name}」和「{other}」去掉空格、符号后相同，定妆图会重名，请改掉一个")
        looks[look_name] = {"person": str(entry.get("person") or "").strip() or look_name, "look": entry["look"],
                            "note": str(entry.get("note") or "").strip()}
    return Series(name, style, looks)


def load(name: str) -> Series | None:
    """读系列的画风和角色库；还没有这个系列时返回 None。"""
    error = name_error(name)
    if error:
        be.die(error)
    path = SERIES_DIR / name / SERIES_FILE
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as err:
        be.die(f"{be.rel(path)} 格式有误（第 {err.lineno} 行第 {err.colno} 列）：{err.msg}")
    return parse(name, data)


def save(series: Series) -> None:
    series.folder.mkdir(parents=True, exist_ok=True)
    path = series.folder / SERIES_FILE
    tmp = path.with_name(f".{SERIES_FILE}.tmp")
    be.write_json(tmp, {"imageStyle": series.style, "cast": series.cast})
    tmp.replace(path)


def all_names() -> list[str]:
    if not SERIES_DIR.is_dir():
        return []
    return sorted(p.name for p in SERIES_DIR.iterdir() if (p / SERIES_FILE).is_file() and not name_error(p.name))


def of_storyboard(sb: dict) -> Series | None:
    """分镜所属系列的角色库；不属于系列时为 None。系列文件夹被删掉了时提醒一下，当作不属于系列。"""
    name = str(sb.get("series") or "").strip()
    if not name:
        return None
    series = load(name)
    if series is None:
        print(f"注意：这一集属于系列「{name}」，但是没找到 {be.rel(SERIES_DIR / name / SERIES_FILE)}，这次不用角色库")
    return series


def person_of(sb: dict, name: str, series: Series | None) -> str:
    """角色是哪个人物：分镜的 castPerson 里写了就用它，其次是角色库里同名造型的人物，都没有就是角色名本身。"""
    mapping = sb.get("castPerson")
    person = mapping.get(name) if isinstance(mapping, dict) else None
    if not person and series and name in series.cast:
        person = series.cast[name]["person"]
    return str(person or name).strip()


def sheet_state(series: Series, name: str, made: dict | None = None) -> str:
    """角色库里一个造型的定妆图状态，含义见 SHEET_STATES。自己放进角色库的图（没有生成记录）算 ok。"""
    if not series.sheet(name):
        return "none"
    record = (series.manifest() if made is None else made).get(name)
    if not isinstance(record, dict):
        return "ok"
    if not same_text(record.get("look"), series.cast[name]["look"]):
        return "look"
    return "ok" if same_text(record.get("style"), series.style) else "style"


def reusable_sheet(series: Series, name: str, look: str, style: str) -> Path | None:
    """角色库里能直接拿来用的定妆图：同名造型、外貌设定一样，定妆图也是按这个外貌和这一集的画风画的。
    自己放进角色库的图（没有生成记录）不比对外貌和画风。"""
    entry = series.cast.get(name)
    sheet = series.sheet(name) if entry else None
    if not sheet or not same_text(entry["look"], look):
        return None
    record = series.manifest().get(name)
    if isinstance(record, dict) and not (same_text(record.get("look"), look) and same_text(record.get("style"), style)):
        return None
    return sheet


def base_look(series: Series, person: str, style: str) -> str | None:
    """画这个人物的新造型时，参考角色库里他的哪张定妆图（保持长相一致）：优先画风相同的，其次最近画的。"""
    made = series.manifest()
    looks = [n for n, e in series.cast.items() if e["person"] == person and series.sheet(n)]

    def rank(n: str) -> tuple[bool, str]:
        record = made.get(n) if isinstance(made.get(n), dict) else {}
        return same_text(record.get("style"), style), str(record.get("time") or "")

    return max(looks, key=rank, default=None)


def copy_image(src: Path, folder: Path, stem: str) -> Path:
    """把图片复制成 folder/stem.扩展名，同名的其他格式的旧图删掉。"""
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / f"{stem}{src.suffix.lower()}"
    tmp = folder / f".{stem}.copy.tmp"
    shutil.copyfile(src, tmp)
    for ext in be.IMAGE_EXTS:
        for old in (folder / f"{stem}{ext}", folder / f"{stem}{ext.upper()}"):
            if old != dest and old.exists():
                old.unlink()
    tmp.replace(dest)
    return dest


def copy_to_episode(series: Series, name: str, sheet_dir: Path, look: str, style: str) -> Path:
    """把角色库里的定妆图复制进一集的 images/cast/。生成记录写上这一集的外貌设定和画风：之后这一集改了外貌或画风，照常重画。"""
    src = series.sheet(name)
    if src is None:
        raise FileNotFoundError(f"角色库里没有 {name} 的定妆图")
    dest = copy_image(src, sheet_dir, be.cast_filename(name))
    record = series.manifest().get(name)
    record = record if isinstance(record, dict) else {}
    path = sheet_dir / "_generated.json"
    made = be.read_json(path)
    made[name] = {**{k: record[k] for k in ("provider", "model") if k in record}, "file": dest.name, "look": look,
                  "style": style, "series": series.name, "time": record.get("time") or now()}
    be.write_json(path, made)
    return dest


def add_from_episode(name: str, episode: str, names: list[str] | None = None) -> tuple[Series, list[str]]:
    """把一集角色表里的角色加入系列的角色库：外貌设定写进 series.json，定妆图（有的话）复制进角色库的 cast/。
    库里已有同名造型时换成这一集的（说明保留原来的）；还没有这个系列时新建，画风用这一集的。返回系列和加入的造型名。"""
    sb_path = be.EPISODES_DIR / episode / "storyboard.json"
    if not sb_path.exists():
        be.die(f"第 {episode} 集还没有分镜（{be.rel(sb_path)}）")
    sb = be.load_storyboard(sb_path)
    be.validate(sb)
    cast = sb.get("cast") or {}
    if not cast:
        be.die(f"第 {episode} 集的分镜里没有角色表（cast），没有可以加入角色库的角色")
    names = list(dict.fromkeys(names)) if names else list(cast)
    unknown = [n for n in names if n not in cast]
    if unknown:
        be.die(f"第 {episode} 集的角色表里没有 {'、'.join(unknown)}（角色表里有：{'、'.join(cast)}）")
    style = sb.get("imageStyle") or ""
    series = load(name) or Series(name, style, {})
    if not series.style.strip():
        series.style = style
    stems = {be.cast_filename(n): n for n in series.cast}
    for n in names:
        other = stems.get(be.cast_filename(n))
        if other and other != n:
            be.die(f"角色库里的「{other}」和「{n}」去掉空格、符号后相同，定妆图会重名，请先把其中一个改名")
    title = str(sb.get("title") or "").strip("《》") or episode
    ep_sheets = be.EPISODES_DIR / episode / "images" / be.CAST_DIR
    ep_made = be.read_json(ep_sheets / "_generated.json")
    lib_made = series.manifest()
    for n in names:
        old = series.cast.get(n) or {}
        series.cast[n] = {"person": person_of(sb, n, series), "look": cast[n],
                          "note": old.get("note") or f"出自第 {episode} 集《{title}》"}
        sheet = be.find_cast_image(ep_sheets, n)
        if sheet:
            record = ep_made.get(n)
            # 自己放进这一集的图没有生成记录，就当它是按现在的外貌和画风画的
            record = record if isinstance(record, dict) else {"look": cast[n], "style": style, "time": now()}
            dest = copy_image(sheet, series.sheet_dir, be.cast_filename(n))
            lib_made[n] = {**{k: v for k, v in record.items() if k != "series"}, "file": dest.name, "episode": episode}
    save(series)
    if series.sheet_dir.is_dir():
        be.write_json(series.sheet_dir / "_generated.json", lib_made)
    return series, names


def remove_looks(series: Series, names: list[str]) -> None:
    """从角色库里删掉这些造型，连同定妆图和生成记录（不会自动保存 series.json）。"""
    made = series.manifest()
    for n in names:
        series.cast.pop(n, None)
        made.pop(n, None)
        sheet = series.sheet(n)
        if sheet:
            sheet.unlink()
    if series.sheet_dir.is_dir():
        be.write_json(series.sheet_dir / "_generated.json", made)


def show(series: Series) -> None:
    print(f"系列「{series.name}」（{be.rel(series.folder)}）")
    print(f"画风：{series.style or '还没有（加入这个系列的第一集写分镜时定下来）'}")
    if not series.cast:
        print(f"角色库是空的：用 npm run series -- {series.name} --add 集数，把一集角色表里的角色加进来")
        return
    made = series.manifest()
    people: dict[str, list[str]] = {}
    for n, e in series.cast.items():
        people.setdefault(e["person"], []).append(n)
    print(f"角色库：{len(people)} 个人物，{len(series.cast)} 个造型")
    for person, looks in people.items():
        print(f"  {person}")
        for n in looks:
            e = series.cast[n]
            state = SHEET_STATES[sheet_state(series, n, made)]
            print(f"    · {n}{'（' + state + '）' if state else ''}{'：' + e['note'] if e['note'] else ''}")
            print(f"      {e['look']}")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
        sys.stderr.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description="系列角色库：同一个系列的视频共用画风和人物造型")
    parser.add_argument("series", nargs="?", help="系列名；不写就列出所有系列")
    parser.add_argument("--add", metavar="集数", help="把这一集角色表里的角色（外貌设定和定妆图）加入角色库，还没有这个系列时新建")
    parser.add_argument("--only", metavar="角色名", help="和 --add 一起用：只加这些角色，逗号分隔")
    args = parser.parse_args()
    if not args.series:
        names = all_names()
        if not names:
            print("还没有系列。写分镜时加 --series 系列名（例如 npm run storyboard -- 004 --series 中国历史）就会新建，"
                  "也可以用 npm run series -- 系列名 --add 集数 把做好的一集的角色加进去")
        for n in names:
            s = load(n)
            print(f"{n}：{len({e['person'] for e in s.cast.values()})} 个人物，{len(s.cast)} 个造型"
                  f"{'' if s.style.strip() else '，还没有画风'}（{be.rel(s.folder)}）")
        return
    name = args.series.strip()
    error = name_error(name)
    if error:
        be.die(error)
    if args.only and not args.add:
        be.die("--only 要和 --add 一起用")
    if args.add:
        if not re.fullmatch(r"[A-Za-z0-9-]+", args.add):
            be.die("集数编号只能包含字母、数字和 -（例如 002）")
        only = [x.strip() for x in re.split(r"[,，、]", args.only) if x.strip()] if args.only else None
        existed = load(name) is not None
        series, added = add_from_episode(name, args.add, only)
        if not existed:
            print(f"已新建系列「{name}」（{be.rel(series.folder)}），画风用第 {args.add} 集的")
        print(f"已把第 {args.add} 集的 {len(added)} 个角色加入角色库：{'、'.join(added)}")
        made = series.manifest()
        for n in added:
            state = sheet_state(series, n, made)
            if state != "ok":
                print(f"  注意：{n} {SHEET_STATES[state]}，这个系列的视频出图时会参考它重画一张")
        return
    series = load(name)
    if series is None:
        be.die(f"还没有系列「{name}」：写分镜时加 --series {name} 就会新建，"
               f"或者用 npm run series -- {name} --add 集数 把做好的一集的角色加进去")
    show(series)


if __name__ == "__main__":
    main()
