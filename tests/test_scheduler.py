"""Display observers must preserve the actual C note/release schedule and ABI."""
import sys
import ctypes as ct
from pathlib import Path
import struct
import unittest
import zlib

ROOT=Path(__file__).resolve().parents[1]
STOP=ct.CFUNCTYPE(ct.c_int)
MUTE=ct.CFUNCTYPE(ct.c_int,ct.c_int)
TRIGGER=ct.CFUNCTYPE(ct.c_int,ct.c_uint,ct.c_uint32,ct.c_uint16,ct.c_uint)
RELEASE=ct.CFUNCTYPE(ct.c_int,ct.c_uint8)
GAIN=ct.CFUNCTYPE(ct.c_int,ct.c_uint)
GET=ct.CFUNCTYPE(ct.c_uint)
EMIT=ct.CFUNCTYPE(None,ct.c_char_p)
class Port(ct.Structure):
    _fields_=[('stop',STOP),('mute',MUTE),('trigger',TRIGGER),('release',RELEASE),
              ('gain',GAIN),('get_gain',GET),('monitor',GET),('emit',EMIT)]
class View(ct.Structure):
    _fields_=[(x,ct.c_uint32) for x in ['state','count','end','elapsed','generation']]
class Event(ct.Structure):
    _fields_=[(x,ct.c_uint32) for x in ['time','phase','duration']]

class Scheduler(unittest.TestCase):
    def setUp(self):
        self.core=ct.CDLL(str(ROOT/'build/test_results'/('score_player.dll' if sys.platform=='win32' else 'score_player.so')))
        self.core.score_init.argtypes=[ct.POINTER(Port)]
        self.core.score_feed.argtypes=[ct.c_uint8,ct.c_uint64]
        self.core.score_service.argtypes=[ct.c_uint64]
        self.core.score_display_view.argtypes=[ct.POINTER(View),ct.c_uint64]
        self.core.score_display_event.argtypes=[ct.c_uint32,ct.POINTER(Event)]
        self.core.score_display_title.restype=ct.c_char_p
        self.now=0;self.notes=[];self.releases=[];self.lines=[]
        self.port=Port(STOP(lambda:0),MUTE(lambda x:0),
            TRIGGER(lambda v,p,s,d:self.notes.append((self.now,v,p)) or 0),
            RELEASE(lambda m:self.releases.append((self.now,m)) or 0),GAIN(lambda g:0),
            GET(lambda:1),GET(lambda:0),EMIT(lambda s:self.lines.append(s.decode())))
        self.core.score_init(ct.byref(self.port))
    def feed(self,line):
        for byte in (line+'\n').encode():self.assertEqual(self.core.score_feed(byte,self.now),1)
    def view(self):
        v=View();self.core.score_display_view(ct.byref(v),self.now);return v
    def upload(self,events,end):
        data=struct.pack('<II',len(events),end)+b''.join(struct.pack('<IIHBBI',t,p,100,13,0,d) for t,p,d in events)
        self.feed(f'@B {len(events):X} {end:X} {zlib.crc32(data):X}')
        self.assertEqual(self.view().state,1)
        for i,(t,p,d) in enumerate(events):self.feed(f'@E {i:X} {t:X} {p:X} 64 D {d:X}')
        self.feed('@C');self.assertEqual(self.view().state,2)
    def service(self,now):
        self.now=now;self.assertEqual(self.core.score_service(now),0)
    def test_hold_and_display_readers_do_not_retrigger(self):
        self.upload([(0,46819719,5000)],6500)
        event=Event();self.assertEqual(self.core.score_display_event(0,ct.byref(event)),0)
        self.assertEqual((event.phase,event.duration),(46819719,5000))
        self.feed('@P');self.service(100)
        for t in range(101,6601):
            self.service(t);v=self.view()
            self.assertEqual(v.elapsed,min(t-100,6500))
        self.assertEqual(self.notes,[(100,0,46819719)])
        self.assertEqual(self.releases,[(5100,1)])
        self.assertEqual(self.view().state,5)
        self.assertIn('late_ms=0',self.lines[-1])
        self.feed('@Q');self.assertIn('version=8',self.lines[-1])
    def test_stop_replay_and_upload_invalidate_view(self):
        self.upload([(0,1,5000)],6500);generation=self.view().generation
        self.feed('@P');self.service(0);self.service(500)
        self.feed('@S');self.assertEqual((self.view().state,self.view().elapsed),(4,0))
        self.feed('@P');self.service(700);self.assertEqual(self.view().elapsed,0)
        self.upload([(100,2,2000)],4000)
        self.assertGreater(self.view().generation,generation)
        event=Event();self.core.score_display_event(0,ct.byref(event))
        self.assertEqual((event.time,event.phase,event.duration),(100,2,2000))
    def test_gain_and_cancel_update_state(self):
        self.upload([(0,1,5000)],6500);self.feed('@P');self.service(0)
        self.feed('@G 1');self.assertEqual(self.view().state,4)
        self.core.score_cancel();self.assertEqual(self.view().elapsed,0)
    def test_title_metadata_and_validation(self):
        self.upload([(0,1,5000)],6500)
        title="Fur Elise - Piano #1"
        self.feed('@N '+title.encode().hex());self.assertEqual(self.lines[-1],'MB4 OK N')
        self.assertEqual(self.core.score_display_title().decode(),title)
        for bad in ['0','GG','00','0A','7F','41'*65]:
            self.feed('@N '+bad);self.assertEqual(self.lines[-1],'MB4 ERR TITLE')
            self.assertEqual(self.core.score_display_title().decode(),title)
        self.feed('@N '+'41'*64);self.assertEqual(len(self.core.score_display_title()),64)
        self.feed('@P');self.service(0)
        self.feed('@N 42');self.assertEqual(self.lines[-1],'MB4 ERR STATE')
        self.feed('@Q');self.assertIn('title=1',self.lines[-1])
    def test_pause_freezes_time_resume_restores_remaining_holds(self):
        self.upload([(0,11,5000),(2500,22,100)],6500)
        self.feed('@P');self.service(100);self.service(1100)
        self.feed('@H');self.assertEqual((self.view().state,self.view().elapsed),(8,1000))
        self.service(20000);self.assertEqual(self.view().elapsed,1000)
        self.feed('@H');self.service(20050)
        self.assertEqual(self.view().elapsed,1000)
        self.service(21550);self.assertEqual(self.notes[-1],(21550,1,22))
        self.service(21650);self.service(24050);self.assertIn((24050,1),self.releases)
        self.assertEqual(self.view().elapsed,5000)

if __name__=='__main__':unittest.main(verbosity=2)
