"""Local audio conversion: V8 full arrangement or melody-priority selection."""

from dataclasses import asdict
import json
import math
import os
from pathlib import Path
import sys
from melody import select_melody, adaptive_melody, merge_repeats, merge_repeats_by_pitch, pitch_levels

ARRANGEMENTS = {"full": "丰富伴奏", "melody": "旋律优先 · 旋律保留", "melody_strict": "旧版单旋律"}

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "audio_engine"))


def save_json(path, data):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    os.replace(temporary, path)


def convert(folder):
    progress = folder / "progress.json"

    def update(percent, message):
        save_json(progress, {"percent": percent, "message": message})

    update(3, "正在加载音频转换模块…")
    import numpy as np
    import transcribe as engine

    request = json.loads((folder / "request.json").read_text(encoding="utf-8"))
    source = folder / "source.audio"
    start = float(request.get("start", 0))
    seconds = float(request.get("seconds", 0))
    arrangement = request.get("arrangement", "full")
    if not isinstance(arrangement, str) or arrangement not in ARRANGEMENTS:
        raise ValueError("请选择丰富伴奏、旋律优先或旧版单旋律")
    if not math.isfinite(start) or start < 0 or not math.isfinite(seconds) or seconds < 0:
        raise ValueError("音频起点和时长需要填写非负数")
    update(8, "正在读取音频…")
    info = engine.sf.info(source)
    if start >= info.duration:
        raise ValueError(f"起点超出曲目时长 {info.duration:.1f} 秒")
    duration = info.duration - start if seconds == 0 else min(seconds, info.duration - start)
    if duration < 0.2 or duration > 1800:
        raise ValueError("请选择 0.2 秒至 30 分钟的音频区间")
    # This reproduces the audition's 0.7 s pre-roll and sample rounding.
    first = round(start * info.samplerate)
    last = min(info.frames, first + round(duration * info.samplerate))
    context_first = max(0, first - round(0.7 * info.samplerate))
    samples, rate = engine.sf.read(source, start=context_first, stop=last,
                                   dtype="float32", always_2d=True)
    if not samples.size or not np.isfinite(samples).all():
        raise ValueError("音频采样为空或包含无效值")
    duration = (last - first) / rate
    offset = (first - context_first) / rate
    update(18, f"正在识别音高和起音，共 {duration:.1f} 秒…")
    onsets, frames = engine.activations(samples, rate)
    update(70, "正在应用 v3 精简规则…")
    notes = engine.extract(onsets, frames, "clean", offset + duration)
    update(81, "正在补音并合并持续音…")
    notes = arrange(notes, samples, rate, onsets, frames, engine, offset + duration, arrangement,
                    lambda: update(88, "正在筛选连贯旋律，减少伴奏与疑似泛音…"))
    candidate_count = notes.candidate_count
    notes = [
        engine.Note(round(note.time - offset, 3), note.duration, note.pitch, note.velocity)
        for note in notes if offset <= note.time < offset + duration
    ]
    if not notes:
        raise ValueError("该区间没有提取到可播放音符，可调整区间重试")
    if len(notes) > 8192:
        raise ValueError(f"已提取 {len(notes)} 个音符，超过板端 8192 个上限，请缩短音频区间")
    engine.write_midi(folder / "converted.mid", notes)
    result = {
        "format": info.format, "subtype": info.subtype, "source_seconds": info.duration,
        "start": start, "seconds": duration, "count": len(notes),
        "arrangement": arrangement, "arrangement_label": ARRANGEMENTS[arrangement],
        "candidate_count": candidate_count,
        "pipeline": "v3 精简 + 补音 + 时值保持" + (" + 旋律保留 v2" if arrangement == "melody" else
                                                    " + 旧版单旋律" if arrangement == "melody_strict" else ""),
        "melody_revision": "recall_v2" if arrangement == "melody" else "baseline",
        "notes": [asdict(note) for note in notes],
    }
    save_json(folder / "result.json", result)
    update(100, f"转换完成，共 {len(notes)} 个音符。")


class Arranged(list):
    candidate_count = 0


def arrange(notes, samples, rate, onsets, frames, engine, end, arrangement, on_melody=None):
    """Shared by the converter and the listening comparison.

    Repeats that the audio shows as one held tone are joined after melody
    selection, so the selection still sees every attack candidate.
    """
    notes = merge_sustained(engine.fill_gaps(notes, onsets, frames, end), onsets, frames, engine)
    level, hop = pitch_levels(samples, rate, fallback=arrangement == "melody")
    if arrangement == "melody":
        if on_melody:
            on_melody()
        result = Arranged(adaptive_melody(notes, onsets, frames, engine, level, hop))
    elif arrangement == "melody_strict":
        result = Arranged(merge_repeats(select_melody(notes, onsets, frames, engine), level, hop))
    else:
        result = Arranged(merge_repeats_by_pitch(notes, level, hop))
    result.candidate_count = len(notes)
    return result


def merge_sustained(notes,onsets,frames,engine):
    """Join weak same-pitch fragments only with continuous model support."""
    by_pitch={}
    for note in notes:
        by_pitch.setdefault(note.pitch,[]).append(note)
    result=[]
    for pitch,group in by_pitch.items():
        group.sort(key=lambda note:note.time)
        previous=group[0]
        column=pitch-engine.PIANO_FIRST
        for note in group[1:]:
            end=previous.time+previous.duration
            first=max(0,round(end/engine.FRAME_SECONDS))
            last=min(len(frames),round(note.time/engine.FRAME_SECONDS)+1)
            onset=min(len(onsets)-1,round(note.time/engine.FRAME_SECONDS))
            support=frames[min(first,last-1):last,column]
            continuous=note.time<=end or (support.size and float((support>=0.22).mean())>=0.65)
            if note.time-end<=0.15 and continuous and onsets[onset,column]<0.62:
                previous=engine.Note(previous.time,round(max(end,note.time+note.duration)-previous.time,3),
                                     pitch,max(previous.velocity,note.velocity))
            else:
                result.append(previous)
                previous=note
        result.append(previous)
    return sorted(result,key=lambda note:(note.time,note.pitch))


if __name__ == "__main__":
    destination = Path(sys.argv[1]).resolve()
    try:
        convert(destination)
    except Exception as exc:
        save_json(destination / "error.json", {"error": str(exc)})
        raise
