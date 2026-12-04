"""Build a small, original looped sine SoundFont: no vibrato or evolving samples."""
import math
from pathlib import Path
import struct


def chunk(tag, data):
    return tag.encode('ascii') + struct.pack('<I', len(data)) + data + b'\0' * (len(data) % 2)


def name(value):
    return value.encode('ascii').ljust(20, b'\0')


def build(path):
    # 100 samples at 44 kHz gives exactly A4 = 440 Hz; repeat for interpolation margins.
    count = 1000
    samples = [round(20000 * math.sin(2 * math.pi * i / 100)) for i in range(count)] + [0]*46
    info = chunk('LIST', b'INFO' + chunk('ifil', struct.pack('<HH', 2, 1)) +
                 chunk('isng', b'EMU8000\0') + chunk('INAM', b'Steady sine\0'))
    sdta = chunk('LIST', b'sdta' + chunk('smpl', struct.pack('<' + 'h'*len(samples), *samples)))
    phdr = name('Steady sine') + struct.pack('<HHHIII', 0, 0, 0, 0, 0, 0)
    phdr += name('EOP') + struct.pack('<HHHIII', 0, 0, 1, 0, 0, 0)
    # Short attack/release prevent clicks. Continuous loop, constant sustain.
    generators = [(34, -7973), (38, -5186), (54, 1), (53, 0)]
    igen = b''.join(struct.pack('<Hh', op, val) for op, val in generators) + bytes(4)
    shdr = name('Sine A4') + struct.pack('<IIIIIBbHH', 0, count, 100, 900, 44000, 69, 0, 0, 1)
    shdr += name('EOS') + bytes(26)
    pdta = chunk('LIST', b'pdta' +
                 chunk('phdr', phdr) + chunk('pbag', struct.pack('<4H', 0, 0, 1, 0)) +
                 chunk('pmod', bytes(10)) + chunk('pgen', struct.pack('<4H', 41, 0, 0, 0)) +
                 chunk('inst', name('Sine') + struct.pack('<H', 0) + name('EOI') + struct.pack('<H', 1)) +
                 chunk('ibag', struct.pack('<4H', 0, 0, len(generators), 0)) +
                 chunk('imod', bytes(10)) + chunk('igen', igen) + chunk('shdr', shdr))
    path.write_bytes(chunk('RIFF', b'sfbk' + info + sdta + pdta))


if __name__ == '__main__':
    build(Path(__file__).resolve().parents[1] / 'sounds/steady_sine.sf2')
