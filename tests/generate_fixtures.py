"""Generate original synthetic MIDI patterns for tests and a hardware demo."""
from pathlib import Path
import struct

ROOT = Path(__file__).resolve().parents[1]


def vlq(value):
    result = [value & 127]
    value >>= 7
    while value:
        result.insert(0, (value & 127) | 128)
        value >>= 7
    return bytes(result)


def midi(notes, tempos=((0, 500000),)):
    events = [(time, 0, b'\xff\x51\x03' + tempo.to_bytes(3, 'big')) for time, tempo in tempos]
    for start, length, pitch in notes:
        events.extend([(start, 2, bytes((0x90, pitch, 100))),
                       (start + length, 1, bytes((0x80, pitch, 0)))])
    events.sort(key=lambda event: (event[0], event[1]))
    track = bytearray()
    last = 0
    for time, _, data in events:
        track.extend(vlq(time - last) + data)
        last = time
    track.extend(b'\x00\xff\x2f\x00')
    return b'MThd' + struct.pack('>IHHH', 6, 0, 1, 480) + b'MTrk' + struct.pack('>I', len(track)) + track


def generate(destination):
    destination.mkdir(parents=True, exist_ok=True)
    patterns = {
        'ARPEGGIO.MID': ([(i * 480, 300, [60, 64, 67, 72, 67, 64][i % 6]) for i in range(36)],),
        'CHORDS.MID': ([(i * 960, 500, 48 + (i % 4) * 2 + step)
                        for i in range(18) for step in (0, 12, 16, 19)],),
        'SUSTAIN.MID': ([(i * 2400, 1800, 60 + (i % 7) * 2) for i in range(18)],),
        'TEMPO.MID': ([(i * 720, 500, 55 + (i % 9)) for i in range(36)],
                      ((0, 500000), (8640, 750000), (17280, 400000))),
    }
    for name, arguments in patterns.items():
        (destination / name).write_bytes(midi(*arguments))
    (destination / 'LIST.TXT').write_text(
        'ARPEGGIO.MID|Synthetic Arpeggio\nCHORDS.MID|Synthetic Chords\n'
        'SUSTAIN.MID|Synthetic Sustain\nTEMPO.MID|Synthetic Tempo\n', encoding='ascii')


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'build/fixtures')
    generate(parser.parse_args().output)
