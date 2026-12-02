"""Select one continuous melody line from polyphonic note candidates.

This is an arrangement heuristic over Basic Pitch evidence, not instrument
separation. It keeps original note attacks and durations where possible.
"""
from dataclasses import dataclass
from bisect import bisect_left, bisect_right
import math
from fractions import Fraction

import numpy as np

# A chord's top voice wins ties against lower voices of comparable confidence
# (piano melody over its own accompaniment). Tuned on The Ludlows: restores the
# opening's C#5 / A5 melody notes and leaves both orchestral sections unchanged.
TOP_VOICE_BONUS = 0.08
TOP_VOICE_RATIO = 0.85     # "comparable" = at least 85% of the group's best confidence
TOP_VOICE_WINDOW = 0.05    # seconds; candidates starting this close form one chord


@dataclass
class Candidate:
    note: object
    start: int
    stop: int
    confidence: float
    onset: float
    support: float
    harmonic: float = 0.0
    top: bool = False


def merge_repeats(notes, level, hop, gap=0.10, rise_db=6.0):
    """Join consecutive same-pitch notes that the audio shows as one held tone.

    Basic Pitch fires repeated onsets on bowed / blown sustained notes (bow
    changes, vibrato). A real re-strike raises the level of that pitch band;
    a held orchestral tone does not. ``level`` is the band level in dB,
    [88 pitches, frames] at ``hop`` seconds per frame (see pitch_levels).
    """
    result = []
    for note in sorted(notes, key=lambda n: n.time):
        previous = result[-1] if result else None
        if (previous is not None and previous.pitch == note.pitch
                and note.time - (previous.time + previous.duration) <= gap
                and level is not None):
            row = level[note.pitch - 21]
            here = round(note.time / hop)
            before = row[max(0, here - round(0.05 / hop)):here + 1]
            after = row[here:here + round(0.08 / hop)]
            if before.size and after.size and float(after.max() - before.min()) < rise_db:
                result[-1] = type(note)(previous.time,
                                        round(note.time + note.duration - previous.time, 3),
                                        previous.pitch, max(previous.velocity, note.velocity))
                continue
        result.append(note)
    return result


def merge_repeats_by_pitch(notes, level, hop):
    """merge_repeats applied to each pitch separately (polyphonic arrangement)."""
    by_pitch = {}
    for note in notes:
        by_pitch.setdefault(note.pitch, []).append(note)
    merged = []
    for group in by_pitch.values():
        merged.extend(merge_repeats(group, level, hop))
    return sorted(merged, key=lambda note: (note.time, note.pitch))


def pitch_levels(samples, rate, hop_samples=256, fallback=True):
    """Band level (dB) of each piano key, from a 3-bins-per-semitone CQT.

    Uses CQT when available, otherwise a SciPy STFT bank. The fallback keeps
    repeat detection working in the actual player environment without librosa.
    """
    try:
        import librosa
    except ImportError:
        return stft_pitch_levels(samples, rate, hop_samples) if fallback else (None, None)
    mono = np.mean(samples, axis=1, dtype=np.float32) if samples.ndim == 2 else samples
    mono = librosa.resample(mono.astype(np.float32), orig_sr=rate, target_sr=22050)
    spectrum = np.abs(librosa.cqt(mono, sr=22050, hop_length=hop_samples,
                                  fmin=librosa.note_to_hz("A0"), n_bins=88 * 3, bins_per_octave=36))
    level = librosa.amplitude_to_db(spectrum, ref=np.max).reshape(88, 3, -1).max(axis=1)
    return level, hop_samples / 22050


