/** Delay shared by the dry signal and the estimated component, in samples. */
export function componentMixerLatencySamples(sampleRate: number): number {
  return Math.max(1, Math.round(sampleRate * 0.0025));
}

// The available headroom limits only the addition (or subtraction) requested by
// the user. Dry audio can already exceed full scale in a floating-point graph.
function availableFraction(dry: number, adjustment: number): number {
  const sum = dry + adjustment;
  if (sum > 1 && adjustment > 0) return Math.max(0, (1 - dry) / adjustment);
  if (sum < -1 && adjustment < 0) return Math.max(0, (-1 - dry) / adjustment);
  return 1;
}

/** Stereo-linked peak protection for an edit to a separated audio component. */
export class StereoComponentMixer {
  readonly latencySamples: number;
  left = 0;
  right = 0;
  private readonly dryLeft: Float32Array;
  private readonly dryRight: Float32Array;
  private readonly editLeft: Float64Array;
  private readonly editRight: Float64Array;
  private readonly deadlines: Float64Array;
  private readonly limits: Float64Array;
  private readonly release: number;
  private readonly step: number;
  private head = 0;
  private tail = 0;
  private slot = 0;
  private time = 0;
  private level = 1;

  constructor(sampleRate: number) {
    this.latencySamples = componentMixerLatencySamples(sampleRate);
    this.dryLeft = new Float32Array(this.latencySamples);
    this.dryRight = new Float32Array(this.latencySamples);
    this.editLeft = new Float64Array(this.latencySamples);
    this.editRight = new Float64Array(this.latencySamples);
    this.deadlines = new Float64Array(this.latencySamples + 2);
    this.limits = new Float64Array(this.deadlines.length);
    this.release = -Math.expm1(-1 / (sampleRate * 0.030));
    this.step = 1 / this.latencySamples;
  }

  push(dryLeft: number, dryRight: number, editLeft: number, editRight: number): void {
    const outputTime = this.time - this.latencySamples;
    const size = this.deadlines.length;
    // Each upcoming peak imposes a ramp on the preceding samples. The queue
    // holds the tightest ramps in order, so processing is amortized O(1).
    while (this.head !== this.tail && this.deadlines[this.head] < outputTime) {
      this.head = (this.head + 1) % size;
    }
    const limit = Math.min(availableFraction(dryLeft, editLeft), availableFraction(dryRight, editRight));
    if (limit < 1) {
      const intercept = limit + this.time * this.step;
      while (this.head !== this.tail) {
        const last = (this.tail + size - 1) % size;
        if (this.limits[last] < intercept) break;
        this.tail = last;
      }
      this.deadlines[this.tail] = this.time;
      this.limits[this.tail] = intercept;
      this.tail = (this.tail + 1) % size;
    }
    const ceiling = this.head === this.tail ? 1 : Math.max(0, this.limits[this.head] - outputTime * this.step);
    this.level = Math.min(ceiling, this.level + this.release * (1 - this.level));
    const at = this.slot;
    this.left = this.dryLeft[at] + this.level * this.editLeft[at];
    this.right = this.dryRight[at] + this.level * this.editRight[at];
    this.dryLeft[at] = dryLeft;
    this.dryRight[at] = dryRight;
    this.editLeft[at] = editLeft;
    this.editRight[at] = editRight;
    this.slot = (at + 1) % this.latencySamples;
    this.time++;
  }
}
