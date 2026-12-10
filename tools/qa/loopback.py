"""Windows process-tree loopback of the isolated test Chromium only."""
import json
from pathlib import Path
import sys

scratch = Path(sys.argv[2])
if sys.argv[1] == "capture":
    import ctypes
    ctypes.windll.ole32.CoInitializeEx(None, 0)
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "work" / "qa-loopback"))
    from process_audio_capture import PacCaptureMode, ProcessAudioCapture

    pid = int(sys.argv[3])
    if pid <= 0:
        raise ValueError("Expected the PID of the fresh test Chromium")
    cap = ProcessAudioCapture(pid, str(scratch), mode=PacCaptureMode.INCLUDE)
    cap.start()
    try:
        print("READY", flush=True)
        sys.stdin.readline()
    finally:
        cap.stop()
else:
    from scipy.io import wavfile
    import numpy as np
    from scipy.signal import sosfilt, butter
    rate, pcm = wavfile.read(scratch)
    samples = pcm.astype(np.float64)
    if samples.ndim > 1:
        samples = samples.mean(axis=1)
    if sys.argv[1]=='analyse-sustained':
        from timing_tones import analyse
        if np.issubdtype(pcm.dtype,np.integer):
            samples /= max(abs(np.iinfo(pcm.dtype).min),np.iinfo(pcm.dtype).max)
        print(json.dumps(analyse(samples,rate)))
        raise SystemExit(0)
    onsets = []
    for hz in (800, 2200):
        # Symmetric marker treatment in both direct and captured runs.
        band = butter(3, [hz-150, hz+150], btype="bandpass", fs=rate, output="sos")
        signal = np.abs(sosfilt(band, samples))
        rising = np.flatnonzero(np.diff((signal > signal.max() * 0.2).astype(int), prepend=0) == 1)
        starts = []
        for idx in rising:
            if not starts or idx - starts[-1] > rate * .13:
                starts.append(idx)
        onsets.append(np.array(starts) / rate * 1000)
    target, reference = onsets
    paired = (target-reference).tolist() if len(target) == len(reference) else []
    print(json.dumps({"sampleRate":rate,"testOnsetsMs":target.tolist(),"controlOnsetsMs":reference.tolist(),
                      "testMinusControlMs":paired,"medianMs":float(np.median(paired)) if paired else None}))