def stft_pitch_levels(samples, rate, hop_samples=256):
    """Per-semitone log-energy envelopes; no new model or optional library.

    2048-sample centered Hann windows trade bass resolution for attack timing.
    These levels validate same-pitch attacks, not the pitch identity itself.
    """
    from scipy.signal import resample_poly, stft
    audio = np.asarray(samples, dtype=np.float32)
    if audio.ndim == 2:
        mono = audio.mean(axis=1)
        if np.mean(mono ** 2) < .05 * np.max(np.mean(audio ** 2, axis=0)):
            mono = audio[:, np.argmax(np.mean(audio ** 2, axis=0))]
    else:
        mono = audio
    ratio = Fraction(22050, int(rate))
    if ratio != 1:
        mono = resample_poly(mono, ratio.numerator, ratio.denominator)
    if len(mono) < 2048:
        mono = np.pad(mono, (0, 2048 - len(mono)))
    freqs, _, spectrum = stft(mono, fs=22050, nperseg=2048, noverlap=2048-hop_samples,
                              boundary="zeros", padded=True)
    magnitude = np.abs(spectrum)
    bands = []
    for pitch in range(21, 109):
        frequency = 440 * 2 ** ((pitch - 69) / 12)
        selected = np.flatnonzero((freqs >= frequency / 2 ** (1 / 24)) &
                                  (freqs <= frequency * 2 ** (1 / 24)))
        if not len(selected):
            selected = [int(np.argmin(np.abs(freqs-frequency)))]
        bands.append(magnitude[selected].max(axis=0))
    bands = np.asarray(bands)
    reference = max(float(bands.max()), 1e-10)
    return np.maximum(-100, 20*np.log10(np.maximum(bands, reference*1e-5)/reference)), hop_samples/22050


def merge_held_melody(notes, level, hop):
    """Conservatively join continuous same-pitch notes, retaining true attacks.

    A level valley followed by a rise is a real re-attack. Steady vibrato or
    bowed-note model onsets alone do not retrigger the music-box oscillator.
    Silence gaps >=120 ms and changes to another note are never bridged.
    """
    if level is None:
        return list(notes)
    result = []
    for note in sorted(notes, key=lambda n: n.time):
        old = result[-1] if result else None
        gap = note.time - (old.time+old.duration) if old else math.inf
        if old is not None and old.pitch == note.pitch and gap <= .10:
            row = level[note.pitch-21]
            center = round(note.time/hop)
            before = row[max(0, center-round(.09/hop)):max(1, center)]
            after = row[center:min(len(row), center+round(.07/hop)+1)]
            bridge = row[max(0, round((old.time+old.duration)/hop)-1):center+1]
            if before.size and after.size:
                rise = float(after.max()-before.min())
                continuous = not bridge.size or float(bridge.min()) >= min(float(before.max()),float(after.max()))-10
                # Bow changes/vibrato can modulate level by several dB. A
                # continuous same pitch needs a substantial attack to retrigger.
                if rise < 9 and continuous:
                    stop = max(old.time+old.duration, note.time+note.duration)
                    result[-1] = type(note)(old.time, round(stop-old.time,3),old.pitch,max(old.velocity,note.velocity))
                    continue
        result.append(note)
    return result


