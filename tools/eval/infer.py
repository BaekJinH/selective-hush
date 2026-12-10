"""Binary stdin: uint32 window count, then count * 15600 float32 LE. One JSON reply per batch."""
import base64
import json
from pathlib import Path
import struct
import sys
import time
from importlib.metadata import version

runtime = Path(__file__).parent / ".python-runtime"
if runtime.exists():
    sys.path.insert(0, str(runtime))
import numpy as np
from ai_edge_litert.interpreter import Interpreter

if version("ai-edge-litert") != "2.3.0":
    raise RuntimeError("Install the pinned ai-edge-litert version from tools/eval/requirements.txt")
model = Interpreter(model_path=sys.argv[1], num_threads=1)
model.allocate_tensors()
input_spec, = model.get_input_details()
output_spec, = model.get_output_details()
assert tuple(input_spec["shape"]) == (15600,) and tuple(output_spec["shape"]) == (1, 521)
while True:
    header = sys.stdin.buffer.read(4)
    if not header:
        break
    n, = struct.unpack("<I", header)
    raw = sys.stdin.buffer.read(n * 15600 * 4)
    windows = np.frombuffer(raw, dtype="<f4").reshape(n, 15600)
    scores = np.empty((n, 521), dtype="<f4")
    elapsed = []
    for k, window in enumerate(windows):
        t = time.perf_counter()
        model.set_tensor(input_spec["index"], window)
        model.invoke()
        scores[k] = model.get_tensor(output_spec["index"])[0]
        elapsed.append(round((time.perf_counter() - t) * 1000, 3))
    print(json.dumps({"rows": base64.b64encode(scores.tobytes()).decode("ascii"), "ms": elapsed}), flush=True)
