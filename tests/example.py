"""Create a local, synthetic gallery for manual or browser tests."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "x-repost-curator" / "scripts"


def example(folder):
    folder.mkdir(exist_ok=True, parents=True)
    batch = json.loads((ROOT / "tests" / "sample.json").read_text(encoding="utf-8"))
    db = folder / "example.json"
    demo = folder / "press.fragment"
    demo.write_text(
        """<!doctype html><meta charset=utf-8>
<style>body{display:grid;place-items:center;height:95vh;background:#f5ecda;margin:0}
button{border:0;border-radius:20px;background:#20433a;color:white;padding:20px 48px;
box-shadow:0 8px #132c25;font-size:18px}button:active{transform:translateY(6px);
box-shadow:0 2px #132c25}</style><button>按住试试</button>""",
        encoding="utf-8",
    )
    batch["items"][0]["media"] = [{"kind": "demo", "src": demo.name, "label": "独立按键示意"}]
    if shutil.which("ffmpeg") and shutil.which("ffprobe"):
        video = folder / "source.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-n",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=duration=2:size=480x270:rate=24",
                "-pix_fmt",
                "yuv420p",
                "-c:v",
                "libx264",
                str(video),
            ],
            check=True,
        )
        meta = json.loads(
            subprocess.check_output(
                [
                    sys.executable,
                    str(SCRIPTS / "media.py"),
                    str(video),
                    "--out",
                    str(folder),
                    "--label",
                    "合成测试视频",
                ]
            )
        )
        media = meta["media"][0]
        media["chapters"] = [[0.4, "起点"], [1.2, "后段"]]
        batch["items"][1]["media"] = [
            media,
            {"kind": "image", "src": media["poster"], "label": "示例封面"},
        ]
    seed = folder / "seed.json"
    seed.write_text(json.dumps(batch, ensure_ascii=False), encoding="utf-8")
    cmd = [sys.executable, str(SCRIPTS / "curator.py")]
    subprocess.run(
        cmd
        + [
            "ingest",
            str(db),
            str(seed),
            "--timezone",
            "Asia/Tokyo",
            "--title",
            "视觉收藏 · 虚构样例",
        ],
        check=True,
    )
    subprocess.run(cmd + ["build", str(db), str(folder / "example.html"), "--strict"], check=True)


if __name__ == "__main__":
    example(Path(sys.argv[1]).resolve())