def preserve_melody(notes, onsets, frames, engine, level=None, hop=None):
    """Keep the existing primary path plus one coherent supported alternative.

    Strict monophony is lossy on orchestral mixtures: a louder inner part can
    win every frame. Recover a bounded second line from notes already detected,
    rather than globally lowering thresholds or adding arbitrary high pitches.
    """
    primary = merge_held_melody(select_melody(notes, onsets, frames, engine), level, hop)
    if not primary:
        return []
    candidates = []
    for note in notes:
        nearby = [n for n in primary if n.time <= note.time+.15 and n.time+n.duration >= note.time-.15]
        if not nearby:
            nearby = sorted(primary, key=lambda n: abs(n.time-note.time))[:2]
        if not nearby or any(n.pitch == note.pitch and
                             n.time < note.time+note.duration and n.time+n.duration > note.time-.03
                             for n in nearby):
            continue
        first = max(0,min(len(frames)-1,round(note.time/engine.FRAME_SECONDS)))
        last = max(first+1,min(len(frames),round((note.time+note.duration)/engine.FRAME_SECONDS)))
        column = note.pitch-engine.PIANO_FIRST
        support = float(frames[first:last,column].mean())
        onset = float(onsets[max(0,first-2):min(len(onsets),first+4),column].max())
        anchor = min(nearby,key=lambda n:abs(n.pitch-note.pitch))
        distance = note.pitch-anchor.pitch
        if note.duration < .085 or support < .28 or onset < .38:
            continue
        # A nearby lower melody is allowed. Very remote extremes need strong
        # independent evidence; this avoids treating every overtone as a line.
        if not -7 <= distance <= 19:
            continue
        confidence = .55*support+.35*onset+.10*min(note.duration/.25,1)
        candidates.append((note,confidence,onset,support))
    candidates.sort(key=lambda item:(item[0].time,item[0].pitch))
    if not candidates:
        return primary
    # Require neighbors in a plausible phrase, unless an isolated note has
    # particularly strong evidence. Confidence here is model evidence only.
    viable = []
    for i,item in enumerate(candidates):
        note,confidence,onset,support = item
        neighbors = [other for j,other in enumerate(candidates) if i!=j and
                     .06 <= abs(note.time-other[0].time) <= 1.25 and
                     abs(note.pitch-other[0].pitch) <= 7]
        if neighbors or (confidence>=.68 and onset>=.78 and note.duration>=.18):
            viable.append(item)
    # Use the same whole-phrase path optimization for the supplementary line.
    # Greedily taking every eligible onset cuts held tones into short pieces.
    extras = select_melody([item[0] for item in viable],onsets,frames,engine)
    extras = merge_held_melody(extras,level,hop)
    # Avoid overlapping same-pitch MIDI notes across the two lines. MIDI Note
    # Off pairing and V8 retrigger semantics must not shorten a held replacement.
    distinct = []
    for extra in extras:
        segments = [(extra.time,extra.time+extra.duration)]
        for main in primary:
            if main.pitch != extra.pitch:
                continue
            left,right = main.time,main.time+main.duration
            clipped = []
            for begin,end in segments:
                if end<=left or begin>=right:
                    clipped.append((begin,end))
                else:
                    if left-begin>=.085:clipped.append((begin,left))
                    if end-right>=.085:clipped.append((right,end))
            segments = clipped
        distinct.extend(engine.Note(round(begin,3),round(end-begin,3),extra.pitch,extra.velocity)
                        for begin,end in segments if end-begin>=.085)
    return sorted(primary+distinct,key=lambda n:(n.time,n.pitch))


def clear_attack_regions(notes, level, hop):
    """Classify local texture, not instrument identity or absolute song time.

    Piano-like attacks show sharp band-level rises. Bowed/sustained mixtures
    tend to have weaker new attacks. A robust six-second neighborhood avoids
    switching strategy on every individual note. No source-separation model.
    """
    times=[]
    rises=[]
    for note in notes:
        if note.pitch < 55:
            continue
        row=level[note.pitch-21]
        center=round(note.time/hop)
        before=row[max(0,center-7):max(1,center)]
        after=row[center:min(len(row),center+6)]
        if before.size and after.size:
            times.append(note.time)
            rises.append(float(after.max()-np.quantile(before,.2)))
    order=np.argsort(times)
    times=np.asarray(times)[order]
    rises=np.asarray(rises)[order]

    def is_clear(moment):
        decisions=[]
        # Segment edges may start inside an already ringing note. Evaluate the
        # nearest full neighborhood instead of interpreting the file cut as a
        # real musical onset with zero pre-history.
        duration=level.shape[1]*hop
        center_min=min(3,duration/2)
        center_max=max(center_min,duration-3)
        for center in (moment-2,moment-1,moment,moment+1,moment+2):
            center=max(center_min,min(center_max,center))
            first=np.searchsorted(times,center-3)
            last=np.searchsorted(times,center+3,side="right")
            local=rises[first:last]
            if len(local)<4:
                first=np.searchsorted(times,center-6)
                last=np.searchsorted(times,center+6,side="right")
                local=rises[first:last]
            decisions.append(bool(len(local)>=4 and np.median(local)>=10))
        return sum(decisions)>=3
    return is_clear


# V8.1 sustained-passage arrangement: subtractive, so the top voice is never
# out-scored by a louder held accompaniment (the monophonic path's weakness).
SUSTAINED_VOICES = 3      # top voice + up to two more, counting notes still sounding
SUSTAINED_BELOW = 19      # extra voices at most this many semitones under the top voice
SUSTAINED_GROUP = 0.05    # seconds; notes starting this close form one chord
OVERTONE_INTERVALS = (12, 19, 24)
OVERTONE_GAP = 10         # an upper note this much quieter than its root is an overtone
BASS_LAST = 55            # clear-attack passages: MIDI 55 and below play at 80% velocity
BASS_VELOCITY = 0.80


