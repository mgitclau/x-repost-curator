"""Pack a self-contained gallery. Keep only explicitly referenced files."""

import base64
import hashlib
import json
import mimetypes
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[1] / "assets" / "gallery.template"
PLAYER = """
const decoded=new Map();
function mediaURL(name) {
  if(!name || !Object.prototype.hasOwnProperty.call(files,name)) return '';
  const [id,type]=files[name];
  if(decoded.has(id)) return decoded.get(id);
  const tag=document.getElementById(id);
  if(!tag) return '';
  const raw=tag.textContent, blocks=[];
  for(let j=0;j<raw.length;j+=524288){
    const bin=atob(raw.slice(j,j+524288)), bytes=new Uint8Array(bin.length);
    for(let i=0;i<bin.length;i++)bytes[i]=bin.charCodeAt(i);
    blocks.push(bytes);
  }
  const url=URL.createObjectURL(new Blob(blocks,{type}));
  decoded.set(id,url); tag.remove();
  return url;
}
"""


def js_json(value):
    # Use JSON.parse so keys such as __proto__ stay ordinary data.
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return "JSON.parse(" + json.dumps(text).replace("<", "\\u003c") + ")"


def checksum(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def render(db, assets, report, dest):
    gallery = {k: db[k] for k in ("title", "timezone", "basis")}
    gallery["collectionId"] = db.get("collectionId", db["title"])
    gaps = list(report["gaps"])
    for field, label in [
        ("pending", "个链接待核实"),
        ("unavailable", "个链接未能打开"),
        ("warnings", "项需复核"),
    ]:
        if report[field]:
            gaps.append(str(len(report[field])) + " " + label)
    gallery["gaps"] = gaps
    gallery["items"] = [dict(item, media=item.get("media", [])) for item in db["items"]]
    gallery["posts"] = [
        {
            k: p.get(k, "")
            for k in ("id", "url", "author", "date", "published", "reposted", "evidence")
        }
        for p in db["posts"]
    ]
    head, tail = TEMPLATE.read_text(encoding="utf-8").split("<!--XRC_DATA-->")
    dest.write(head)
    index, seen = {}, {}
    for name, path in sorted(assets.items()):
        mime = {
            ".fragment": "text/html;charset=utf-8",
            ".html": "text/html;charset=utf-8",
            ".htm": "text/html;charset=utf-8",
            ".m4v": "video/mp4",
            ".avif": "image/avif",
        }.get(path.suffix.lower(), mimetypes.guess_type(path.name)[0])
        if not mime:
            raise ValueError("不能识别文件格式 " + name)
        digest = (checksum(path), mime)
        if digest not in seen:
            tag = "asset-" + str(len(seen))
            seen[digest] = tag
            dest.write(f'<script id="{tag}" type="application/octet-stream">')
            with path.open("rb") as src:
                for block in iter(lambda: src.read(3 * 1024 * 1024), b""):
                    dest.write(base64.b64encode(block).decode("ascii"))
            dest.write("</script>\n")
        index[name] = [seen[digest], mime]
    dest.write(
        "<script>\nconst data=" + js_json(gallery) + ";\nconst files=" + js_json(index) + ";\n"
    )
    dest.write(PLAYER + "</script>\n" + tail)
