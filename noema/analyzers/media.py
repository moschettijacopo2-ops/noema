"""Analizzatori audio e video (richiedono ffmpeg/ffprobe)."""
from __future__ import annotations

import re
import struct
from pathlib import Path

from .. import tools
from .base import Analysis, Asset, Context

SIDE_EXT = (".srt", ".vtt", ".txt")


def _num(v, cast=float):
    try:
        return cast(v)
    except (TypeError, ValueError):
        return None


def probe_metadata(info: dict) -> dict:
    fmt = info.get("format", {})
    md = {"container": fmt.get("format_name"), "duration": _num(fmt.get("duration")),
          "bitrate": _num(fmt.get("bit_rate"), int), "streams": []}
    tags = {k.lower(): v for k, v in (fmt.get("tags") or {}).items()}
    for k in ("title", "artist", "album", "date", "genre", "comment", "creation_time", "encoder", "language"):
        if tags.get(k):
            md[k] = tags[k]
    for s in info.get("streams", []):
        e = {"type": s.get("codec_type"), "codec": s.get("codec_name")}
        if s.get("codec_type") == "video":
            e.update({"width": s.get("width"), "height": s.get("height"), "fps": s.get("avg_frame_rate")})
        elif s.get("codec_type") == "audio":
            e.update({"sample_rate": _num(s.get("sample_rate"), int), "channels": s.get("channels")})
        lang = (s.get("tags") or {}).get("language")
        if lang:
            e["language"] = lang
        md["streams"].append(e)
    return md


