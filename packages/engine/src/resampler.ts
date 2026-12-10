const OUTPUT_RATE = 16_000;
const PHASES = 64;

// Causal windowed-sinc interpolation with phase carried across capture blocks.
// The analysis path has a fixed filter delay; the playback path never enters it.
export class Resampler {
  private inputRate = 0;
  private phase = 0;
  private cursor = 0;
  private history = new Float32Array(0);
  private kernels = new Float32Array(0);

  private reset(rate: number): void {
    this.inputRate = rate;
    this.phase = 0;
    this.cursor = 0;
    if (rate === OUTPUT_RATE) return;
    const taps = 32 * Math.ceil(Math.max(1, rate / OUTPUT_RATE));
    this.history = new Float32Array(taps);
    this.kernels = new Float32Array(taps * (PHASES + 1));
    const cutoff = 0.94 * Math.min(1, OUTPUT_RATE / rate);
    for (let p = 0; p <= PHASES; p++) {
      const row = p * taps;
      let total = 0;
      for (let k = 0; k < taps; k++) {
        const x = (k - (taps - 1) / 2 - p / PHASES) * cutoff;
        const sinc = x === 0 ? 1 : Math.sin(Math.PI * x) / (Math.PI * x);
        const hann = 0.5 - 0.5 * Math.cos(2 * Math.PI * k / (taps - 1));
        this.kernels[row + k] = hann * sinc;
        total += this.kernels[row + k];
      }
      for (let k = 0; k < taps; k++) this.kernels[row + k] /= total;
    }
  }

  push(input: Float32Array, rate: number): Float32Array {
    if (rate !== this.inputRate) this.reset(rate);
    if (rate === OUTPUT_RATE) return input;
    const output = new Float32Array(Math.floor((this.phase + input.length * OUTPUT_RATE) / rate));
    const taps = this.history.length;
    let out = 0;
    for (const sample of input) {
      this.history[this.cursor] = sample;
      this.phase += OUTPUT_RATE;
      while (this.phase >= rate) {
        this.phase -= rate;
        const row = Math.round(this.phase / OUTPUT_RATE * PHASES) * taps;
        let value = 0;
        let read = this.cursor;
        for (let k = 0; k < taps; k++) {
          value += this.history[read] * this.kernels[row + k];
          if (--read < 0) read = taps - 1;
        }
        output[out++] = value;
      }
      if (++this.cursor === taps) this.cursor = 0;
    }
    return output;
  }
}
