export interface OnsetFrame {
  endMs: number;
  rmsDbfs: number;
  riseDb: number;
  hfRatio: number;
  impactDbfs?: number;
  impactRiseDb?: number;
  localRiseDb?: number;
  highRiseDb?: number;
  novelBinShare?: number;
}

const HISTORY_MS = 1500;
const BIN_HZ = 100;
const NUMERICAL_RMS_FLOOR = 1e-12;
const NOVEL_POWER_FLOOR = 10 ** -6.5;
const NOVEL_POWER_RATIO = 10 ** 1.2;

// Hann-windowed one-sided periodogram. Only bin centers strictly above 2 kHz
// contribute. DC and Nyquist occur once; interior bins represent both signs.
class Spectrum {
  private readonly size: number;
  private readonly real: Float64Array;
  private readonly imag: Float64Array;
  private readonly bitReverse: Uint32Array;
  private readonly cosine: Float64Array;
  private readonly sine: Float64Array;
  private readonly tapers = new Map<number, Float64Array>();
  private binHistory?: Float64Array;
  private binCursor = 0;
  private binFrames = 0;
  novelBinShare = 0;

  constructor(private readonly rate: number) {
    const bits = Math.ceil(Math.log2(Math.max(2, Math.ceil(rate / BIN_HZ))));
    this.size = 2 ** bits;
    this.real = new Float64Array(this.size);
    this.imag = new Float64Array(this.size);
    this.bitReverse = new Uint32Array(this.size);
    this.cosine = new Float64Array(this.size / 2);
    this.sine = new Float64Array(this.size / 2);
    for (let i = 1; i < this.size; i++) {
      this.bitReverse[i] = (this.bitReverse[i >> 1] >> 1) | ((i & 1) << (bits - 1));
    }
    for (let i = 0; i < this.size / 2; i++) {
      const phase = -2 * Math.PI * i / this.size;
      this.cosine[i] = Math.cos(phase);
      this.sine[i] = Math.sin(phase);
    }
  }

  resetNovelty(): void {
    this.binHistory = undefined;
    this.binFrames = this.binCursor = this.novelBinShare = 0;
  }

  private updateNovelty(meanPower: number, total: number): void {
    this.novelBinShare = 0;
    if (this.rate < 12_000) return;
    const width = this.rate / this.size;
    const first = Math.ceil(250 / width), last = Math.floor(6000 / width);
    const bins = last - first + 1;
    this.binHistory ??= new Float64Array(12 * bins);
    const history = this.binHistory;
    // Mean-square power in an equivalent 62.5 Hz bin, independent of native FFT padding.
    const scale = total > 0 ? meanPower / total * (62.5 / width) : 0;
    let novel = 0;
    for (let j = 0; j < bins; j++) {
      const k = first + j;
      const sides = k === this.size / 2 ? 1 : 2;
      const power = scale * sides * (this.real[k] ** 2 + this.imag[k] ** 2);
      if (this.binFrames >= 3 && power >= 1e-6) {
        let reference = NOVEL_POWER_FLOOR;
        for (let age = 3; age <= this.binFrames; age++) {
          const slot = (this.binCursor + 12 - age) % 12;
          reference = Math.max(reference, history[slot * bins + j]);
        }
        if (power >= reference * NOVEL_POWER_RATIO) novel++;
      }
      history[this.binCursor * bins + j] = power;
    }
    this.binCursor = (this.binCursor + 1) % 12;
    this.binFrames = Math.min(12, this.binFrames + 1);
    this.novelBinShare = novel / bins;
  }

  ratio(pcm: Float32Array, count: number, meanPower: number, measureNovelty: boolean): number {
    if (this.rate <= 4000) return 0;
    if (meanPower === 0) {
      if (measureNovelty) this.updateNovelty(0, 0);
      return 0;
    }
    let taper = this.tapers.get(count);
    if (!taper) {
      taper = Float64Array.from({length: count}, (_, i) => 0.5 - 0.5 * Math.cos(2 * Math.PI * i / count));
      this.tapers.set(count, taper);
    }
    this.real.fill(0);
    this.imag.fill(0);
    for (let i = 0; i < count; i++) this.real[this.bitReverse[i]] = pcm[i] * taper[i];
    for (let length = 2; length <= this.size; length *= 2) {
      const half = length / 2;
      const stride = this.size / length;
      for (let base = 0; base < this.size; base += length) {
        for (let j = 0; j < half; j++) {
          const left = base + j;
          const right = left + half;
          const c = this.cosine[j * stride];
          const s = this.sine[j * stride];
          const re = this.real[right] * c - this.imag[right] * s;
          const im = this.real[right] * s + this.imag[right] * c;
          this.real[right] = this.real[left] - re;
          this.imag[right] = this.imag[left] - im;
          this.real[left] += re;
          this.imag[left] += im;
        }
      }
    }
    let high = 0;
    let total = 0;
    for (let k = 0; k <= this.size / 2; k++) {
      const sides = k === 0 || k === this.size / 2 ? 1 : 2;
      const power = sides * (this.real[k] ** 2 + this.imag[k] ** 2);
      total += power;
      if (k * this.rate > 2000 * this.size) high += power;
    }
    if (measureNovelty) this.updateNovelty(meanPower, total);
    return total > 0 ? high / total : 0;
  }
}

