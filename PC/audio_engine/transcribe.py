"""Local audio-to-note experiment and V5-style music-box audition renderer."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from functools import lru_cache
from fractions import Fraction
import json
from pathlib import Path
import struct
import sys
from tempfile import mkdtemp
import wave

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "vendor"))

import numpy as np
import onnxruntime as ort
from scipy.signal import find_peaks, resample_poly
import soundfile as sf

MODEL_RATE = 22050
MODEL_SIZE = 43844
MODEL_OVERLAP = 30 * 256
MODEL_HOP = MODEL_SIZE - MODEL_OVERLAP
FRAMES_PER_HOP = 142
FRAME_SECONDS = MODEL_HOP / MODEL_RATE / FRAMES_PER_HOP
MODEL_PATH = ROOT / "vendor/basic_pitch/saved_models/icassp_2022/nmp.onnx"
PLAY_RATE = 48000
PIANO_FIRST = 21

PROFILES = {
    "detail": (0.43, 0.32, 0.065, 12),
    "clean": (0.58, 0.42, 0.095, 6),
}
# v3 register rules, tuned against chroma / onset similarity to the original.
# The original v1 rules stay available as "<profile>_v1" for comparison.
TREBLE_FIRST = 60         # C4 and above: melody register, detect more notes
BASS_LAST = 47            # B2 and below: bass register, thinned
# profile -> (treble onset threshold scale, treble sustain threshold scale)
TREBLE_SCALE = {"clean": (0.70, 0.60), "detail": (0.80, 0.75)}
BASS_SAME_GAP = 0.25      # repeated bass note closer than this is dropped
BASS_MOVE_GAP = 0.12      # a different bass pitch may follow after this
BASS_DUCK = 0.60          # bass velocity scale while melody notes sound nearby
BASS_DUCK_WINDOW = 0.40   # seconds; with no treble nearby the bass keeps its level
# A treble note admitted ONLY by the lowered thresholds is dropped when it sits an
# octave / octave+fifth / two octaves above a simultaneous note that is much louder.
OVERTONE_INTERVALS = (12, 19, 24)
OVERTONE_VELOCITY_GAP = 25
# Music-box arrangement, applied after extraction. A tine falls to -20 dB in about
# 0.8 s, so held strings / pads leave silence. 1) In a silent stretch, recover the
# most prominent pitch the model still hears; 2) re-strike long notes evenly.
GAP_MIN_SECONDS = 0.40      # only stretches with no sounding note this long
GAP_SUSTAIN = 0.30          # model sustain needed to recover a note there
GAP_RELATIVE = 0.60         # recovered run stays above 60% of its own peak
GAP_MIN_RUN = 0.30
RESTRIKE_PIECE = 0.75      # a long note is split evenly into pieces of about this length
RESTRIKE_VELOCITY = 0.80
# version -> (extract profile, apply arrangement)
VERSIONS = {
    "clean": ("clean", True), "detail": ("detail", True),
    "clean_plain": ("clean", False), "detail_plain": ("detail", False),
    "clean_v1": ("clean_v1", False), "detail_v1": ("detail_v1", False),
}

SAMPLES = [
    ("canon", "Pachelbel's Canon", "Pachelbel's_Canon_01.wav", 0),
    ("ludlows", "The Ludlows", "James Horner - The Ludlows (From Legends Of The Fall Sound [mqms2].flac", 8),
    ("starjump", "星际跃迁", "NightarcP - 星际跃迁 [mqms].ogg", 16),
    ("sun", "Sun", "Steerner Martell - Sun.mp3", 16),
    ("origin", "Origin Reprise", "TheFatRat - Origin Reprise [mqms2].mp3", 8),
]


@dataclass(frozen=True)
class Note:
    time: float
    duration: float
    pitch: int
    velocity: int


@lru_cache(maxsize=1)
def model():
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    options.inter_op_num_threads = 1
    return ort.InferenceSession(
        MODEL_PATH.read_bytes(), sess_options=options, providers=["CPUExecutionProvider"]
    )


def read_clip(path: Path, start: float, seconds: float, *, pre_roll=0):
    if not np.isfinite(start) or not 0 <= start or not 0.2 <= seconds <= 60:
        raise ValueError("要求起始时间 ≥ 0，片段时长为 0.2–60 秒")
    info = sf.info(path)
    if start >= info.duration:
        raise ValueError(f"起始时间超出音频总时长 {info.duration:.2f} 秒")
    first = round(start * info.samplerate)
    last = min(info.frames, first + round(seconds * info.samplerate))
    context_first = max(0, first - round(pre_roll * info.samplerate))
    samples, rate = sf.read(path, start=context_first, stop=last, dtype="float32", always_2d=True)
    if not samples.size or not np.isfinite(samples).all():
        raise ValueError("音频采样为空或包含无效数值")
    return samples, rate, info, first - context_first


def activations(samples, rate):
    mono = np.mean(samples, axis=1, dtype=np.float32)
    # An out-of-phase stereo mix can nearly cancel in mono.
    if np.mean(mono ** 2) < 0.05 * np.max(np.mean(samples ** 2, axis=0)):
        mono = samples[:, np.argmax(np.mean(samples ** 2, axis=0))]
    ratio = Fraction(MODEL_RATE, rate)
    if ratio != 1:
        mono = resample_poly(mono, ratio.numerator, ratio.denominator)
    peak = float(np.max(np.abs(mono)))
    if peak < 1e-5:
        length = int(np.ceil(len(mono) / MODEL_RATE / FRAME_SECONDS))
        return np.zeros((length, 88), dtype=np.float32), np.zeros((length, 88), dtype=np.float32)
    mono = np.asarray(mono * min(3.0, 0.95 / peak), dtype=np.float32)
    padded = np.pad(mono, (MODEL_OVERLAP // 2, MODEL_SIZE))
    # The center frames cover one hop per window.
    starts = range(0, len(mono), MODEL_HOP)
    session = model()
    input_name = session.get_inputs()[0].name
    onset_chunks, note_chunks = [], []
    for offset in range(0, len(starts), 4):
        batch = np.stack([padded[i:i + MODEL_SIZE] for i in starts[offset:offset + 4]])[..., None]
        onsets, notes = session.run(
            ["StatefulPartitionedCall:2", "StatefulPartitionedCall:1"],
            {input_name: batch},
        )
        onset_chunks.append(onsets[:, 15:-15].reshape(-1, 88))
        note_chunks.append(notes[:, 15:-15].reshape(-1, 88))
    length = int(np.ceil(len(mono) / MODEL_RATE / FRAME_SECONDS))
    return np.concatenate(onset_chunks)[:length], np.concatenate(note_chunks)[:length]


def note_end(sustain_curve, start, limit, sustain_threshold):
    """Last frame before 7 consecutive frames under the sustain threshold."""
    end = start
    quiet = 0
    for frame in range(start, limit):
        quiet = quiet + 1 if sustain_curve[frame] < sustain_threshold else 0
        if quiet >= 7:
            break
        if quiet == 0:
            end = frame + 1
    return end, quiet >= 7


def thin_bass(notes):
    """One bass note at a time, no dense repeats, quieter under a melody.

    Electronic tracks pump the same bass note on every beat, and the 8 music-box
    voices then steal melody notes. A bass-only passage (Canon's opening) keeps
    its line and level because nothing above it triggers the ducking.
    """
    bass = sorted((n for n in notes if n.pitch <= BASS_LAST), key=lambda n: n.time)
    upper = [n for n in notes if n.pitch > BASS_LAST]
    kept = []
    index = 0
    while index < len(bass):
        end = index + 1
        while end < len(bass) and bass[end].time - bass[index].time < 0.045:
            end += 1
        strongest = max(bass[index:end], key=lambda n: n.velocity)
        if not kept:
            kept.append(strongest)
        else:
            gap = BASS_SAME_GAP if strongest.pitch == kept[-1].pitch else BASS_MOVE_GAP
            if strongest.time - kept[-1].time >= gap:
                kept.append(strongest)
        index = end
    treble = [n.time for n in upper if n.pitch >= TREBLE_FIRST]
    ducked = [
        Note(n.time, n.duration, n.pitch, max(1, round(n.velocity * BASS_DUCK)))
        if any(abs(t - n.time) <= BASS_DUCK_WINDOW for t in treble) else n
        for n in kept
    ]
    return upper + ducked


def extract(onsets, frames, profile, duration):
    """profile: "clean"/"detail" use the v3 rules; "clean_v1"/"detail_v1" the originals."""
    legacy = profile.endswith("_v1")
    base = profile.removesuffix("_v1")
    onset_threshold, sustain_threshold, minimum_seconds, onset_limit = PROFILES[base]
    treble_onset, treble_sustain = (1.0, 1.0) if legacy else TREBLE_SCALE[base]
    minimum_frames = max(3, round(minimum_seconds / FRAME_SECONDS))
    candidates = []
    for column in range(88):
        pitch = column + PIANO_FIRST
        treble = pitch >= TREBLE_FIRST
        column_onset = onset_threshold * (treble_onset if treble else 1.0)
        column_sustain = sustain_threshold * (treble_sustain if treble else 1.0)
        onset_curve = onsets[:, column]
        sustain_curve = frames[:, column]
        indices, _ = find_peaks(np.pad(onset_curve, (1, 1)), height=column_onset, distance=5)
        indices = [int(index) - 1 for index in indices]
        for index, start in enumerate(indices):
            next_start = indices[index + 1] if index + 1 < len(indices) else len(sustain_curve)
            limit = min(next_start, start + round(6 / FRAME_SECONDS))
            if limit - start < minimum_frames:
                continue
            end, _ = note_end(sustain_curve, start, limit, column_sustain)
            if end - start < minimum_frames:
                continue
            attack = sustain_curve[start:min(end, start + 12)]
            confidence = float(onset_curve[start])
            support = float(np.mean(attack))
            if support < column_sustain * 0.85:
                continue
            time = round(start * FRAME_SECONDS, 3)
            if time >= duration:
                continue
            hold = min(duration - time, (end - start) * FRAME_SECONDS)
            velocity = int(np.clip(round(30 + 83 * support), 1, 127))
            note = Note(time, round(hold, 3), pitch, velocity)
            boosted = False
            if treble and column_sustain != sustain_threshold:
                # Would the unscaled (v1) thresholds have rejected this note?
                plain_end, _ = note_end(sustain_curve, start, limit, sustain_threshold)
                plain_support = float(np.mean(sustain_curve[start:min(max(plain_end, start + 1), start + 12)]))
                boosted = (
                    confidence < onset_threshold
                    or plain_end - start < minimum_frames
                    or plain_support < sustain_threshold * 0.85
                )
            candidates.append((note, confidence * support, boosted))

    # Limit dense bursts while retaining their measured onset times.
    candidates.sort(key=lambda item: item[0].time)
    selected = []
    index = 0
    while index < len(candidates):
        start = candidates[index][0].time
        end = index + 1
        while end < len(candidates) and candidates[end][0].time - start < 0.045:
            end += 1
        group = sorted(candidates[index:end], key=lambda item: item[1], reverse=True)[:onset_limit]
        for note, _, boosted in group:
            if boosted and any(
                note.pitch - other.pitch in OVERTONE_INTERVALS
                and other.velocity >= note.velocity + OVERTONE_VELOCITY_GAP
                for other, _, _ in group
            ):
                continue
            selected.append(note)
        index = end
    if not legacy:
        selected = thin_bass(selected)
    return sorted(selected, key=lambda note: (note.time, note.pitch))


def fill_gaps(notes, onsets, frames, duration):
    """Add the strongest sustained pitch inside each stretch where nothing sounds."""
    notes = list(notes)
    total = min(len(frames), round(duration / FRAME_SECONDS))
    search = round(0.15 / FRAME_SECONDS)
    for _ in range(200):
        covered = np.zeros(len(frames), dtype=bool)
        for note in notes:
            first = round(note.time / FRAME_SECONDS)
            covered[first:round((note.time + note.duration) / FRAME_SECONDS) + 1] = True
        best = None
        gap_start = 0
        while gap_start < total:
            if covered[gap_start]:
                gap_start += 1
                continue
            gap_end = gap_start
            while gap_end < total and not covered[gap_end]:
                gap_end += 1
            if (gap_end - gap_start) * FRAME_SECONDS >= GAP_MIN_SECONDS:
                for column in range(88):
                    curve = frames[gap_start:gap_end, column]
                    if curve.max() < GAP_SUSTAIN:
                        continue
                    strong = curve >= max(GAP_SUSTAIN, GAP_RELATIVE * curve.max())
                    run = 0
                    while run < len(curve):
                        if not strong[run]:
                            run += 1
                            continue
                        run_end = run
                        while run_end < len(curve) and strong[run_end]:
                            run_end += 1
                        if (run_end - run) * FRAME_SECONDS >= GAP_MIN_RUN:
                            mean = float(curve[run:run_end].mean())
                            weight = mean * (run_end - run)
                            if best is None or weight > best[0]:
                                best = (weight, gap_start + run, gap_start + run_end, column, mean)
                        run = run_end
            gap_start = gap_end
        if best is None:
            break
        _, first, last, column, mean = best
        lower = max(0, first - search)
        first = lower + int(np.argmax(onsets[lower:first + search + 1, column]))
        velocity = int(np.clip(round(30 + 83 * mean), 1, 127))
        notes.append(Note(round(first * FRAME_SECONDS, 3), round((last - first) * FRAME_SECONDS, 3),
                          column + PIANO_FIRST, velocity))
    return sorted(notes, key=lambda note: (note.time, note.pitch))


def restrike(notes):
    """Split each long note evenly into ~0.75 s strikes, where no other note starts.

    Even division follows the note's own length, so a 1.5 s chord is re-struck at
    its half-way point (Canon's half bar) without having to estimate the tempo.
    """
    starts = [note.time for note in notes]
    result = []
    for note in notes:
        pieces = max(1, round(note.duration / RESTRIKE_PIECE))
        piece = note.duration / pieces
        times = [note.time]
        for index in range(1, pieces):
            moment = note.time + index * piece
            if not any(moment - 0.5 * piece <= other <= moment + 0.1
                       for other in starts if other != note.time):
                times.append(moment)
        ends = times[1:] + [note.time + note.duration]
        for index, (begin, end) in enumerate(zip(times, ends)):
            velocity = note.velocity if index == 0 else max(1, round(note.velocity * RESTRIKE_VELOCITY))
            result.append(Note(round(begin, 3), round(end - begin, 3), note.pitch, velocity))
    return sorted(result, key=lambda note: (note.time, note.pitch))


def preview_normalize(samples, peak_limit=0.80, rms_target=0.10):
    peak = float(np.max(np.abs(samples), initial=0.0))
    if peak <= 1e-9:
        return samples
    rms = float(np.sqrt(np.mean(np.square(samples, dtype=np.float64))))
    return samples * min(peak_limit / peak, rms_target / rms)


@lru_cache(maxsize=256)
def tine(pitch, length):
    rate = PLAY_RATE
    step = round(440 * 2 ** ((pitch - 69) / 12) * 2 ** 32 / rate)
    sample = np.arange(length, dtype=np.int64)
    attack = np.minimum(sample / 32, 1)
    tail = np.maximum(sample - 32, 0)
    table = np.rint(32767 * np.sin(np.pi * np.arange(65) / 128)) / 32767
    audio = np.zeros(length, dtype=np.float32)
    # V5 phase table and four partials. Its integer envelope is approximated here.
    for index, increment in enumerate((step, step * 11 // 4, step * 173 // 32, step * 143 // 16)):
        if increment >= 0x70000000:
            continue
        phase = (sample * increment) & 0xFFFFFFFF
        position = (phase >> 24) & 63
        position = np.where(phase & (1 << 30), 64 - position, position)
        carrier = np.where(phase & (1 << 31), -table[position], table[position])
        decay = np.exp(-tail / (2 ** (14 - index)))
        audio += np.asarray(carrier * attack * decay / (2 ** (index + 1)), dtype=np.float32)
    return audio


def render_bell(notes, seconds):
    audio = np.zeros(round((seconds + 2.2) * PLAY_RATE), dtype=np.float32)
    sample_positions = [round(note.time * PLAY_RATE) for note in notes]
    for index, (note, start) in enumerate(zip(notes, sample_positions)):
        length = min(3 * PLAY_RATE, len(audio) - start)
        # V5 uses eight voices in round-robin order.
        if index + 8 < len(notes):
            length = min(length, sample_positions[index + 8] - start)
        if length > 0:
            length_rounded = min(3 * PLAY_RATE, ((length + 1023) // 1024) * 1024)
            audio[start:start + length] += tine(note.pitch, length_rounded)[:length] * (note.velocity / 127)
    return preview_normalize(audio)


def write_wave(path, samples, rate):
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1 if samples.ndim == 1 else samples.shape[1])
        wav.setsampwidth(2)
        wav.setframerate(rate)
        pcm = np.rint(np.clip(samples, -1, 1) * 32767).astype("<i2")
        wav.writeframes(pcm.tobytes())


def vlq(number):
    packed = bytearray([number & 127])
    while number >= 128:
        number >>= 7
        packed.insert(0, (number & 127) | 128)
    return packed


def write_midi(path, notes):
    # 500000 microseconds per quarter and 500 PPQN give 1 tick per ms.
    messages = []
    for note in notes:
        start = round(note.time * 1000)
        stop = max(start + 1, round((note.time + note.duration) * 1000))
        messages.extend(((start, 1, note.pitch, note.velocity), (stop, 0, note.pitch, 0)))
    track = bytearray(b"\x00\xff\x51\x03\x07\xa1\x20")
    previous = 0
    for time, on, pitch, velocity in sorted(messages):
        track.extend(vlq(time - previous))
        track.extend((0x90 if on else 0x80, pitch, velocity))
        previous = time
    track.extend(b"\x00\xff\x2f\x00")
    path.write_bytes(
        b"MThd" + struct.pack(">IHHH", 6, 0, 1, 500)
        + b"MTrk" + struct.pack(">I", len(track)) + track
    )


def analyze(path, key, title, start, seconds, output):
    print(f"分析 {title}（{start:.1f} 秒起）…", flush=True)
    context, rate, info, offset_frames = read_clip(path, start, seconds, pre_roll=0.7)
    samples = context[offset_frames:]
    duration = len(samples) / rate
    source_name = f"{key}_original.wav"
    write_wave(output / source_name, preview_normalize(samples), rate)
    onsets, frames = activations(context, rate)
    offset = offset_frames / rate
    versions = {}
    for profile, (rules, arranged) in VERSIONS.items():
        extracted = extract(onsets, frames, rules, offset + duration)
        if arranged:
            extracted = restrike(fill_gaps(extracted, onsets, frames, offset + duration))
        notes = [
            Note(round(note.time - offset, 3), note.duration, note.pitch, note.velocity)
            for note in extracted
            if offset <= note.time < offset + duration
        ]
        bell_name, midi_name = f"{key}_{profile}.wav", f"{key}_{profile}.mid"
        write_wave(output / bell_name, render_bell(notes, duration), PLAY_RATE)
        write_midi(output / midi_name, notes)
        versions[profile] = {"audio": bell_name, "midi": midi_name, "notes": [asdict(n) for n in notes]}
        print(f"  {profile}: {len(notes)} 个音符", flush=True)
    return {
        "title": title, "filename": path.name, "extension": path.suffix.upper().lstrip("."),
        "format": info.format, "subtype": info.subtype, "start": start,
        "seconds": round(duration, 3), "original": source_name, "versions": versions,
    }


def make_mp3_fixture(output):
    import lameenc

    rate = 44100
    raw = np.zeros(round(4.4 * rate), dtype=np.float32)
    for time, chord in [(0.30, (60,)), (1.10, (64,)), (1.90, (67,)), (2.70, (60, 64, 67))]:
        t = np.arange(round(0.55 * rate)) / rate
        envelope = np.minimum(t / 0.012, 1) * np.exp(-t * 5) * np.minimum((0.55 - t) / 0.035, 1)
        for pitch in chord:
            w = 2 * np.pi * (440 * 2 ** ((pitch - 69) / 12)) * t
            first = round(time * rate)
            raw[first:first + len(t)] += (0.24 * np.sin(w) + 0.08 * np.sin(2 * w)) * envelope
    encoder = lameenc.Encoder()
    encoder.set_bit_rate(128)
    encoder.set_in_sample_rate(rate)
    encoder.set_channels(1)
    encoder.set_quality(2)
    path = output / "mp3_fixture.mp3"
    path.write_bytes(encoder.encode(np.rint(raw * 32767).astype("<i2").tobytes()) + encoder.flush())
    return path


def make_report(reports, output, seconds, verify=False):
    output.mkdir(exist_ok=True)
    data = [analyze(path, key, title, start, seconds, output)
            for key, title, path, start in reports]
    if verify:
        fixture = make_mp3_fixture(output)
        test = analyze(fixture, "mp3_test", "MP3 单音与和弦校验", 0, 4.4, output)
        if test["format"] not in ("MP3", "MPEG"):
            raise RuntimeError(f"测试文件未识别为 MPEG 音频：{test['format']}")
        expected = [(0.30, 60), (1.10, 64), (1.90, 67), (2.70, 60), (2.70, 64), (2.70, 67)]
        for version in test["versions"].values():
            version["target_hits"] = sum(
                any(note["pitch"] == pitch and abs(note["time"] - time) < 0.12
                    for note in version["notes"])
                for time, pitch in expected
            )
        test["fixture"] = True
        data.append(test)
    (output / "result.js").write_text(
        "window.TRANSCRIPTION = " + json.dumps(data, ensure_ascii=False, allow_nan=False) + ";\n",
        encoding="utf-8",
    )
    report = output / "试听.html"
    report.write_bytes((ROOT / "report.html").read_bytes())
    print(f"完成。打开 {report}", flush=True)
    return report


def custom_report(paths, start, seconds):
    parent = ROOT / "自选结果"
    parent.mkdir(exist_ok=True)
    destination = Path(mkdtemp(prefix="试听_", dir=parent))
    reports = [(f"clip_{index + 1}", path.stem, path.resolve(), start)
               for index, path in enumerate(paths)]
    return make_report(reports, destination, seconds)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio", nargs="*", type=Path, help="省略时分析预置曲目")
    parser.add_argument("--start", type=float, default=0, help="自选文件的起点（秒）")
    parser.add_argument("--seconds", type=float, default=18)
    args = parser.parse_args()
    if args.audio:
        custom_report(args.audio, args.start, args.seconds)
    else:
        reports = [(key, title, ROOT.parent / name, start) for key, title, name, start in SAMPLES]
        make_report(reports, ROOT / "试听结果", args.seconds, verify=True)


if __name__ == "__main__":
    main()
