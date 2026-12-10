"""Assemble level-preserving listening excerpts from the recorded Chrome outputs."""
import hashlib
import json
from pathlib import Path
import wave

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'eval/fast-preview'
GROUPS = {
    'comparison-burst': ('chrome/compound-default-original', 'compound-paths/compound-peak-only-output',
                         'chrome/compound-default-output', 'chrome/compound-mute-output'),
    'comparison-cannon': ('chrome/cannon-default-original', 'chrome/cannon-default-output'),
}


def build():
    inventory = []
    for name, filenames in GROUPS.items():
        sections = []
        for filename in filenames:
            with wave.open(str(OUT / (filename + '.wav')), 'rb') as audio:
                assert (audio.getsampwidth(), audio.getnchannels(), audio.getframerate()) == (2, 1, 48000)
                assert audio.getnframes() == 288000
                sections.append(audio.readframes(audio.getnframes()))
        gap_frames = 36000
        path = OUT / (name + '.wav')
        with wave.open(str(path), 'wb') as audio:
            audio.setparams((1, 2, 48000, 0, 'NONE', 'not compressed'))
            audio.writeframes(bytes(gap_frames * 2).join(sections))
        with wave.open(str(path), 'rb') as audio:
            duration = audio.getnframes() / audio.getframerate()
        inventory.append(dict(file=path.name, durationSeconds=duration, sourceCaptures=filenames,
                              gapSeconds=gap_frames/48000, sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
    (OUT / 'listening.json').write_text(json.dumps(inventory, indent=2) + '\n', encoding='utf8')


if __name__ == '__main__':
    build()
