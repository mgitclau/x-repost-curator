#!/usr/bin/env python3
"""Incremental, local X repost curation. Python 3.9+. No network access."""

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

URL_FIELDS = ("link",)
TYPES = {
    "image": {".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif"},
    "video": {".mp4", ".webm", ".m4v", ".mov"},
    "demo": {".fragment", ".html", ".htm"},
}
TEXT = ("effect", "why", "prompt", "original", "command", "caveat", "title", "category")
POST_RE = re.compile(r"^/([A-Za-z0-9_]{1,15}|i/web)/status/(\d{1,20})(?:/.*)?$")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def strings(xs, field):
    require(
        isinstance(xs, list) and all(isinstance(x, str) and x.strip() for x in xs),
        field + " 应为非空字符串组成的数组",
    )
    return list(dict.fromkeys(xs))


def unique(xs):
    return list(dict.fromkeys(xs))


def safe_url(url):
    require(isinstance(url, str) and not re.search(r"[\s\\\x00-\x1f]", url), "网址格式不正确")
    p = urlsplit(url)
    require(
        p.scheme in ("http", "https") and p.hostname and p.username is None and p.password is None,
        "仅接受不含账号密码的 HTTP(S) 网址",
    )
    return p


def link_key(url):
    """Deduplicate lookups only. Paths and content parameters can identify different work."""
    p = safe_url(url)
    path = p.path or "/"
    if p.hostname in ("github.com", "www.github.com"):
        m = re.fullmatch(r"/([^/]+)/([^/]+)/?", path)
        if m:
            path = ("/" + m[1] + "/" + m[2]).lower().removesuffix(".git")
    query = [
        (k, v)
        for k, v in parse_qsl(p.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in ("fbclid", "gclid")
    ]
    return urlunsplit((p.scheme, p.netloc.lower(), path, urlencode(query), p.fragment))


def identify(url):
    p = safe_url(url)
    m = POST_RE.fullmatch(p.path)
    require(
        p.hostname
        in (
            "x.com",
            "www.x.com",
            "mobile.x.com",
            "twitter.com",
            "mobile.twitter.com",
            "www.twitter.com",
        )
        and m,
        "原帖必须使用 X 或 Twitter 的 status 链接",
    )
    return m[2], m[1]


def local_day(value, tz):
    if not value:
        return ""
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return datetime.strptime(value, "%Y-%m-%d").date().isoformat()
    t = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(t.tzinfo is not None, "时刻需要 Z 或时区偏移，只有日期时按库的本地日期解释")
    return t.astimezone(tz).date().isoformat()


def date_post(p, tz, basis):
    # A status ID encodes publication of that status, never a different account's repost.
    sid, _ = identify(p["url"])
    require(sid == p["id"], "原帖 ID 与链接不符")
    if not p.get("published") and len(sid) >= 15:
        ms = (int(sid) >> 22) + 1288834974657
        if ms <= int(datetime.now(timezone.utc).timestamp() * 1000) + 86400000:
            p["published"] = datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat()
            p["estimated"] = True
    for key in ("published", "reposted"):
        local_day(p.get(key), tz)
    p["date"] = local_day(p.get(basis), tz)
    return p


def merge(old, new, arrays, update=False):
    result = dict(old)
    for name, value in new.items():
        if name in arrays:
            result[name] = unique(result.get(name, []) + value)
        elif not result.get(name) or update:
            result[name] = value
        elif value and result[name] != value:
            raise ValueError(
                f"{old.get('id')}: {name} 有冲突。分开作品 ID，或确认后用 --update 更新。"
            )
    return result


def ingest(db, batch, update=False):
    key = batch["key"]
    require(isinstance(key, str) and key.strip(), "批次需要 key")
    digest = hashlib.sha256(json.dumps(batch, sort_keys=True).encode()).hexdigest()
    if key in db["batches"]:
        require(db["batches"][key] == digest, "批次内容已变化，请使用新的 key 保留历史")
        return False
    bypost = {p["id"]: p for p in db["posts"]}
    byitem = {i["id"]: i for i in db["items"]}
    tz = ZoneInfo(db["timezone"])
    for x in batch.get("posts", []):
        sid, handle = identify(x["url"])
        require(
            isinstance(x.get("evidence"), str) and x["evidence"].strip(),
            f"{sid} 缺少转帖证据，请先核查账号的转帖记录",
        )
        author = x.get("author") or (handle if handle not in ("i", "i/web") else "未知")
        p = {
            "id": sid,
            "url": f"https://x.com/{handle}/status/{sid}",
            "author": author,
            "evidence": x["evidence"],
            "links": strings(x.get("links", []), "links"),
        }
        for k in ("published", "reposted", "expected"):
            if k in x:
                p[k] = x[k]
        if "expected" in p:
            require(type(p["expected"]) is int and p["expected"] >= 0, "expected 是非负整数")
        found = re.findall(r"https?://[^\s<>\[\]\"，。；、【】]+", x.get("text", ""))
        p["links"] = unique(p["links"] + [u.rstrip(").,;!?:）") for u in found])
        old = bypost.get(sid, {})
        if old:
            p["url"] = old["url"]
            p["author"] = old["author"]
            p["evidence"] = " · ".join(unique(old["evidence"].split(" · ") + [x["evidence"]]))
            old = dict(old, evidence=p["evidence"])
            if old.get("estimated") and x.get("published"):
                old.pop("published", None)
                old.pop("estimated", None)
        p = merge(old, p, ("links",), update)
        bypost[sid] = date_post(p, tz, db["basis"])
    for x in batch.get("items", []):
        keyid = x["id"]
        require(
            isinstance(keyid, str) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,100}", keyid),
            "条目 ID 请用稳定的英文短名、数字、点、横线、下划线或冒号",
        )
        item = {"id": keyid}
        for name in TEXT + URL_FIELDS:
            if name in x:
                require(isinstance(x[name], str), f"{keyid} {name} 应为文字")
                item[name] = x[name]
        for k in ("sources", "posts", "how"):
            if k in x:
                item[k] = strings(x[k], k)
        if "cover" in x:
            item["cover"] = x["cover"]
        if "media" in x:
            require(isinstance(x["media"], list), "media 需要数组")
            item["media"] = [
                {
                    k: m[k]
                    for k in ("kind", "src", "label", "poster", "chapters", "minWidth")
                    if k in m
                }
                for m in x["media"]
            ]
        byitem[keyid] = merge(byitem.get(keyid, {}), item, ("posts", "sources"), update)
    db["posts"], db["items"] = list(bypost.values()), list(byitem.values())
    for c in batch.get("checks", []):
        require(c["status"] in ("ok", "blocked", "missing", "excluded"), "未知链接检查状态")
        require(isinstance(c.get("note"), str) and c["note"].strip(), "核查需要记录依据或失败原因")
        if c.get("final"):
            safe_url(c["final"])
        db["checks"][link_key(c["url"])] = {k: c[k] for k in ("status", "note", "final") if k in c}
    resolved = strings(batch.get("resolved", []), "resolved")
    db["gaps"] = unique(
        [g for g in db["gaps"] if g not in resolved] + strings(batch.get("gaps", []), "gaps")
    )
    if "next" in batch:
        require(isinstance(batch["next"], str), "next 应为续查说明")
        db["next"] = batch["next"]
    db["batches"][key] = digest
    return True


