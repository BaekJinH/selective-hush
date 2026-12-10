import { LayeredGunshotNet } from './layered-gunshot-net';
import { StereoComponentMixer } from './component-mixer';
import { fftSizeAt, gunshotLookaheadFrames, selectiveLatencySamples } from './selective-timing';

export { selectiveLatencySamples } from './selective-timing';

// Experimental gunshot component estimator. Arming authorizes the model before any YAMNet result.
// Each channel uses the same pretrained network and its own evidence. The delayed dry samples
// remain in the output, so subtraction and boost affect only the estimated component.

/** In-place radix-2 transform. Packing L+iR requires one transform per stereo frame. */
class StereoFFT {
  readonly real: Float64Array;
  readonly imag: Float64Array;
  private readonly reverse: Uint32Array;
  private readonly cosine: Float64Array;
  private readonly sine: Float64Array;

  constructor(readonly size: number) {
    this.real = new Float64Array(size);
    this.imag = new Float64Array(size);
    this.reverse = new Uint32Array(size);
    this.cosine = new Float64Array(size / 2);
    this.sine = new Float64Array(size / 2);
    for (let i = 1; i < size; i++) {
      this.reverse[i] = (this.reverse[i >> 1] >> 1) | ((i & 1) * (size / 2));
    }
    for (let k = 0; k < size / 2; k++) {
      this.cosine[k] = Math.cos(2 * Math.PI * k / size);
      this.sine[k] = Math.sin(-2 * Math.PI * k / size);
    }
  }

  run(inverse: boolean): void {
    const {size, real, imag} = this;
    for (let i = 0; i < size; i++) {
      const j = this.reverse[i];
      if (j > i) {
        const re = real[i], im = imag[i];
        real[i] = real[j]; imag[i] = imag[j];
        real[j] = re; imag[j] = im;
      }
    }
    for (let width = 2; width <= size; width *= 2) {
      const half = width / 2, stride = size / width;
      for (let start = 0; start < size; start += width) {
        for (let k = 0; k < half; k++) {
          const a = start + k, b = a + half;
          const c = this.cosine[k * stride], s = this.sine[k * stride] * (inverse ? -1 : 1);
          const re = real[b] * c - imag[b] * s;
          const im = real[b] * s + imag[b] * c;
          real[b] = real[a] - re; imag[b] = imag[a] - im;
          real[a] += re; imag[a] += im;
        }
      }
    }
  }
}

export class SelectiveGunshot {
  readonly latencySamples: number;
  /** Fraction of the last analysed frame's power attributed to the armed target. */
  estimatedTargetShare = 0;
  private readonly fft: StereoFFT;
  private readonly spectraReal: Float64Array[];
  private readonly spectraImag: Float64Array[];
  private spectrumCursor = 0;
  private readonly taper: Float64Array;
  private readonly dryL: Float32Array;
  private readonly dryR: Float32Array;
  private readonly alignedDryL: Float32Array;
  private readonly alignedDryR: Float32Array;
  private alignedCursor = 0;
  private readonly targetL: Float64Array;
  private readonly targetR: Float64Array;
  private readonly left: LayeredGunshotNet;
  private readonly right: LayeredGunshotNet;
  private readonly mixer: StereoComponentMixer;
  private readonly fade: number;
  private cursor = 0;
  private armed = false;
  private targetGain = 1;
  private delta = 0;

  constructor(readonly sampleRate: number) {
    const n = fftSizeAt(sampleRate);
    this.latencySamples = selectiveLatencySamples(sampleRate);
    this.fft = new StereoFFT(n);
    this.spectraReal = Array.from({length:gunshotLookaheadFrames + 1}, () => new Float64Array(n));
    this.spectraImag = Array.from({length:gunshotLookaheadFrames + 1}, () => new Float64Array(n));
    this.taper = Float64Array.from({length:n}, (_,i) => Math.sin(Math.PI * (i + .5) / n));
    this.dryL = new Float32Array(n); this.dryR = new Float32Array(n);
    this.alignedDryL = new Float32Array(n + n / 2 * gunshotLookaheadFrames);
    this.alignedDryR = new Float32Array(this.alignedDryL.length);
    this.targetL = new Float64Array(n); this.targetR = new Float64Array(n);
    this.left = new LayeredGunshotNet(sampleRate,n);
    this.right = new LayeredGunshotNet(sampleRate,n);
    this.mixer = new StereoComponentMixer(sampleRate);
    this.fade = -Math.expm1(-1 / (sampleRate * .008));
  }

