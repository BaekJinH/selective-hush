/** Length of the stereo peak reducer's dry delay, in native samples. */
export function fastPeakLatencySamples(sampleRate: number): number {
  if (!Number.isFinite(sampleRate) || sampleRate < 8000 || sampleRate > 192000) {
    throw new RangeError('FastPeakReducer needs a sample rate from 8000 to 192000 Hz');
  }
  return Math.round(sampleRate * 0.002);
}

/** Stereo-linked sample-peak limiter. One gain affects everything in the mix. */
export class FastPeakReducer {
  readonly latencySamples: number;
  private readonly leftDelay: Float32Array;
  private readonly rightDelay: Float32Array;
  private readonly peaks: Float32Array;
  private readonly positions: Float64Array;
  private readonly attackStep: number;
  private readonly holdSamples: number;
  private readonly release: number;
  private head = 0;
  private tail = 0;
  private cursor = 0;
  private clock = 0;
  private holdUntil = 0;
  private gain = 1;
  private ceiling = 1;
  private mutePeaks = false;
  private recentMinimum = 1;

  /** Lowest stereo gain used in the last process call, including any release. */
  get minimumBlockGain(): number { return this.recentMinimum; }

  constructor(sampleRate: number) {
    this.latencySamples = fastPeakLatencySamples(sampleRate);
    this.leftDelay = new Float32Array(this.latencySamples);
    this.rightDelay = new Float32Array(this.latencySamples);
    // The window includes both the sample being rendered and the newest input.
    this.peaks = new Float32Array(this.latencySamples + 2);
    this.positions = new Float64Array(this.peaks.length);
    this.attackStep = 1 / this.latencySamples;
    this.holdSamples = Math.round(sampleRate * 0.12);
    this.release = -Math.expm1(-1 / (sampleRate * 0.06));
  }

  /** Linear amplitude. Zero silences the mix, one passes delayed dry samples. */
  setCeiling(value: number): void {
    if (!Number.isFinite(value)) throw new RangeError('Peak ceiling must be finite');
    this.ceiling = Math.max(0, Math.min(1, value));
  }

  /** Fade to silence for an above-ceiling event, then reuse the same hold and release. */
  setMutePeaks(enabled: boolean): void {
    this.mutePeaks = enabled;
  }

  private windowPeak(inputPeak: number): number {
    const size = this.peaks.length;
    const oldest = this.clock - this.latencySamples;
    if (this.head !== this.tail && this.positions[this.head] < oldest) {
      this.head = (this.head + 1) % size;
    }
    // Keep candidates in descending order. Each sample enters and leaves once.
    while (this.head !== this.tail) {
      const last = (this.tail + size - 1) % size;
      if (this.peaks[last] > inputPeak) break;
      this.tail = last;
    }
    this.peaks[this.tail] = inputPeak;
    this.positions[this.tail] = this.clock;
    this.tail = (this.tail + 1) % size;
    return this.peaks[this.head];
  }

  process(left: Float32Array, right: Float32Array, outLeft: Float32Array, outRight: Float32Array): void {
    if (left.length !== right.length || left.length !== outLeft.length || left.length !== outRight.length) {
      throw new RangeError('Stereo buffers must have matching lengths');
    }
    const ceiling = this.ceiling;
    let minimum = 1;
    for (let i = 0; i < left.length; i++) {
      const l = left[i], r = right[i];
      const dryL = this.leftDelay[this.cursor], dryR = this.rightDelay[this.cursor];
      this.leftDelay[this.cursor] = l;
      this.rightDelay[this.cursor] = r;
      this.cursor = (this.cursor + 1) % this.latencySamples;
      const peak = this.windowPeak(Math.max(Math.abs(l), Math.abs(r)));
      if (ceiling === 1) {
        this.gain = 1;
        this.holdUntil = this.clock;
      } else if (ceiling === 0) {
        this.gain = 0;
        this.holdUntil = this.clock;
      } else {
        let target = 1;
        if (peak > ceiling) target = this.mutePeaks ? 0 : ceiling / peak;
        if (target <= this.gain) {
          this.gain = Math.max(target, this.gain - this.attackStep);
          if (target < 1) this.holdUntil = this.clock + this.holdSamples;
        } else if (this.clock >= this.holdUntil) {
          this.gain += this.release * (target - this.gain);
        }
        // A live ceiling edit may arrive after a buffered peak's attack began.
        const dryPeak = Math.max(Math.abs(dryL), Math.abs(dryR));
        if (this.mutePeaks && dryPeak > ceiling) this.gain = 0;
        else if (dryPeak * this.gain > ceiling) this.gain = ceiling / dryPeak;
      }
      outLeft[i] = dryL * this.gain;
      outRight[i] = dryR * this.gain;
      minimum = Math.min(minimum, this.gain);
      this.clock++;
    }
    this.recentMinimum = minimum;
  }
}