def probe_video(path):
    exe = shutil.which("ffprobe")
    require(exe, "--probe 需要 ffprobe")
    r = subprocess.run(
        [
            exe,
            "-v",
            "error",
            "-protocol_whitelist",
            "file",
            "-format_whitelist",
            "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm",
            "-select_streams",
            "v:0",
            "-show_entries",
            "format=duration:stream=width,height",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        timeout=40,
        check=False,
    )
    require(r.returncode == 0, f"视频无法解析 {path.name}")
    meta = json.loads(r.stdout)
    require(meta.get("streams") and meta["streams"][0].get("width"), f"缺少画面 {path.name}")
    duration = float(meta["format"]["duration"])
    require(math.isfinite(duration) and duration > 0, "视频时长无效")
    return duration


def media_path(root, name, kind):
    require(
        isinstance(name, str)
        and name
        and not Path(name).is_absolute()
        and ".." not in Path(name).parts
        and not any(c in name for c in (":", "\\", "\x00")),
        "素材须为库内相对路径",
    )
    path = (root / name).resolve()
    require(
        root in path.parents and path.suffix.lower() in TYPES[kind],
        f"素材越界或扩展名不支持 {name}",
    )
    return path


def audit(db, root, probe=False):
    tz = ZoneInfo(db["timezone"])
    require(db["basis"] in ("published", "reposted"), "未知日期口径")
    posts = {p["id"]: p for p in db["posts"]}
    items = {i["id"]: i for i in db["items"]}
    require(len(posts) == len(db["posts"]) and len(items) == len(db["items"]), "库中有重复 ID")
    counts, urls, assets, durations = Counter(), {}, {}, {}
    relevant = defaultdict(set)
    references = defaultdict(dict)
    missing, warnings = [], []

    def asset(name, kind):
        path = media_path(root, name, kind)
        if not path.is_file() or not path.stat().st_size:
            missing.append(name)
        else:
            assets[name] = path
            if probe and kind == "video" and path not in durations:
                durations[path] = probe_video(path)
        return durations.get(path)

    for p in posts.values():
        require(p["evidence"].strip(), "转帖证据缺失")
        date_post(p, tz, db["basis"])
        if not p["date"]:
            warnings.append(f"{p['id']} 缺少所选口径的日期")
        for u in p["links"]:
            lk = link_key(u)
            urls.setdefault(lk, u)
            references[lk][p["id"]] = None
    for key, x in items.items():
        require(x.get("posts") and set(x["posts"]) <= posts.keys(), f"{key} 有缺失的原帖引用")
        require(x.get("title", "").strip() and x.get("category", "").strip(), f"{key} 缺标题或分类")
        counts.update(x["posts"])
        if any(not x.get(a) for a in ("effect", "why", "how")):
            warnings.append(f"{key} 缺效果、分析或用法")
        for u in [x.get("link")] + x.get("sources", []):
            if u:
                lk = link_key(u)
                urls.setdefault(lk, u)
                for sid in x["posts"]:
                    relevant[sid].add(lk)
                    references[lk][sid] = None
        if x.get("cover"):
            asset(x["cover"], "image")
        for m in x.get("media", []):
            require(m["kind"] in TYPES, "不支持的媒体类型")
            if "minWidth" in m:
                require(
                    m["kind"] == "demo"
                    and type(m["minWidth"]) is int
                    and 240 <= m["minWidth"] <= 1600,
                    "minWidth 仅用于固定布局演示，允许 240 至 1600",
                )
            duration = asset(m["src"], m["kind"])
            if m.get("poster"):
                asset(m["poster"], "image")
            last = -1
            for t, label in m.get("chapters", []):
                require(
                    m["kind"] == "video"
                    and isinstance(t, (int, float))
                    and math.isfinite(t)
                    and t >= 0
                    and t > last
                    and (duration is None or t < duration)
                    and isinstance(label, str)
                    and label.strip(),
                    f"{key} 无效时间点 {t}",
                )
                last = t
    for sid, p in posts.items():
        if not counts[sid]:
            warnings.append(sid + " 尚无对应条目")
        if p.get("expected", 0) > counts[sid]:
            warnings.append(f"{sid} 预计至少 {p['expected']} 项，仅关联 {counts[sid]} 项")
        for u in p.get("links", []):
            lk = link_key(u)
            check = db["checks"].get(lk, {})
            final = link_key(check.get("final") or u)
            if not {lk, final} & relevant[sid] and check.get("status") not in (
                "excluded",
                "missing",
                "blocked",
            ):
                warnings.append(f"{sid} 链接尚未关联条目 {u}")
    verified_targets = {
        link_key(c["final"])
        for c in db["checks"].values()
        if c.get("final") and c["status"] == "ok"
    }
    pending = [u for k, u in urls.items() if k not in db["checks"] and k not in verified_targets]
    unresolved = {
        u: db["checks"][k]["note"]
        for k, u in urls.items()
        if db["checks"].get(k, {}).get("status") in ("blocked", "missing")
    }
    return (
        {
            "posts": len(posts),
            "items": len(items),
            "assets": len(assets),
            "months": dict(Counter(p["date"][:7] or "unknown" for p in posts.values())),
            "batches": len(db["batches"]),
            "next": db["next"],
            "gaps": db["gaps"],
            "pending": pending,
            "queue": [{"url": u, "posts": list(references[link_key(u)])} for u in pending],
            "unavailable": unresolved,
            "missing": unique(missing),
            "warnings": unique(warnings),
        },
        assets,
    )


def atomic(path, write):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, prefix=".xrc-", delete=False
        ) as f:
            tmp = Path(f.name)
            write(f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    subs = cli.add_subparsers(dest="action", required=True)
    for cmd in ("ingest", "status", "build"):
        sub = subs.add_parser(cmd)
        sub.add_argument("db", type=Path)
        if cmd == "ingest":
            sub.add_argument("batch", type=Path)
            sub.add_argument("--title")
            sub.add_argument("--timezone")
            sub.add_argument("--basis", choices=["published", "reposted"])
            sub.add_argument("--update", action="store_true", help="明确替换同 ID 的冲突字段")
        else:
            sub.add_argument(
                "--probe", action="store_true", help="使用 ffprobe 核对每段视频和时间点"
            )
            sub.add_argument("--strict", action="store_true", help="存在缺口、未核链接或警告则失败")
        if cmd == "build":
            sub.add_argument("output", type=Path)
            sub.add_argument("--replace", action="store_true")
    a = cli.parse_args()
    require(not a.db.is_symlink(), "库文件不能为符号链接")
    path = a.db.resolve()
    if path.exists():
        db = load(path)
        require(db.get("version") == 1 and "batches" in db, "请使用此工具的库，旧画廊先转入新库")
    else:
        require(a.action == "ingest", "未找到本地库，请先 ingest")
        db = dict(
            version=1,
            collectionId=uuid.uuid4().hex,
            title=a.title or "视觉灵感库",
            timezone=a.timezone or "UTC",
            basis=a.basis or "published",
            posts=[],
            items=[],
            checks={},
            gaps=[],
            batches={},
            next="",
        )
    if a.action == "ingest":
        for key in ("title", "timezone", "basis"):
            require(getattr(a, key) in (None, db[key]), key + " 与已有库不符，请使用独立的库")
        require(a.batch.resolve() != path, "不能把批次文件当作库")
        changed = ingest(db, load(a.batch), a.update)
    report, assets = audit(db, path.parent, getattr(a, "probe", False))
    if a.action == "ingest" and changed:
        atomic(path, lambda f: json.dump(db, f, ensure_ascii=False, indent=2, allow_nan=False))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if a.action == "ingest":
        return 0
    if report["missing"] or (
        a.strict and any(report[k] for k in ("gaps", "pending", "warnings", "unavailable"))
    ):
        return 1
    if a.action == "build":
        import gallery

        require(not a.output.is_symlink(), "输出不能为符号链接")
        dest = a.output.resolve()
        require(
            dest.suffix.lower() == ".html" and dest != path and dest not in assets.values(),
            "请使用独立的 HTML 输出路径",
        )
        require(not dest.exists() or a.replace, "文件已存在。选择新文件，或确认后指定 --replace")
        require(bool(db["items"]), "还没有可展示的条目")
        atomic(dest, lambda f: gallery.render(db, assets, report, f))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        OSError,
        ZoneInfoNotFoundError,
        subprocess.SubprocessError,
    ) as error:
        sys.exit("检查失败 · " + str(error))
