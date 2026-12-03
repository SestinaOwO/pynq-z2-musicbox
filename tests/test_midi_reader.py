import ctypes as ct
import struct
from pathlib import Path
import sys
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'PC/backend'))
from midi_score import load_midi
class Note(ct.Structure):
    _fields_=[('start',ct.c_uint32),('duration',ct.c_uint32),('pitch',ct.c_uint8),('velocity',ct.c_uint8),('channel',ct.c_uint8)]
class Result(ct.Structure):
    _fields_=[('notes',ct.POINTER(Note)),('count',ct.c_uint32),('end',ct.c_uint32)]
class MidiReader(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib=ct.CDLL(str(ROOT/'build/test_results'/('midi_reader.dll' if sys.platform=='win32' else 'midi_reader.so')))
        cls.lib.midi_read.argtypes=[ct.c_void_p,ct.c_size_t,ct.POINTER(Result)]
        cls.lib.midi_error.restype=ct.c_char_p
    def parse(self,data):
        buffer=ct.create_string_buffer(data);out=Result()
        return self.lib.midi_read(buffer,len(data),ct.byref(out)),out
    def test_generated_tracks_match_web_parser(self):
        for path in sorted((ROOT/'build/fixtures').glob('*.mid')):
            with self.subTest(path=path.name):
                code,out=self.parse(path.read_bytes());self.assertEqual(code,0,self.lib.midi_error())
                ref=load_midi(path);self.assertEqual(out.count,len(ref.events))
                # C rounds half up; Python round() uses ties to even.
                self.assertLessEqual(abs(out.end-ref.end_ms),1)
                for i,event in enumerate(ref.events):
                    n=out.notes[i]
                    self.assertLessEqual(abs(n.start-event.time_ms),1)
                    self.assertLessEqual(abs(n.duration-event.duration_ms),1)
                    self.assertEqual((n.pitch,n.velocity,n.channel),(event.note,event.velocity,event.channel))
                print(path.name,out.count,out.end,flush=True)
    def test_truncated_and_invalid_headers_rejected(self):
        data=(ROOT/'build/fixtures/CHORDS.MID').read_bytes()
        for length in [0,1,8,13,14,50,len(data)-1]:self.assertLess(self.parse(data[:length])[0],0)
        bad=bytearray(data);bad[12:14]=b'\x80\x01';self.assertLess(self.parse(bytes(bad))[0],0)
    def test_running_status_pedal_and_tempo(self):
        track=b'\x00\x90\x3c\x64\x64\xb0\x40\x7f\x64\x80\x3c\x00\x64\xff\x51\x03\x0f\x42\x40\x64\xb0\x40\x00\x00\xff\x2f\x00'
        data=b'MThd'+struct.pack('>IHHH',6,0,1,500)+b'MTrk'+struct.pack('>I',len(track))+track
        code,out=self.parse(data);self.assertEqual(code,0);self.assertEqual(out.notes[0].duration,500)
if __name__=='__main__':unittest.main(verbosity=2)
