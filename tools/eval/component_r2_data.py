"""Training and development mixtures for the second causal component model."""
import importlib.util
from pathlib import Path

import numpy as np
from scipy import signal


def module(name, filename):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(filename))
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


old = module("impact_v1", "train-impact-group.py")
tr = old.tr
EVIDENCE = tr.ROOT / "eval/components-r2"
WORK = tr.ROOT / "work/component-r2-training"
STRATA = ("quiet-shot", "quiet-boom", "overlap-shot", "overlap-boom",
          "overlap-fragment", "compound", "bed-only", "non-impact")
COUNT = 32
VALIDATION_SEED = 180811


def open_banks():
    # read_banks verifies each original SHA and old Chrome exclusion. Its normal
    # manifest must remain immutable in eval/component-preview.
    tr.EVIDENCE = WORK
    tr.EXCLUDED_IDS.update("160773 257963 171475 337233 428165 401907 349331 70214 361924".split())
    tr.EXCLUDED_AUTHORS.update("poissonmort pgi 2887679652 anthousai pschneib lenguaverde soundsofawesome qlc cameron991".split())
    return tr.read_banks()


def onset_before_peak(x):
    """Follow sustained source energy back to the pre-attack noise floor."""
    block = 120
    peak = int(np.argmax(np.abs(x)))
    left = max(0, peak - round(.26 * tr.RATE))
    section = x[left:peak + 1]
    if len(section) < block:
        return left
    padded = np.pad(section, (0, -len(section) % block))
    env = np.sqrt(np.mean(padded.reshape(-1, block)**2, axis=1))
    floor = max(max(env) * .028, np.quantile(env, .12) * 2.5)
    inactive = env < floor
    quiet_pair = np.flatnonzero(inactive[1:] & inactive[:-1])
    end = int(quiet_pair[-1] + 2) * block if len(quiet_pair) else 0
    return min(peak, max(left, left + end - block))


def impact(bank, category, rng, augment):
    if category == "fragment":
        return tr.pick_event(bank, category, rng)
    x = bank[category][rng.integers(len(bank[category]))]
    peak = int(np.argmax(np.abs(x)))
    start = onset_before_peak(x)
    duration = round(tr.RATE * (.26 if category == "gunshot" else .58))
    x = x[start:min(len(x), peak + duration)].copy()
    if augment:
        # Changes in playback speed and spectral tilt diversify the development
        # recordings without inventing an independent credited audio source.
        speed = np.exp(rng.uniform(-.45, .36))
        x = np.interp(np.arange(0, len(x), speed), np.arange(len(x)), x).astype("f")
        if rng.random() < .52:
            cutoff = np.exp(rng.uniform(np.log(550), np.log(13500)))
            filt = signal.butter(2, cutoff, fs=tr.RATE, output="sos")
            x = signal.sosfilt(filt, x).astype("f")
    x[-min(96,len(x)):] *= np.linspace(1, 0, min(96, len(x)))
    return tr.unit(x)


def scene(bank, rng, stratum, augment):
    bed = tr.generate_bed(bank, rng, tr.LENGTH)
    if rng.random() < .72:
        bed = tr.unit(bed + rng.uniform(.25, 1.) * tr.generate_bed(bank, rng, tr.LENGTH))
    if stratum in ("quiet-shot", "quiet-boom"):
        bed *= 0. if rng.random() < .65 else 10**rng.uniform(-3.8, -2.6)
    else:
        bed *= 10**rng.uniform(-1.33, -.27)
    first = round(rng.uniform(.078, .164) * tr.RATE)
    categories = {
        "quiet-shot": ["gunshot"], "quiet-boom": ["explosion"],
        "overlap-shot": ["gunshot"], "overlap-boom": ["explosion"],
        "overlap-fragment": ["fragment"], "compound": list(tr.IDS[:3]),
        "bed-only": [], "non-impact": [rng.choice(tr.IDS[3:])],
    }[stratum]
    stems = {}
    for i, category in enumerate(categories):
        at = first + (round(rng.uniform(.004, .09) * tr.RATE) if i else 0)
        x = impact(bank, category, rng, augment) if category in tr.IDS[:3] else tr.pick_event(bank,category,rng)
        if stratum.startswith("quiet"):
            scale = 10**rng.uniform(-2.15, -.94)
        else:
            snr = rng.uniform(-11, 12)
            scale = min(4., 10**(snr / 20) * max(.002, tr.rms(bed)) / max(.008, tr.rms(x)))
        y = np.zeros(tr.LENGTH, "f")
        while at < len(y):
            n = min(len(x),len(y)-at)
            y[at:at+n] += scale * x[:n]
            if category != "gunshot" or rng.random() > .48:
                break
            at += round(rng.uniform(.047, .117) * tr.RATE)
            scale *= rng.uniform(.58, 1.)
        stems[category] = y
    cap = min(1, .94 / max(.001,np.max(abs(bed + sum(stems.values(), 0)))))
    return bed*cap, {k: v*cap for k,v in stems.items()}


def development(bank):
    rng = np.random.default_rng(VALIDATION_SEED)
    for stratum in STRATA:
        for _ in range(COUNT):
            yield stratum, *scene(bank, rng, stratum, False)


def selected_sources(stems, bed):
    target = np.zeros_like(bed)
    other = bed.copy()
    for k, source in stems.items():
        if k in tr.IDS[:3]:
            target += source
        else:
            other += source
    return target, other


def phase_features(s):
    # Successive complex phase advances distinguish a continuing partial from
    # a new uncorrelated transient in a bin with a similar power envelope.
    mag = np.abs(s)
    previous = np.zeros_like(s)
    previous[1:] = s[:-1]
    advance = s * previous.conj()
    last = np.zeros_like(s)
    last[1:] = advance[:-1]
    coherence = ((advance.real*last.real + advance.imag*last.imag) /
                 (np.abs(advance)*np.abs(last) + 1e-20)).clip(-1, 1)
    prev_mag = np.abs(previous)
    persistence = np.minimum(1, prev_mag/(1.2e-5+mag))*(.5+.5*coherence)
    energy = np.add.reduceat(mag, tr.EDGES[:-1], axis=-1)
    stable = np.add.reduceat(mag*persistence, tr.EDGES[:-1], axis=-1)/(energy+1e-8)
    features = np.concatenate((tr.features(np.sqrt(tr.powers(s))), stable), axis=-1).astype("f")
    details = np.concatenate((old.detailed(mag), coherence[:,None,:], persistence[:,None,:]), axis=1)
    return features, details.astype("f")