def _overtone(note, chord):
    return OVERTONE_GAP is not None and any(
        note.pitch - other.pitch in OVERTONE_INTERVALS and other.velocity >= note.velocity + OVERTONE_GAP
        for other in chord)


def thin_sustained(notes):
    """Keep every chord's top non-overtone voice; drop only what exceeds the cap.

    Selecting one path through all notes lets a long, louder accompaniment win
    over a moving melody. Here nothing competes with the top voice: per onset
    group it is always kept, then up to SUSTAINED_VOICES - 1 nearby voices by
    velocity. Remote bass (> SUSTAINED_BELOW below the top) is not added. When
    the cap is reached, held notes below the new top voice are shortened,
    lowest first; a held note above it (a sustained melody) is never cut.
    """
    ordered = sorted(notes, key=lambda n: (n.time, -n.pitch))
    kept = []
    index = 0
    while index < len(ordered):
        end = index + 1
        while end < len(ordered) and ordered[end].time - ordered[index].time <= SUSTAINED_GROUP:
            end += 1
        chord = ordered[index:end]
        index = end
        clean = [n for n in chord if not _overtone(n, chord)]
        if not clean:
            continue
        top = max(clean, key=lambda n: n.pitch)
        moment = min(n.time for n in chord)
        chosen = [top]
        for note in sorted(clean, key=lambda n: -n.velocity):
            if note is not top and 0 < top.pitch - note.pitch <= SUSTAINED_BELOW:
                chosen.append(note)
        held = [i for i, n in enumerate(kept)
                if n.time < moment - SUSTAINED_GROUP and n.time + n.duration > moment + SUSTAINED_GROUP]
        chosen = chosen[:max(1, SUSTAINED_VOICES - len(held))] if len(held) < SUSTAINED_VOICES else [top]
        excess = len(held) + len(chosen) - SUSTAINED_VOICES
        for i in sorted(held, key=lambda i: kept[i].pitch):
            if excess <= 0:
                break
            old = kept[i]
            if old.pitch >= top.pitch or moment - old.time < 0.085:
                continue
            kept[i] = type(old)(old.time, round(moment - old.time, 3), old.pitch, old.velocity)
            excess -= 1
        kept.extend(chosen)
    return sorted(kept, key=lambda n: (n.time, n.pitch))


def cap_polyphony(notes, cap=SUSTAINED_VOICES):
    """Guarantee at most ``cap`` simultaneous notes, never cutting the highest one.

    Joining held same-pitch notes can re-extend a note past a later chord, so
    the cap is enforced again on the final list. The lowest sounding note is
    shortened to the new onset; if that leaves under 85 ms it is removed.
    """
    result = []
    for note in sorted(notes, key=lambda n: (n.time, -n.pitch)):
        while True:
            active = [i for i, n in enumerate(result) if n.time + n.duration > note.time + 1e-6]
            if len(active) < cap:
                break
            highest = max([note.pitch] + [result[i].pitch for i in active])
            lower = sorted((i for i in active if result[i].pitch < highest), key=lambda i: result[i].pitch)
            if not lower:      # the new note is below everything sounding: drop it
                note = None
                break
            old = result[lower[0]]
            if note.time - old.time >= 0.085:
                result[lower[0]] = type(old)(old.time, round(note.time - old.time, 3), old.pitch, old.velocity)
            else:
                result.pop(lower[0])
        if note is not None:
            result.append(note)
    return sorted(result, key=lambda n: (n.time, n.pitch))


def _merge_held_by_pitch(notes, level, hop):
    by_pitch = {}
    for note in notes:
        by_pitch.setdefault(note.pitch, []).append(note)
    merged = []
    for group in by_pitch.values():
        merged.extend(merge_held_melody(group, level, hop))
    return sorted(merged, key=lambda n: (n.time, n.pitch))


