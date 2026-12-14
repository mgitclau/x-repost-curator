#!/usr/bin/env python3
"""Read a posts/items gallery as one batch. Never rewrite the original gallery."""

import argparse
import json
import sys
from pathlib import Path

from curator import TEXT, atomic, identify, load, require, unique


def convert(src, key):
    result = {"key": key, "posts": [], "items": []}
    refs = []
    for p in src["posts"]:
        url = p["post"]
        sid, _ = identify(url)
        refs.append(sid)
        post = dict(
            url=url,
            published=p.get("date", ""),
            evidence=p.get("archive") or "旧库转帖索引，未重新核实",
        )
        result["posts"].append(post)
    seen = set()
    for x in src["items"]:
        ident = "legacy-" + str(x["id"])
        require(ident not in seen, "旧库重复条目 ID " + ident)
        seen.add(ident)
        require(
            all(type(i) is int and 0 <= i < len(refs) for i in x["posts"]), "无效旧库索引 " + ident
        )
        entry = {k: x[k] for k in TEXT + ("link", "sources", "how", "cover") if x.get(k)}
        media = []
        for name, caption in [
            ("video", "帖中视频"),
            ("movie", "项目录像"),
            ("extra", "引用视频"),
            ("third", "其他视频"),
        ]:
            if not x.get(name):
                continue
            m = dict(kind="video", src=x[name], label=x.get(name + "Label") or caption)
            if name in ("video", "movie") and x.get("cover"):
                m["poster"] = x["cover"]
            if name == "video" and x.get("chapters"):
                m["chapters"] = x["chapters"]
            media.append(m)
        if x.get("image"):
            media.append(dict(kind="image", src=x["image"], label=x.get("imageLabel") or "参考图"))
        labels = x.get("labels", [])
        for i, pic in enumerate(x.get("gallery", [])):
            media.append(
                dict(
                    kind="image",
                    src=pic,
                    label=labels[i] if i < len(labels) else "图 " + str(i + 1),
                )
            )
        if x.get("demo"):
            media.append(dict(kind="demo", src=x["demo"], minWidth=540, label="独立演示"))
        extra = [x.get(k) for k in ("caveat", "hint", "verified")] + x.get("notes", [])
        if x.get("colors"):
            extra.extend(" ".join(colors) for colors in x["colors"])
        entry.update(
            id=ident,
            posts=unique([refs[i] for i in x["posts"]]),
            media=media,
            caveat="\n".join(str(line) for line in extra if line),
        )
        result["items"].append(entry)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("batch", type=Path)
    p.add_argument("--key", default="legacy-import")
    a = p.parse_args()
    require(not a.batch.exists() and not a.batch.is_symlink(), "批次文件已存在，请另取文件名")
    result = convert(load(a.source), a.key)
    atomic(a.batch, lambda f: json.dump(result, f, ensure_ascii=False, indent=2))
    print("原帖记录", len(result["posts"]), "作品", len(result["items"]))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, TypeError, KeyError, AttributeError, OSError) as error:
        sys.exit("转换失败 · " + str(error))