  setTargetGain(value: number): void {
    if (!Number.isFinite(value) || value < 0 || value > 2) {
      throw new RangeError('Target gain must be finite and in [0,2]');
    }
    this.targetGain = value;
  }

  setArmed(armed: boolean): void {
    this.armed = armed;
  }

  private frame(): void {
    const n = this.fft.size, half = n / 2, wrap = n - 1;
    const {real, imag} = this.fft;
    for (let i = 0; i < n; i++) {
      const at = (this.cursor + i) & wrap;
      real[i] = this.dryL[at] * this.taper[i];
      imag[i] = this.dryR[at] * this.taper[i];
    }
    this.fft.run(false);
    for (let k = 0; k <= half; k++) {
      const j = (n - k) & wrap;
      const lr = (real[k] + real[j]) * .5, li = (imag[k] - imag[j]) * .5;
      const rr = (imag[k] + imag[j]) * .5, ri = (real[j] - real[k]) * .5;
      this.left.magnitude[k] = Math.sqrt(lr * lr + li * li);
      this.right.magnitude[k] = Math.sqrt(rr * rr + ri * ri);
    }
    this.left.predict();
    this.right.predict();
    // The model output corresponds to an earlier frame. Its original complex
    // spectrum must be retained, not reconstructed from the newest magnitudes.
    this.spectraReal[this.spectrumCursor].set(real);
    this.spectraImag[this.spectrumCursor].set(imag);
    this.spectrumCursor = (this.spectrumCursor + 1) % this.spectraReal.length;
    real.set(this.spectraReal[this.spectrumCursor]);
    imag.set(this.spectraImag[this.spectrumCursor]);

    let pickedPower = 0, inputPower = 0;
    for (let k = 0; k <= half; k++) {
      const j = (n - k) & wrap;
      const ml = this.left.mask[k], mr = this.right.mask[k];
      const lr = (real[k] + real[j]) * .5, li = (imag[k] - imag[j]) * .5;
      const rr = (imag[k] + imag[j]) * .5, ri = (real[j] - real[k]) * .5;
      real[k] = ml * lr - mr * ri; imag[k] = ml * li + mr * rr;
      real[j] = ml * lr + mr * ri; imag[j] = -ml * li + mr * rr;
      const weight = k === j ? 1 : 2;
      const pl = weight * (lr * lr + li * li), pr = weight * (rr * rr + ri * ri);
      inputPower += pl + pr; pickedPower += ml * ml * pl + mr * mr * pr;
    }
    this.estimatedTargetShare = this.armed && inputPower > 0 ? pickedPower / inputPower : 0;
    this.fft.run(true);
    for (let i = 0; i < n; i++) {
      const at = (this.cursor + i) & wrap, scale = this.taper[i] / n;
      this.targetL[at] += real[i] * scale;
      this.targetR[at] += imag[i] * scale;
    }
  }

  /** Accepts arbitrary block lengths, including in-place stereo processing. */
  process(left: Float32Array, right: Float32Array, outLeft: Float32Array, outRight: Float32Array): void {
    if (right.length !== left.length || outLeft.length !== left.length || outRight.length !== left.length) {
      throw new RangeError('All four blocks must have the same length');
    }
    const desired = this.armed ? this.targetGain - 1 : 0;
    const n = this.fft.size, wrap = n - 1;
    for (let i = 0; i < left.length; i++) {
      const at = this.cursor, dryAt = this.alignedCursor;
      const dl = this.alignedDryL[dryAt], dr = this.alignedDryR[dryAt];
      this.dryL[at] = this.alignedDryL[dryAt] = left[i];
      this.dryR[at] = this.alignedDryR[dryAt] = right[i];
      this.alignedCursor = dryAt + 1 === this.alignedDryL.length ? 0 : dryAt + 1;
      this.delta += (desired - this.delta) * this.fade;
      this.mixer.push(dl, dr, this.delta * this.targetL[at], this.delta * this.targetR[at]);
      outLeft[i] = this.mixer.left;
      outRight[i] = this.mixer.right;
      this.targetL[at] = 0; this.targetR[at] = 0;
      this.cursor = (at + 1) & wrap;
      if ((this.cursor & (n / 2 - 1)) === 0) this.frame();
    }
  }
}