def adaptive_melody(notes,onsets,frames,engine,level,hop):
    """V8.1: rich clear-attack passages, top-voice-preserving sustained passages.

    Both branches start from the 丰富伴奏 result (same-pitch fragments already
    joined by merge_repeats_by_pitch), so neither adds notes it did not have.
    Clear-attack regions keep it unchanged except quieter bass. Sustained
    regions remove overtones, remote bass and voices beyond the cap, then join
    held same-pitch notes. Transition clipping prevents one strategy leaking
    across the other.
    """
    if not notes:
        return []
    is_clear=clear_attack_regions(notes,level,hop)
    base=merge_repeats_by_pitch(notes,level,hop)
    rich=[engine.Note(n.time,n.duration,n.pitch,max(1,round(n.velocity*BASS_VELOCITY)) if n.pitch<=BASS_LAST else n.velocity)
          for n in base if is_clear(n.time)]
    sparse=cap_polyphony(_merge_held_by_pitch(thin_sustained([n for n in base if not is_clear(n.time)]),level,hop))
    # Clip sparse notes only where the clear-attack strategy is already audible
    # at the same pitch. Clear-attack notes themselves are kept intact.
    selected=[]
    for note in sparse:
        segments=[(note.time,note.time+note.duration)]
        for other in rich:
            if other.pitch!=note.pitch:continue
            a,b=other.time,other.time+other.duration
            clipped=[]
            for begin,end in segments:
                if end<=a or begin>=b:clipped.append((begin,end))
                else:
                    if a-begin>=.085:clipped.append((begin,a))
                    if end-b>=.085:clipped.append((b,end))
            segments=clipped
        selected.extend(engine.Note(round(begin,3),round(end-begin,3),note.pitch,note.velocity)
                        for begin,end in segments if end-begin>=.085)
    return sorted(rich+selected,key=lambda n:(n.time,n.pitch))


