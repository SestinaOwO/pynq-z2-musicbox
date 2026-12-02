"""SMF 0/1 to MBX8 notes with tempo-aware Note Off and CC64 duration."""
from dataclasses import dataclass
from collections import defaultdict, deque
from pathlib import Path
import struct
import zlib

MAX_EVENTS = 8192
MAX_MS = 1_800_000


@dataclass(frozen=True)
class Event:
    time_ms: int
    phase: int
    strength: int
    decay: int
    note: int = 0
    channel: int = 0
    velocity: int = 0
    duration_ms: int = 1000

    def packed(self):
        return struct.pack("<IIHBBI", self.time_ms, self.phase, self.strength, self.decay, 0, self.duration_ms)


@dataclass(frozen=True)
class Score:
    events: tuple
    end_ms: int
    summary: str = ""

    @property
    def crc(self):
        crc = zlib.crc32(struct.pack("<II", len(self.events), self.end_ms))
        for event in self.events:
            crc = zlib.crc32(event.packed(), crc)
        return crc & 0xFFFFFFFF

    def upload_lines(self):
        yield f"@B {len(self.events):08X} {self.end_ms:08X} {self.crc:08X}"
        for index, event in enumerate(self.events):
            yield (f"@E {index:08X} {event.time_ms:08X} {event.phase:08X} "
                   f"{event.strength:04X} {event.decay:02X} {event.duration_ms:08X}")
        yield "@C"


def _vlq(data, pos):
    value = 0
    for _ in range(4):
        if pos >= len(data):
            raise ValueError("MIDI 变长整数被截断")
        byte = data[pos]
        pos += 1
        value = (value << 7) | (byte & 127)
        if not byte & 128:
            return value, pos
    raise ValueError("MIDI 变长整数超过四字节")