def pcm_envelope(path: Path, duration: float | None) -> tuple[list[float], list[dict], dict] | None:
    """Decodifica a 8 kHz mono; ritorna (inviluppo normalizzato, segmenti di attività, statistiche)."""
    if not tools.which("ffmpeg"):
        return None
    p = tools.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                  1800)
    if p.returncode != 0 or not p.stdout:
        return None
    raw = p.stdout
    n = len(raw) // 2
    samples = struct.unpack(f"<{n}h", raw[: n * 2])
    win = 800  # 100 ms
    rms = []
    for i in range(0, n, win):
        chunk = samples[i:i + win]
        if not chunk:
            break
        rms.append((sum(x * x for x in chunk[::4]) / max(1, len(chunk[::4]))) ** 0.5 / 32768)
    if not rms:
        return None
    peak = max(rms) or 1e-9
    # inviluppo compatto: max 600 punti
    step = max(1, len(rms) // 600)
    env = [round(max(rms[i:i + step]) / peak, 3) for i in range(0, len(rms), step)]
    # segmentazione attività: soglia adattiva
    sorted_r = sorted(rms)
    noise = sorted_r[int(len(sorted_r) * 0.1)]
    thr = max(noise * 2.5, peak * 0.04)
    segs, start, quiet = [], None, 0
    for i, v in enumerate(rms):
        t = i * 0.1
        if v >= thr:
            if start is None:
                start = t
            quiet = 0
        elif start is not None:
            quiet += 1
            if quiet >= 7:  # 0.7 s di silenzio chiude il segmento
                segs.append({"start": round(start, 1), "end": round(t - 0.6, 1)})
                start, quiet = None, 0
    if start is not None:
        segs.append({"start": round(start, 1), "end": round(len(rms) * 0.1, 1)})
    segs = [s for s in segs if s["end"] - s["start"] >= 0.3]
    active = sum(s["end"] - s["start"] for s in segs)
    total = len(rms) * 0.1
    import math
    stats = {"peak_dbfs": round(20 * math.log10(max(peak, 1e-9)), 1),
             "mean_dbfs": round(20 * math.log10(max(sum(rms) / len(rms), 1e-9)), 1),
             "active_ratio": round(active / total, 3) if total else 0, "envelope_step_s": round(step * 0.1, 2)}
    return env, segs, stats


def find_sidecar(path: Path, ctx: Context) -> Path | None:
    if ctx.sidecar_transcript and Path(ctx.sidecar_transcript).exists():
        return Path(ctx.sidecar_transcript)
    for ext in SIDE_EXT:
        for cand in (path.with_suffix(ext), path.with_name(path.name + ext)):
            if cand.exists() and cand != path:
                return cand
    return None


def get_transcript(path: Path, ctx: Context, a: Analysis, embedded: list[dict] | None = None) -> list[dict]:
    side = find_sidecar(path, ctx)
    if side:
        txt = side.read_text(encoding="utf-8", errors="replace")
        segs = tools.parse_subtitles(txt) if side.suffix in (".srt", ".vtt") else []
        if not segs and txt.strip():
            segs = [{"start": None, "end": None, "text": p.strip()} for p in re.split(r"\n\s*\n", txt) if p.strip()]
        a.capabilities.append(f"transcript:sidecar({side.name})")
        return segs
    if embedded:
        a.capabilities.append("transcript:embedded-subtitles")
        return embedded
    if ctx.transcribe:
        engine = tools.transcriber_available()
        if engine:
            ctx.log(f"trascrizione con {engine}…")
            try:
                r = tools.transcribe(path, ctx.language, ctx.options.get("whisper_model", "small"))
            except Exception as exc:  # noqa: BLE001
                a.warnings.append(f"trascrizione fallita: {exc}")
                r = None
            if r:
                a.capabilities.append(f"transcription:{r['engine']}")
                a.metadata["spoken_language"] = r.get("language")
                return r["segments"]
    a.needs_enrichment["transcript"] = (
        "Parlato NON trascritto: nessun trascrittore locale (faster-whisper/openai-whisper), nessun file di "
        "sottotitoli affiancato e nessuna trascrizione fornita dall'assistente. Le parole pronunciate sono perse.")
    return []


def audio_proxy(path: Path, ctx: Context, out_name: str = "proxy.opus") -> bytes | None:
    out = ctx.workdir / out_name
    p = tools.run(["ffmpeg", "-v", "error", "-y", "-i", str(path), "-vn", "-ac", "1", "-ar", "24000", "-c:a",
                   "libopus", "-b:a", "24k", "-application", "voip" if ctx.options.get("speech") else "audio",
                   str(out)], 1800)
    return out.read_bytes() if p.returncode == 0 and out.exists() else None


class AudioAnalyzer:
    name = "audio"
    version = "1.0"
    priority = 50

    def accepts(self, path: Path, mime: str) -> bool:
        return mime.startswith("audio/") or path.suffix.lower() in (".mp3", ".wav", ".flac", ".m4a", ".ogg",
                                                                      ".opus", ".aac", ".wma", ".aiff")

    def analyze(self, path: Path, mime: str, ctx: Context) -> Analysis:
        a = Analysis(kind="audio", mime=mime, analyzer=f"{self.name}/{self.version}")
        info = tools.ffprobe(path)
        if info is None:
            a.missing.append("ffmpeg/ffprobe assenti: nessuna analisi del segnale audio.")
            a.needs_enrichment["transcript"] = "Parlato non trascritto (ffmpeg assente)."
            return a
        a.metadata = probe_metadata(info)
        a.title = a.metadata.get("title")
        dur = a.metadata.get("duration")
        transcript = get_transcript(path, ctx, a)
        env = pcm_envelope(path, dur)
        if env:
            envelope, activity, stats = env
            a.structure = {"envelope": envelope, "activity": activity, "audio_stats": stats}
            a.semantic["audio"] = stats | {"activity_segments": len(activity)}
            a.capabilities.append("signal:ffmpeg")
        else:
            activity = []
        apply_transcript(a, transcript, activity)
        a.semantic["description"] = describe_audio(a.metadata, a.semantic.get("audio", {}), bool(transcript))
        if ctx.level >= 3:
            data = audio_proxy(path, ctx)
            if data:
                a.assets.append(Asset("PRXY", "proxy.opus", data, "audio/ogg", 3))
            else:
                a.missing.append("Proxy audio non generato (encoder Opus non disponibile).")
        return a


def apply_transcript(a: Analysis, transcript: list[dict], activity: list[dict]) -> None:
    if transcript:
        a.segments = [{"kind": "speech", **s} for s in transcript]
        a.text = "\n".join(s["text"] for s in transcript)
    else:
        a.segments = [{"kind": "activity", "start": s["start"], "end": s["end"], "text": "",
                       "description": "attività sonora"} for s in activity[:500]]


def describe_audio(md: dict, st: dict, has_text: bool) -> str:
    dur = md.get("duration")
    parts = [f"Registrazione audio di {tools.fmt_time(dur)}" if dur else "Registrazione audio"]
    a = next((s for s in md.get("streams", []) if s.get("type") == "audio"), {})
    if a:
        ch = {1: "mono", 2: "stereo"}.get(a.get("channels"), f"{a.get('channels')} canali")
        parts.append(f"{a.get('codec')}, {ch}, {a.get('sample_rate')} Hz")
    if md.get("artist") or md.get("title"):
        parts.append(" – ".join(x for x in (md.get("artist"), md.get("title")) if x))
    if st:
        parts.append(f"suono attivo per il {round(st.get('active_ratio', 0) * 100)}% della durata")
    parts.append("trascrizione disponibile" if has_text else "senza trascrizione")
    return "; ".join(parts) + "."


class VideoAnalyzer:
    name = "video"
    version = "1.0"
    priority = 50

    def accepts(self, path: Path, mime: str) -> bool:
        return mime.startswith("video/") or path.suffix.lower() in (".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v")

    def analyze(self, path: Path, mime: str, ctx: Context) -> Analysis:
        a = Analysis(kind="video", mime=mime, analyzer=f"{self.name}/{self.version}")
        info = tools.ffprobe(path)
        if info is None:
            a.missing.append("ffmpeg/ffprobe assenti: nessuna analisi del video.")
            return a
        a.metadata = probe_metadata(info)
        a.title = a.metadata.get("title")
        dur = a.metadata.get("duration") or 0.0
        has_audio = any(s["type"] == "audio" for s in a.metadata["streams"])
        # --- scene ---
        scenes = self._scenes(path, dur, ctx)
        a.capabilities.append("scenes:ffmpeg")
        # --- fotogrammi chiave ---
        frames = self._frames(path, scenes, ctx, a)
        # --- sottotitoli incorporati e trascrizione ---
        embedded = self._embedded_subs(path, info)
        transcript = get_transcript(path, ctx, a, embedded) if has_audio or embedded else []
        if not has_audio:
            a.needs_enrichment.pop("transcript", None)
        env = pcm_envelope(path, dur) if has_audio else None
        # --- segmenti: una scena per segmento, con il parlato che vi ricade ---
        segs = []
        for i, sc in enumerate(scenes):
            words = [t["text"] for t in transcript if t.get("start") is not None
                     and sc["start"] <= t["start"] < sc["end"]]
            seg = {"kind": "scene", "id": f"scene{i + 1}", "start": sc["start"], "end": sc["end"],
                   "text": " ".join(words), "description": ""}
            if i < len(frames) and frames[i]:
                seg["frame"] = frames[i]
            ocr = sc.get("ocr")
            if ocr:
                seg["screen_text"] = ocr
            segs.append(seg)
        a.segments = segs + [{"kind": "speech", **t} for t in transcript]
        a.text = "\n".join(t["text"] for t in transcript)
        screen = "\n".join(s.get("screen_text", "") for s in segs if s.get("screen_text"))
        if screen:
            a.text = (a.text + "\n\n[testo a schermo]\n" + screen).strip()
        a.structure = {"scenes": [{"start": s["start"], "end": s["end"], "frame": s.get("frame")} for s in segs]}
        if env:
            a.structure.update({"envelope": env[0], "activity": env[1], "audio_stats": env[2]})
        v = next((s for s in a.metadata["streams"] if s["type"] == "video"), {})
        a.semantic["description"] = (
            f"Video di {tools.fmt_time(dur)}, {v.get('width')}×{v.get('height')}, {len(scenes)} scene rilevate"
            + (", con audio" if has_audio else ", senza audio")
            + ("; trascrizione disponibile." if transcript else "."))
        a.semantic["video"] = {"scenes": len(scenes), "duration": dur, "has_audio": has_audio}
        a.needs_enrichment["scene_descriptions"] = (
            "Contenuto visivo delle scene (persone, luoghi, azioni) non descritto: arricchire con un assistente "
            "compatibile che osservi i fotogrammi chiave.")
        if ctx.level >= 3:
            self._proxy(path, ctx, a, has_audio)
        return a

    def _scenes(self, path: Path, dur: float, ctx: Context) -> list[dict]:
        thr = ctx.options.get("scene_threshold", 0.32)
        p = tools.run(["ffmpeg", "-v", "info", "-i", str(path), "-an", "-sn", "-vf",
                       f"scale=320:-2,select='gt(scene,{thr})',showinfo", "-f", "null", "-"], 3600)
        cuts = [float(m) for m in re.findall(r"pts_time:([\d.]+)", p.stderr.decode("utf-8", "ignore"))]
        bounds = [0.0] + [c for c in cuts if 0.5 < c < dur - 0.5]
        # scene troppo lunghe: suddivide ogni 30 s così l'archivio ha almeno un fotogramma ogni 30 s
        refined = []
        for i, s in enumerate(bounds):
            e = bounds[i + 1] if i + 1 < len(bounds) else dur
            t = s
            while e - t > 45:
                refined.append(t)
                t += 30
            refined.append(t)
        refined = sorted(set(round(x, 2) for x in refined))
        maxn = ctx.options.get("max_scenes", 120)
        if len(refined) > maxn:
            step = len(refined) / maxn
            refined = [refined[int(i * step)] for i in range(maxn)]
        return [{"start": s, "end": refined[i + 1] if i + 1 < len(refined) else round(dur, 2)}
                for i, s in enumerate(refined)]

    def _frames(self, path: Path, scenes: list[dict], ctx: Context, a: Analysis) -> list[str | None]:
        from PIL import Image
        names: list[str | None] = []
        inspect_every = max(1, len(scenes) // 24)
        for i, sc in enumerate(scenes):
            t = sc["start"] + min(1.0, (sc["end"] - sc["start"]) / 3)
            out = ctx.workdir / f"frame_{i + 1:04d}.jpg"
            p = tools.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", str(path), "-frames:v", "1",
                           "-vf", "scale='min(1024,iw)':-2", "-q:v", "3", str(out)], 120)
            if p.returncode != 0 or not out.exists():
                names.append(None)
                continue
            img = Image.open(out)
            img.load()
            name = f"frames/{i + 1:04d}.webp"
            if ctx.level >= 2:
                a.assets.append(Asset("PREV", name, tools.image_to_webp(img, 320, 45), "image/webp", 2))
                names.append(name)
            else:
                names.append(None)
            if ctx.ocr and i % inspect_every == 0 and i // inspect_every < 16:
                r = tools.ocr_image(img, ctx.language)
                if r and r[0] and r[1] >= 70 and len(r[0].split()) >= 2:
                    sc["ocr"] = r[0]
            if i % inspect_every == 0:
                a.inspect_files.append(str(out))
        if not tools.which("tesseract") and ctx.ocr:
            a.missing.append("Testo a schermo non estratto (OCR non disponibile).")
        return names

    def _embedded_subs(self, path: Path, info: dict) -> list[dict]:
        subs = [s for s in info.get("streams", []) if s.get("codec_type") == "subtitle"
                and s.get("codec_name") in ("subrip", "ass", "mov_text", "webvtt", "ssa")]
        if not subs:
            return []
        p = tools.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", f"0:{subs[0]['index']}", "-f", "srt", "-"])
        return tools.parse_subtitles(p.stdout.decode("utf-8", "ignore")) if p.returncode == 0 else []

    def _proxy(self, path: Path, ctx: Context, a: Analysis, has_audio: bool) -> None:
        out = ctx.workdir / "proxy.mp4"
        cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(path), "-map", "0:v:0", "-vf",
               "scale='min(640,iw)':'min(360,ih)':force_original_aspect_ratio=decrease,scale=trunc(iw/2)*2:trunc(ih/2)*2,fps=15",
               "-c:v", "libx264", "-preset", "slow", "-crf", "34", "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
        if has_audio:
            cmd += ["-map", "0:a:0", "-ac", "1", "-c:a", "libopus", "-b:a", "24k"]
        p = tools.run(cmd + [str(out)], 7200)
        if p.returncode == 0 and out.exists():
            a.assets.append(Asset("PRXY", "proxy.mp4", out.read_bytes(), "video/mp4", 3))
        else:
            a.missing.append("Proxy video non generato: " + p.stderr.decode("utf-8", "ignore")[-200:])