def select_melody(notes, onsets, frames, engine):
    """Return a monophonic path, allowing rests and deliberate same-note attacks.

    A state can continue its current note or enter a newly starting candidate.
    It cannot jump into a fading accompaniment midway through that note. The
    dynamic program balances sustained evidence, attack evidence, pitch motion
    and interruptions, instead of simply taking the highest/loudest pitch.
    """
    if not notes:
        return []
    hop = 2
    dt = engine.FRAME_SECONDS * hop
    total_frames = min(len(frames), len(onsets))
    if not total_frames:
        return []
    candidates = []
    for note in sorted(notes, key=lambda n: (n.time, n.pitch)):
        column = note.pitch - engine.PIANO_FIRST
        if not 0 <= column < frames.shape[1] or note.duration < 0.085:
            continue
        first = max(0, min(total_frames - 1, round(note.time / engine.FRAME_SECONDS)))
        last = max(first + 1, min(total_frames, round((note.time + note.duration) / engine.FRAME_SECONDS)))
        # The detector's onset peak may sit a frame either side of its MIDI time.
        attack = float(np.max(onsets[max(0, first - 2):min(total_frames, first + 4), column]))
        support = float(np.mean(frames[first:last, column]))
        confidence = 0.55 * support + 0.35 * attack + 0.10 * min(note.duration / 0.25, 1)
        if support < 0.20 or confidence < 0.30:
            continue
        candidates.append(Candidate(note, first // hop, max(first // hop + 1, math.ceil(last / hop)),
                                    confidence, attack, support))
    if not candidates:
        return []

    # Penalize likely upper partials only if a comparable lower note provides
    # matching evidence. This is a soft penalty: an independently attacked upper
    # melody can still win, and there is no fixed low/high pitch cutoff.
    times = [candidate.note.time for candidate in candidates]
    for upper in candidates:
        for lower in candidates[bisect_left(times, upper.note.time - 0.065):
                                bisect_right(times, upper.note.time + 0.065)]:
            if (upper.note.pitch - lower.note.pitch in (12, 19, 24)
                    and abs(upper.note.time - lower.note.time) <= 0.065
                    and lower.support >= upper.support * 1.20
                    and lower.onset >= upper.onset * 1.15):
                upper.harmonic = max(upper.harmonic, 0.24)

    for candidate in candidates:
        chord = candidates[bisect_left(times, candidate.note.time - TOP_VOICE_WINDOW):
                           bisect_right(times, candidate.note.time + TOP_VOICE_WINDOW)]
        floor = TOP_VOICE_RATIO * max(other.confidence for other in chord)
        candidate.top = (len(chord) > 1 and candidate.confidence >= floor and not candidate.harmonic
                         and not any(other.note.pitch > candidate.note.pitch and not other.harmonic
                                     and other.confidence >= floor for other in chord))

    # A gentle, track-dependent register preference. Strong bass melodies remain
    # eligible; isolated very high partials do not dictate the register.
    ordered = sorted(candidates, key=lambda c: c.note.pitch)
    weights = [c.confidence * (0.25 + c.onset) * min(c.note.duration, 0.65)
               * (0.55 if c.note.pitch < 48 else 1) * (0.6 if c.harmonic else 1)
               for c in ordered]
    threshold = sum(weights) * 0.62
    center = ordered[-1].note.pitch
    for candidate, weight in zip(ordered, weights):
        threshold -= weight
        if threshold <= 0:
            center = candidate.note.pitch
            break

    starts = {}
    for index, candidate in enumerate(candidates):
        starts.setdefault(candidate.start, []).append(index)
    steps = max(c.stop for c in candidates)
    scores = {-1: 0.0}
    history = []
    for step in range(steps):
        alive = {i: value for i, value in scores.items()
                 if i >= 0 and candidates[i].stop > step}
        # Rest states retain the last melody pitch. A short silence must not
        # become a free way to jump from melody to bass or an upper partial.
        rests = {}
        rest_parents = {}
        for previous, value in scores.items():
            if previous < 0:
                rest, cost = previous, 0
            else:
                rest = -candidates[previous].note.pitch - 2
                cost = 0.035 if candidates[previous].stop > step else 0
            if value - cost > rests.get(rest, -math.inf):
                rests[rest] = value - cost
                rest_parents[rest] = previous
        # Bound history and transition work for full-length audio.
        keep = sorted(rests, key=rests.get, reverse=True)[:8]
        new_scores = {i: rests[i] for i in keep}
        parents = {i: rest_parents[i] for i in keep}
        for index in sorted(set(alive).union(starts.get(step, ()))):
            candidate = candidates[index]
            if index in alive:
                value, parent = alive[index], index
            else:
                value, parent = -math.inf, -1
                for previous, previous_score in scores.items():
                    if previous == -1:
                        cost = 0.045
                    else:
                        old = candidates[previous] if previous >= 0 else None
                        pitch = old.note.pitch if old else -previous - 2
                        distance = abs(candidate.note.pitch - pitch)
                        cost = 0.025 + min(distance, 12) * 0.005 + max(0, distance - 7) * 0.004
                        # Cutting a supported held melody needs stronger attack
                        # evidence than following after its natural ending.
                        if old:
                            remaining = max(0, (old.stop - step) * dt)
                            cost += min(remaining, 0.6) * old.confidence * 0.12 * (1 - candidate.onset * 0.5)
                        if distance == 0:
                            cost *= 0.45
                    proposed = previous_score - cost
                    if proposed > value:
                        value, parent = proposed, previous
                value += 0.06 * candidate.onset * candidate.confidence
            column = candidate.note.pitch - engine.PIANO_FIRST
            first = step * hop
            support = float(np.mean(frames[first:min(total_frames, first + hop), column]))
            register_cost = min(abs(candidate.note.pitch - center), 30) * (
                0.009 if candidate.note.pitch < center else 0.004)
            emission = (0.62 * support + 0.38 * candidate.confidence - 0.29
                        - register_cost - candidate.harmonic
                        + (TOP_VOICE_BONUS if candidate.top else 0))
            new_scores[index] = value + emission * dt
            parents[index] = parent
        history.append(parents)
        scores = new_scores

    state = max(scores, key=scores.get)
    path = []
    for parents in reversed(history):
        path.append(state)
        state = parents[state]
    path.reverse()
    result = []
    index = 0
    while index < len(path):
        state = path[index]
        end = index + 1
        while end < len(path) and path[end] == state:
            end += 1
        if state >= 0:
            note = candidates[state].note
            begin = note.time if index == candidates[state].start else max(note.time, index * dt)
            stop = note.time + note.duration if end == candidates[state].stop else min(note.time + note.duration, end * dt)
            if stop - begin >= 0.085:
                begin_ms, stop_ms = round(begin * 1000), round(stop * 1000)
                if result and round((result[-1].time + result[-1].duration) * 1000) > begin_ms:
                    old = result[-1]
                    result[-1] = engine.Note(old.time, round(begin_ms / 1000 - old.time, 3),
                                            old.pitch, old.velocity)
                result.append(engine.Note(begin_ms / 1000, (stop_ms - begin_ms) / 1000,
                                          note.pitch, note.velocity))
        index = end
    return result
