#!/usr/bin/env python3
"""Inspect one authorized local video and prepare reusable gallery media."""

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
from array import array
from pathlib import Path

# A local playlist can contain references to other files or network URLs.
# Accept conventional self-contained video containers only.
FORMATS = "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,mpeg,mpegts,flv,ogg,asf,mxf"
INPUT = ["-protocol_whitelist", "file", "-format_whitelist", FORMATS]
FFMPEG = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-n"]
PROBE = ["ffprobe", "-v", "error", *INPUT]
FIELDS = (
    "format=format_name,size,duration,start_time:"
    "stream=index,codec_type,codec_name,width,height,avg_frame_rate,"
    "sample_aspect_ratio,channels,duration,start_time:"
    "stream_disposition=attached_pic:stream_side_data=rotation"
)


def local_path(value):
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.\-]*:", value.strip()) and not (
        os.name == "nt" and re.match(r"^[a-zA-Z]:[\\/]", value)
    ):
        raise argparse.ArgumentTypeError("URLs and protocol inputs are not supported")
    if value.strip().startswith(("//", "\\\\")) or value == "-":
        raise argparse.ArgumentTypeError("a local filesystem path is required")
    return Path(value).expanduser().resolve()


def checksum(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def invoke(command):
    result = subprocess.run(
        command,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        errors="replace",
        check=False,
    )
    if result.returncode:
        raise ValueError(result.stderr.strip()[-1200:] or "media processing failed")
    return result


def number(value, default=0.0):
    try:
        n = float(value)
        if math.isfinite(n):
            return n
    except (ValueError, TypeError):
        pass
    return default


def inspect_video(path):
    details = json.loads(invoke([*PROBE, "-show_entries", FIELDS, "-of", "json", str(path)]).stdout)
    streams = details.get("streams", [])
    video = next(
        (
            s
            for s in streams
            if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic")
        ),
        None,
    )
    if not video or not video.get("width") or not video.get("height"):
        raise ValueError("no playable video stream found")
    info = details["format"]
    start = number(info.get("start_time"))
    offset = max(0, number(video.get("start_time"), start) - start)
    length = number(video.get("duration")) or number(info.get("duration")) - offset
    if length <= 0:
        raise ValueError("no positive video duration in container")
    return {
        "probe": details,
        "video_index": video["index"],
        "start": start,
        "offset": offset,
        "duration": length,
        "audio": any(s["codec_type"] == "audio" for s in streams),
    }


def frame_times(source, info, poster):
    """Find the nearest presentation timestamps without decoding an entire movie."""
    args = [
        *PROBE,
        "-select_streams",
        str(info["video_index"]),
        "-show_entries",
        "packet=pts_time,duration_time,flags",
        "-of",
        "csv=p=0",
        str(source),
    ]
    times = array("d")
    start = info["offset"]
    end = start + info["duration"]
    with subprocess.Popen(
        args,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        text=True,
        errors="replace",
    ) as process:
        for line in process.stdout:
            fields = line.split(",")
            if len(fields) < 3 or "D" in fields[2]:
                continue
            pts = number(fields[0], -math.inf) - info["start"]
            if pts < -0.00001:
                continue
            pts = max(0, round(pts, 6))
            times.append(pts)
            # VFR containers can report a duration shorter than the last frame.
            end = max(end, pts + number(fields[1]))
        if process.wait() or not times:
            raise ValueError("could not read video presentation timestamps")
    duration = round(end - start, 6)
    poster = start + duration * 0.5 if poster is None else poster
    if not start <= poster < end:
        raise ValueError(f"--poster-at must be in [{start:g}, {end:g})")
    targets = [start + duration * f for f in (0.1, 0.3, 0.5, 0.7, 0.9)] + [poster]
    nearest = [min(times, key=lambda t: (round(abs(t - goal), 6), t)) for goal in targets]
    return {"duration": duration, "targets": targets, "times": nearest}


def scale(edge):
    # Honor automatic rotation, avoid enlarging small originals and use even dimensions.
    return (
        "scale='min(iw,{0})':'min(ih,{0})':force_original_aspect_ratio=decrease:"
        "force_divisible_by=2".format(edge)
    )


def extract(source, stream, seconds, dest):
    # showinfo reports the frame actually decoded, including on VFR sources.
    args = [
        "ffmpeg",
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "info",
        "-n",
        "-ss",
        f"{max(0, seconds - 0.00001):.6f}",
        "-copyts",
        "-start_at_zero",
        *INPUT,
        "-i",
        str(source),
        "-map",
        f"0:{stream}",
        "-frames:v",
        "1",
        "-vf",
        "showinfo," + scale(1280),
        "-q:v",
        "2",
        "-update",
        "1",
        str(dest),
    ]
    logs = invoke(args).stderr
    match = re.search(r"\bn:\s*0\s+pts:\s*-?\d+\s+pts_time:\s*([\d.+eE-]+)", logs)
    if not match or not dest.is_file():
        raise ValueError(f"could not decode frame near {seconds:.6f} seconds")
    return max(0, float(match[1]))


def contact(frames, dest):
    # The image sequence is generated in a private temporary directory.
    for i, frame in enumerate(frames):
        shutil.copyfile(frame, dest.parent / f"f{i}.jpg")
    invoke(
        [
            *FFMPEG,
            "-protocol_whitelist",
            "file",
            "-f",
            "image2",
            "-start_number",
            "0",
            "-i",
            str(dest.parent / "f%d.jpg"),
            "-vf",
            "scale=384:384:force_original_aspect_ratio=decrease,"
            "tile=5x1:padding=6:margin=6:color=0x1D2229",
            "-frames:v",
            "1",
            "-q:v",
            "3",
            "-update",
            "1",
            str(dest),
        ]
    )


def transcode(source, info, args, dest):
    invoke(
        [
            *FFMPEG,
            *INPUT,
            "-i",
            str(source),
            "-map",
            f"0:{info['video_index']}",
            "-map",
            "0:a:0?",
            "-map_metadata",
            "-1",
            "-map_chapters",
            "-1",
            "-vf",
            scale(args.max_edge),
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            str(args.crf),
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ac",
            "2",
            "-movflags",
            "+faststart",
            str(dest),
        ]
    )
    check = inspect_video(dest)
    if info["audio"] != check["audio"]:
        raise ValueError("audio track mismatch after transcoding")
    return check


class Cache:
    """Keep a digest per finished artifact so an interrupted run can resume."""

    def __init__(self, root, key, source):
        self.root = root
        self.source = source
        self.folder = root / "media" / ("v1-" + key[:24])
        if self.folder.resolve() != self.folder:
            raise ValueError("the output media directory must not be a symlink")
        self.folder.mkdir(parents=True, exist_ok=True)
        self.index = self.folder / "checksums.json"
        self.hit_count = 0
        self.records = {"sha256": key, "files": {}}
        if self.index.exists():
            self.records = json.loads(self.index.read_text(encoding="utf-8"))
            if self.records.get("sha256") != key:
                raise ValueError("output folder belongs to a different input")

    def path(self, name):
        return (self.folder / name).relative_to(self.root).as_posix()

    def get(self, name, produce):
        dest = self.folder / name
        record = self.records["files"].get(name)
        if dest.is_symlink() or dest == self.source or self.index == self.source:
            raise ValueError("refusing to replace a source file or symlink")
        if dest.exists():
            if not record or record["hash"] != checksum(dest):
                raise ValueError(f"untracked or changed file: {name}. Choose a clean --out.")
            self.hit_count += 1
            return record["result"]
        with tempfile.TemporaryDirectory(dir=self.folder) as tmp:
            staging = Path(tmp) / name
            result = produce(staging)
            if not staging.stat().st_size:
                raise ValueError("empty output: " + name)
            self.records["files"][name] = {"hash": checksum(staging), "result": result}
            pending = Path(tmp) / "checksums.json"
            pending.write_text(json.dumps(self.records), encoding="utf-8")
            # A crash after the index write leaves a missing file that can be rebuilt.
            os.replace(pending, self.index)
            os.replace(staging, dest)
        return result


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return value


def prepare(args):
    source = args.input
    if not source.is_file():
        raise ValueError("input must be an existing, regular local video")
    info = inspect_video(source)
    if args.probe_only:
        return info
    if not args.out:
        raise ValueError("--out is required unless using --probe-only")
    key = checksum(source)
    cache = Cache(args.out, key, source)
    tag = "mid" if args.poster_at is None else format(args.poster_at, ".6f")
    plan = cache.get(
        "times-" + tag + ".json", lambda p: write_json(p, frame_times(source, info, args.poster_at))
    )
    info["duration"] = plan["duration"]
    cache.get("probe.json", lambda p: write_json(p, info))
    samples, frames = [], []
    for target, ts in zip(plan["targets"], plan["times"]):
        name = f"frame-{ts:.6f}.jpg"
        actual = cache.get(name, lambda p, ts=ts: extract(source, info["video_index"], ts, p))
        samples.append({"target": round(target, 6), "time": actual, "src": cache.path(name)})
        frames.append(cache.folder / name)
    cover = samples.pop()
    cache.get("sheet.jpg", lambda p: contact(frames[:5], p))
    if args.web:
        name = f"web-{args.max_edge}-crf{args.crf}.mp4"
        web = cache.get(name, lambda p: transcode(source, info, args, p))
    else:
        suffix = source.suffix.lower()
        if suffix not in {".mp4", ".mov", ".m4v", ".webm"}:
            raise ValueError("provide a conventional file extension or select --web")
        name = "source" + suffix

        def copy_original(p):
            shutil.copyfile(source, p)
            if checksum(p) != key:
                raise ValueError("source changed during copy")

        cache.get(name, copy_original)
        web = None
    return {
        "sha256": key,
        "probe": cache.path("probe.json"),
        "duration": info["duration"],
        "audio": info["audio"],
        "sheet": cache.path("sheet.jpg"),
        "samples": samples,
        "poster_time": cover["time"],
        "web": web,
        "cache_hits": cache.hit_count,
        "media": [
            {
                "kind": "video",
                "src": cache.path(name),
                "poster": cover["src"],
                "label": args.label,
                "chapters": [],
            }
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=local_path, help="authorized local video")
    parser.add_argument("--out", type=local_path, help="library root, assets go under media/")
    parser.add_argument("--probe-only", action="store_true", help="print metadata JSON and exit")
    parser.add_argument("--poster-at", type=float, help="cover time in seconds (default midpoint)")
    parser.add_argument("--label", default="原帖视频", help="gallery caption")
    parser.add_argument("--web", action="store_true", help="encode H.264/AAC fast-start MP4")
    parser.add_argument("--max-edge", type=int, default=1280, help="web long edge, default 1280")
    parser.add_argument("--crf", type=int, default=23, help="web quality, 16–32, lower is better")
    args = parser.parse_args()
    if args.poster_at is not None and not math.isfinite(args.poster_at):
        parser.error("--poster-at must be finite")
    if not 128 <= args.max_edge <= 4096 or not 16 <= args.crf <= 32:
        parser.error("expected --max-edge 128–4096 and --crf 16–32")
    try:
        print(json.dumps(prepare(args), indent=2, ensure_ascii=False))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print(f"media: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