/** Shared streaming feature extractor for live PCM and cached evaluation replay. */
export class GuardAnalyzer {
  constructor(private measureNovelty = true) {}

  setNovelty(enabled: boolean): void {
    if (this.measureNovelty !== enabled) this.spectrum?.resetNovelty();
    this.measureNovelty = enabled;
  }
  private rate = 0;
  private expectedMs = 0;
  private spectrum?: Spectrum;
  private buffer = new Float32Array(0);
  private filled = 0;
  private count = 0;
  private phase = 0;
  private energy = 0;
  private dc = 0;
  private low = 0;
  private dcAlpha = 0;
  private lowAlpha = 0;
  private lowEnergy = 0;
  private readonly recent: {low:number; full:number; high:number}[] = [];
  private readonly history: { endMs: number; rms: number }[] = [];
  private readonly sorted: number[] = [];

  private nextCount(): number {
    // Fractional native frame sizes (220 or 221 samples at 22.05 kHz) maintain
    // a 10 ms clock across chunks without accumulating rounding drift.
    this.phase += this.rate;
    const n = Math.floor(this.phase / BIN_HZ);
    this.phase %= BIN_HZ;
    return Math.max(1, n);
  }

  push(samples: Float32Array, rate: number, tMs: number, emit: (frame: OnsetFrame) => void): void {
    if (rate !== this.rate || Math.abs(tMs - this.expectedMs) > 1000 / rate) {
      this.rate = rate;
      this.spectrum = new Spectrum(rate);
      this.buffer = new Float32Array(Math.max(1, Math.ceil(rate / BIN_HZ)));
      this.phase = 0;
      this.count = this.nextCount();
      this.filled = this.energy = 0;
      this.history.length = this.sorted.length = 0;
      this.dc = this.low = this.lowEnergy = 0;
      this.dcAlpha = -Math.expm1(-2 * Math.PI * 30 / rate);
      this.lowAlpha = -Math.expm1(-2 * Math.PI * 250 / rate);
      this.recent.length = 0;
    }
    for (let i = 0; i < samples.length; i++) {
      const value = samples[i];
      this.buffer[this.filled++] = value;
      this.energy += value * value;
      this.dc += this.dcAlpha * (value - this.dc);
      this.low += this.lowAlpha * (value - this.dc - this.low);
      this.lowEnergy += this.low * this.low;
      if (this.filled === this.count) {
        this.finish(tMs + (i + 1) * 1000 / rate, emit);
        this.filled = this.energy = this.lowEnergy = 0;
        this.count = this.nextCount();
      }
    }
    this.expectedMs = tMs + samples.length * 1000 / rate;
  }

  private finish(endMs: number, emit: (frame: OnsetFrame) => void): void {
    while (this.history.length && this.history[0].endMs < endMs - HISTORY_MS - 1e-6) {
      const expired = this.history.shift()!;
      this.sorted.splice(this.sorted.indexOf(expired.rms), 1);
    }
    const rms = Math.sqrt(this.energy / this.count);
    const n = this.sorted.length;
    const median = n ? (this.sorted[(n - 1) >> 1] + this.sorted[n >> 1]) / 2 : rms;
    const rmsDbfs = 20 * Math.log10(Math.max(rms, NUMERICAL_RMS_FLOOR));
    const riseDb = rmsDbfs - 20 * Math.log10(Math.max(NUMERICAL_RMS_FLOOR, median));
    const hfRatio = this.spectrum!.ratio(this.buffer, this.count, this.energy / this.count, this.measureNovelty);
    // The band is unobservable at capture rates whose Nyquist limit is <=250 Hz.
    const impactDbfs = this.rate > 500 ? 10 * Math.log10(Math.max(this.lowEnergy / this.count, 1e-24)) : -240;
    const highDbfs = rmsDbfs + 10 * Math.log10(Math.max(1e-16, hfRatio));
    // Independent band maxima over complete frames 30–120 ms in the past.
    // The floor limits how much apparent contrast silence can create.
    let lowRef = -60, fullRef = -60, highRef = -60;
    for (let i = 0; i < this.recent.length - 2; i++) {
      const past = this.recent[i];
      lowRef = Math.max(lowRef, past.low);
      fullRef = Math.max(fullRef, past.full);
      highRef = Math.max(highRef, past.high);
    }
    const ready = this.recent.length >= 3;
    const impactRiseDb = ready ? impactDbfs - lowRef : 0;
    const localRiseDb = ready ? rmsDbfs - fullRef : 0;
    const highRiseDb = ready ? highDbfs - highRef : 0;
    if (this.recent.length === 12) this.recent.shift();
    this.recent.push({low:impactDbfs, full:rmsDbfs, high:highDbfs});
    emit({endMs, rmsDbfs, riseDb, hfRatio, impactDbfs, impactRiseDb, localRiseDb, highRiseDb,
      novelBinShare:this.spectrum!.novelBinShare});
    this.history.push({ endMs, rms });
    let lo = 0;
    let hi = n;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (this.sorted[mid] < rms) lo = mid + 1;
      else hi = mid;
    }
    this.sorted.splice(lo, 0, rms);
  }
}
