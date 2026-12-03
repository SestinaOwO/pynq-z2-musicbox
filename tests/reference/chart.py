"""Two-key charts derived from musical onsets; accompaniment is untouched."""
import hashlib
import random
from statistics import median

REVISION = '12.2'
PROFILES = {'gentle': (380, 0.68), 'standard': (285, 0.52)}
VISUAL_REVISION = 'four-columns-1'


def decorate_scene(chart):
    """Visual metadata only: never alters scoring, musical time or sound.

    A per-chart random sequence is stable across reloads. Pitch does not enter
    the seed or column selection. Two columns per key keep split colors clear.
    """
    notes = chart['notes']
    seed = int.from_bytes(hashlib.sha256(str([(n['time'],n['key']) for n in notes]).encode()).digest()[:8], 'big')
    rng = random.Random(seed)
    bags = [[],[]]
    for note in notes:
        key = note['key']
        if not bags[key]:
            bags[key] = [key*2,key*2+1];rng.shuffle(bags[key])
        note['column'] = bags[key].pop()
    # Keep split/merge and rotation separate. Starting and returning in quiet
    # instants avoids a lane-changing hit at a transition boundary.
    changes = chart.get('transitions', [])
    safe = []
    times = sorted(set(n['time'] for n in notes))
    for a,b in zip(times,times[1:]):
        if b-a < 380:continue
        point = (a+b)//2
        if any(n['duration'] and n['time']-220 < point < n['time']+n['duration']+220 for n in notes):continue
        if any(abs(c['time']-point) < 2400 for c in changes):continue
        safe.append(point)
    rotations = [];earliest = 7500
    while chart['layout']=='auto' and earliest < chart['end_ms']-10000:
        start = next((p for p in safe if p >= earliest),None)
        if start is None:break
        stop = next((p for p in safe if start+7200 <= p <= start+11000),None)
        if stop is None:
            earliest=start+4000;continue
        if any(start-1600 < c['time'] < stop+1600 for c in changes):
            earliest=start+4000;continue
        rotations.append({'start':start,'end':stop,'column':rng.randrange(4),
                          'angle':rng.choice([-90,90]),'ease_ms':1400})
        earliest=stop+16000
    chart['visual_revision'] = VISUAL_REVISION
    chart['columns'] = 4
    chart['rotations'] = rotations
    chart['stats']['rotations'] = len(rotations)
    return chart


def compile_chart(score, difficulty='gentle', layout='auto'):
    if difficulty not in PROFILES or layout not in ('single', 'split', 'auto'):
        raise ValueError('未知谱面选项')
    gap, double_threshold = PROFILES[difficulty]
    events = sorted(score.events, key=lambda e: (e.time_ms, -e.note))
    if not events:
        raise ValueError('乐谱没有音符')
    pitches = sorted(e.note for e in events)
    center = median(pitches)
    # Near-simultaneous chord tones become one onset group. The group anchor
    # never moves, so a rolling arpeggio is not accidentally collapsed.
    groups = []
    for event in events:
        if not groups or event.time_ms-groups[-1][0].time_ms > 42:
            groups.append([])
        groups[-1].append(event)
    candidates = []
    previous_pitch = center
    for group in groups:
        # Favor upper-middle melody, but retain continuity and low-register
        # phrases. No hard-coded song/time boundary and no highest-note rule.
        def rank(e):
            distance = abs(e.note-previous_pitch)
            return (e.velocity/127 + min(e.duration_ms, 1200)/1900
                    - max(0, center-5-e.note)*.055 - max(0, e.note-center-23)*.04
                    - max(0, distance-7)*.035)
        ordered = sorted(group, key=rank, reverse=True)
        primary = ordered[0]
        candidates.append({'event': primary, 'group': ordered, 'value': rank(primary)})
        previous_pitch = primary.note
    # Global weighted interval selection, rather than keeping the first of a
    # rapid run. It can preserve a later, stronger melody onset instead.
    prior = []; j = -1
    for i, item in enumerate(candidates):
        while j+1 < i and item['event'].time_ms-candidates[j+1]['event'].time_ms >= gap:
            j += 1
        prior.append(j)
    best = [0.0]; take = []
    for i, item in enumerate(candidates):
        value = max(.2, item['value']) + best[prior[i]+1]
        keep = value > best[-1]
        take.append(keep); best.append(value if keep else best[-1])
    chosen = []; i = len(candidates)-1
    while i >= 0:
        if take[i]: chosen.append(candidates[i]); i = prior[i]
        else: i -= 1
    chosen.reverse()
    # Quiet intervals are the only automatic split/merge points. If no suitable
    # rest exists the chart stays single; fixed split is always available.
    transitions = []
    if layout == 'auto':
        last = 0; split = False
        for a, b in zip(chosen, chosen[1:]):
            start, stop = a['event'].time_ms, b['event'].time_ms
            if stop-start >= 1150 and start-last >= 22000:
                point = (start+stop)//2
                split = not split
                transitions.append({'time': point, 'split': split})
                last = point
    def split_at(time):
        state = layout == 'split'
        for change in transitions:
            if change['time'] > time: break
            state = change['split']
        return state
    notes = []; last_key = 1; available = [-10000, -10000]; doubles = 0
    for index, item in enumerate(chosen):
        e = item['event']; t = e.time_ms
        future = chosen[index+1]['event'].time_ms if index+1 < len(chosen) else score.end_ms-500
        # A two-key chord occupies both keys briefly. Strong, independent
        # chord tones only; never synthesize a second note from one pitch.
        alt = next((a for a in item['group'][1:] if abs(a.note-e.note) >= 4
                    and a.velocity >= e.velocity*double_threshold), None)
        double = bool(alt and t-available[0] >= gap and t-available[1] >= gap
                      and (index % (5 if difficulty == 'gentle' else 3) == 0))
        if double:
            for key, event in enumerate(sorted((e, alt), key=lambda x: x.note)):
                notes.append({'time':t, 'duration':0, 'pitch':event.note,
                              'velocity':event.velocity, 'key':key, 'pair':True,
                              'split':split_at(t),'sound_duration':event.duration_ms})
                available[key] = t
            doubles += 1
            continue
        last_key ^= 1
        # Reserve release room before the next onset. Only genuine sustained
        # notes can become holds; no invented repeated taps or held silences.
        duration = min(e.duration_ms, future-t-190, 3800)
        for change in transitions:
            if t < change['time'] < t+duration+450:
                duration = min(duration, change['time']-450-t)
        hold = duration if duration >= 700 else 0
        notes.append({'time':t, 'duration':hold, 'pitch':e.note, 'velocity':e.velocity,
                      'key':last_key, 'pair':False, 'split':split_at(t),'sound_duration':e.duration_ms})
        available[last_key] = t+hold
    for i, note in enumerate(notes): note['id'] = i
    digest = hashlib.sha256(str((REVISION,difficulty,layout,notes)).encode()).hexdigest()[:20]
    total = len(notes); holds = sum(bool(n['duration']) for n in notes)
    stats = {'original':len(events), 'notes':total, 'holds':holds, 'pairs':doubles,
             'reduction':round(100*(1-total/len(events)),1), 'end_ms':score.end_ms,
             'transitions':len(transitions), 'max_per_second':max(
                 sum(t <= n['time'] < t+1000 for n in notes)
                 for t in sorted(set(n['time'] for n in notes)))}
    return decorate_scene({'revision':REVISION, 'id':digest, 'difficulty':difficulty, 'layout':layout,
            'notes':notes, 'transitions':transitions, 'stats':stats,
            'end_ms':score.end_ms, 'lead_ms':2000})