def load_midi(path, *, decay=13, max_strength=24576, speed=1.0, transpose=0):
    if not 8 <= decay <= 15 or not 1 <= max_strength <= 65535:
        raise ValueError("力度或衰减超出范围")
    if not 0.25 <= speed <= 4.0 or not -48 <= transpose <= 48:
        raise ValueError("速度或移调超出范围")
    data = Path(path).read_bytes()
    if len(data) > 16 * 1024 * 1024:
        raise ValueError("文件过大；首版限制 MIDI 文件不超过 16 MiB")
    if len(data) < 14 or data[:4] != b"MThd":
        raise ValueError("不是标准 MIDI 文件（需要 .mid/.midi，不是音频文件）")
    header_len = int.from_bytes(data[4:8], "big")
    if header_len < 6 or 8 + header_len > len(data):
        raise ValueError("MIDI 文件头不完整")
    fmt, tracks, division = struct.unpack_from(">HHH", data, 8)
    if fmt not in (0, 1) or not tracks or (fmt == 0 and tracks != 1):
        raise ValueError("首版仅支持标准 MIDI Format 0/1")
    if not division or division & 0x8000:
        raise ValueError("首版支持 PPQN 时间格式，不支持 SMPTE 时间格式")
    timeline, notes, releases, controls = [], [], [], []
    final_tick = 0
    pos, drum_notes, out_of_range, serial = 8 + header_len, 0, 0, 0
    for track_no in range(tracks):
        if pos + 8 > len(data) or data[pos:pos + 4] != b"MTrk":
            raise ValueError(f"第 {track_no + 1} 轨缺少 MTrk")
        length = int.from_bytes(data[pos + 4:pos + 8], "big")
        pos += 8
        if pos + length > len(data):
            raise ValueError("MIDI 音轨被截断")
        track = data[pos:pos + length]
        pos += length
        cursor, tick, running = 0, 0, None
        while cursor < len(track):
            delta, cursor = _vlq(track, cursor)
            tick += delta
            final_tick = max(final_tick,tick)
            if cursor >= len(track):
                raise ValueError("MIDI 事件被截断")
            status = track[cursor]
            if status >= 128:
                cursor += 1
                if status < 0xF0:
                    running = status
            elif running is not None:
                status = running
            else:
                raise ValueError("无效的 MIDI running status")
            if status == 0xFF:
                if cursor >= len(track):
                    raise ValueError("MIDI Meta 事件不完整")
                meta = track[cursor]
                size, cursor = _vlq(track, cursor + 1)
                payload = track[cursor:cursor + size]
                if len(payload) != size:
                    raise ValueError("MIDI Meta 数据被截断")
                cursor += size
                if meta == 0x51:
                    if size != 3 or int.from_bytes(payload, "big") == 0:
                        raise ValueError("MIDI 速度事件无效")
                    timeline.append((tick, serial, int.from_bytes(payload, "big")))
                if meta == 0x2F:
                    break
            elif status in (0xF0, 0xF7):
                running = None
                size, cursor = _vlq(track, cursor)
                cursor += size
                if cursor > len(track):
                    raise ValueError("MIDI SysEx 数据被截断")
            elif status < 0xF0:
                kind, channel = status & 0xF0, status & 15
                size = 1 if kind in (0xC0, 0xD0) else 2
                payload = track[cursor:cursor + size]
                if len(payload) != size or any(value >= 128 for value in payload):
                    raise ValueError("MIDI 通道事件无效")
                cursor += size
                if kind == 0x90 and payload[1]:
                    if channel == 9:
                        drum_notes += 1
                    else:
                        note = payload[0] + transpose
                        if 0 <= note <= 127:
                            notes.append((tick, serial, note, channel, payload[1]))
                        else:
                            out_of_range += 1
                elif kind == 0x80 or (kind == 0x90 and payload[1] == 0):
                    releases.append((tick,serial,payload[0]+transpose,channel))
                elif kind == 0xB0 and payload[0] == 64:
                    controls.append((tick,serial,channel,payload[1]>=64))
            else:
                raise ValueError(f"首版不支持 MIDI 系统事件 0x{status:02X}")
            serial += 1
    if not notes:
        raise ValueError("文件中没有可播放的非打击乐 Note On")
    if len(notes) > MAX_EVENTS:
        raise ValueError(f"共有 {len(notes)} 个音符，超过首版 {MAX_EVENTS} 个上限")
    # Tempo events at a tick apply before notes at that same tick. Integer
    # numerator preserves sub-microsecond precision across tempo changes.
    merged = [(tick, 0, order, tempo) for tick, order, tempo in timeline]
    merged += [(tick, 1, order, ("on",note,ch,vel)) for tick, order, note, ch, vel in notes]
    merged += [(tick, 1, order, ("off",note,ch,0)) for tick, order, note, ch in releases]
    merged += [(tick, 1, order, ("pedal",0,ch,down)) for tick, order, ch, down in controls]
    merged.append((final_tick,2,serial,("end",0,0,0)))
    merged.sort(key=lambda item: item[:3])
    previous, tempo, numerator = 0, 500000, 0
    raw_notes = []
    held = defaultdict(deque)
    sustained = defaultdict(list)
    pedal = defaultdict(bool)
    final_ms = 0

    def close_note(index, stop):
        raw_notes[index]["end"] = max(raw_notes[index]["start"]+1,stop)

    for tick, kind, _, payload in merged:
        numerator += (tick - previous) * tempo
        previous = tick
        if kind == 0:
            tempo = payload
            continue
        milliseconds = round(numerator / (division * 1000 * speed))
        final_ms = milliseconds
        action,note,channel,value = payload
        if action == "on":
            index = len(raw_notes)
            raw_notes.append({"start":milliseconds,"note":note,"channel":channel,"velocity":value})
            held[channel,note].append(index)
        elif action == "off" and held[channel,note]:
            index=held[channel,note].popleft()
            if pedal[channel]:
                sustained[channel].append(index)
            else:
                close_note(index,milliseconds)
        elif action == "pedal":
            pedal[channel]=value
            if not value:
                for index in sustained.pop(channel,[]):
                    close_note(index,milliseconds)
    first_ms=raw_notes[0]["start"]
    events=[]
    for note_data in raw_notes:
        note=note_data["note"]
        channel=note_data["channel"]
        velocity=note_data["velocity"]
        duration=note_data.get("end",max(final_ms,note_data["start"]+1000))-note_data["start"]
        time_ms=note_data["start"]-first_ms
        phase = round(440.0 * 2 ** ((note - 69) / 12) * (2 ** 32) / 48000)
        strength = max(1, round(max_strength * velocity / 127))
        events.append(Event(time_ms, phase, strength, decay, note, channel, velocity,duration))
    end_ms = max(event.time_ms+event.duration_ms for event in events)+1500
    if end_ms > MAX_MS:
        raise ValueError("转换后的乐曲超过首版 30 分钟限制")
    # >8 onsets at the same timestamp necessarily steal voices immediately.
    groups, largest = {}, 0
    for event in events:
        groups[event.time_ms] = groups.get(event.time_ms, 0) + 1
        largest = max(largest, groups[event.time_ms])
    pitches = [event.note for event in events]
    summary = (f"Format {fmt}，{tracks} 轨，{len(events)} 音符，"
               f"{end_ms / 1000:.1f} 秒（含 1.5 秒释放等待），音高 {min(pitches)}–{max(pitches)}；"
               f"速度变化 {len(timeline)} 次；同毫秒最多 {largest} 音。\n"
               f"跳过打击乐 {drum_notes} 音、移调越界 {out_of_range} 音。"
               "保留 Note Off 与延音踏板时值；8 声部优先使用空闲声部，满载时替换最早结束的音。")
    return Score(tuple(events), end_ms, summary)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="预览 MIDI；不连接串口、不播放声音")
    parser.add_argument("midi", nargs="+")
    args = parser.parse_args()
    for filename in args.midi:
        converted = load_midi(filename)
        print(Path(filename).name)
        print(converted.summary)
        print(f"CRC32={converted.crc:08X}\n")
