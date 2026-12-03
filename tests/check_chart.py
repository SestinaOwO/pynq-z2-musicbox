"""C chart compiler versus the approved PC generic gentle/split algorithm."""
import ctypes as ct
from pathlib import Path
import random
import sys
from types import SimpleNamespace
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tests/reference'))
from chart import compile_chart
class Note(ct.Structure):
    _fields_=[('time',ct.c_uint32),('duration',ct.c_uint32),('pitch',ct.c_uint8),('velocity',ct.c_uint8),('channel',ct.c_uint8)]
class Result(ct.Structure):
    _fields_=[('notes',ct.POINTER(Note)),('count',ct.c_uint32),('end',ct.c_uint32)]
class ChartNote(ct.Structure):
    _fields_=[('time',ct.c_uint32),('duration',ct.c_uint32),('pitch',ct.c_uint8),('key',ct.c_uint8),('column',ct.c_uint8),('state',ct.c_uint8),('hold_start',ct.c_uint32),('value',ct.c_uint16),('perfect',ct.c_uint8),('pad',ct.c_uint8)]
class View(ct.Structure):
    _fields_=[(n,ct.c_uint) for n in ('page','count','holds','pairs','combo','max_combo','perfect','good','miss','score','best','elapsed','end','judge_ms','judgement','down','column')]+[('indicator',ct.c_int)]
lib=ct.CDLL(str(ROOT/'build/test_results'/('rhythm.dll' if sys.platform=='win32' else 'rhythm.so')))
lib.rhythm_compile.argtypes=[ct.POINTER(Result)]
lib.rhythm_notes.restype=ct.POINTER(ChartNote)
lib.rhythm_view.restype=ct.POINTER(View)
lib.rhythm_service.argtypes=[ct.c_uint32,ct.c_uint]
lib.midi_read.argtypes=[ct.c_void_p,ct.c_size_t,ct.POINTER(Result)]
def compare(result,label):
    events=[SimpleNamespace(time_ms=n.time,duration_ms=n.duration,note=n.pitch,velocity=n.velocity,channel=n.channel) for n in result.notes[:result.count]]
    ref=compile_chart(SimpleNamespace(events=events,end_ms=result.end),'gentle','split')
    assert lib.rhythm_compile(ct.byref(result))==0,label
    v=lib.rhythm_view().contents
    assert (v.count,v.holds,v.pairs)==(len(ref['notes']),ref['stats']['holds'],ref['stats']['pairs']),(label,v.count,ref['stats'])
    notes=lib.rhythm_notes()
    for i,n in enumerate(ref['notes']):
        c=notes[i]
        assert (c.time-2000,c.duration,c.pitch,c.key)==(n['time'],n['duration'],n['pitch'],n['key']),(label,i,(c.time,c.duration,c.pitch,c.key),n)
        assert c.column//2==c.key
    return [(n.time,n.duration,n.key) for n in notes[:v.count]]
for name in ['ARPEGGIO.MID','CHORDS.MID','SUSTAIN.MID','TEMPO.MID']:
    data=ct.create_string_buffer((ROOT/'build/fixtures'/name).read_bytes());r=Result()
    assert lib.midi_read(data,len(data)-1,ct.byref(r))==0
    chart=compare(r,name);v=lib.rhythm_view().contents
    print(name,'notes',v.count,'holds',v.holds,'pairs',v.pairs,flush=True)
    # Perfect scripted two-button run, including real simultaneous chords.
    lib.rhythm_start(0);edges={}
    for t,d,k in chart:
        edges.setdefault(t,[]).append((k,1));edges.setdefault(t+max(d,25),[]).append((k,0))
    down=0
    for t,changes in sorted(edges.items()):
        for k,on in changes:down=down|(1<<k) if on else down&~(1<<k)
        lib.rhythm_service(t,down)
    lib.rhythm_service(r.end+2000,0);v=lib.rhythm_view().contents
    assert (v.page,v.score,v.miss,v.perfect)==(3,1000000,0,len(chart)),(name,v.score,v.miss,v.perfect)
rng=random.Random(1301)
for case in range(120):
    notes=[];t=0
    for i in range(rng.randrange(1,150)):
        t+=rng.choice([0,0,15,45,150,380,450,900])
        notes.append(Note(t,rng.randrange(50,4500),rng.randrange(33,100),rng.randrange(20,128),0))
    arr=(Note*len(notes))(*notes);r=Result(arr,len(notes),max(n.time+n.duration for n in notes)+1500)
    compare(r,'unseen '+str(case))
# Hold release cannot grant points after an early break. Pause does not tick.
arr=(Note*1)(Note(0,2000,60,100,0));r=Result(arr,1,3500)
lib.rhythm_compile(ct.byref(r));lib.rhythm_start(0);lib.rhythm_service(2000,1);lib.rhythm_service(2200,0)
assert lib.rhythm_view().contents.score==0 and lib.rhythm_view().contents.miss==1
lib.rhythm_start(0);lib.rhythm_service(2000,1);lib.rhythm_pause();lib.rhythm_service(99999,0)
assert lib.rhythm_view().contents.elapsed==2000
lib.rhythm_resume();lib.rhythm_service(4000,1);assert lib.rhythm_view().contents.score==1000000
print('CHART/JUDGE PASS: four generated tracks, perfect taps/holds/pairs, 120 unseen charts, early release, pause.',flush=True)
