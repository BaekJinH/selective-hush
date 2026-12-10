import trained from './gunshot-mask-v4.json';
import { Dense } from './mask-dense';
import { gunshotLookaheadFrames } from './selective-timing';

const [embedding, near, far, projection] = trained.layers.map(layer => new Dense(layer));
if (Math.max(...trained.near) !== gunshotLookaheadFrames) throw new Error('Incompatible gunshot model timing');
const embeddingSlots = gunshotLookaheadFrames - Math.min(...trained.near) + 1;
const contextSlots = 1 - Math.min(...trained.far);
const frequencies = trained.frequencyHz;
const offset = trained.logitOffset;

function history(slots: number, width: number): Float32Array[] {
  return Array.from({length: slots}, () => new Float32Array(width));
}

/** Four later spectra supply context before the matching delayed spectrum is edited. */
export class LayeredGunshotNet {
  readonly magnitude: Float64Array;
  readonly mask: Float32Array;
  private readonly input = new Float32Array(2 * trained.bins);
  private readonly savedEmbedding = history(embeddingSlots, embedding.outputs);
  private readonly savedContext = history(contextSlots, near.outputs);
  private readonly nearInput = new Float32Array(near.inputs);
  private readonly farInput = new Float32Array(far.inputs);
  private readonly broad = new Float32Array(far.outputs);
  private readonly projectionInput = new Float32Array(projection.inputs);
  private readonly logits = new Float32Array(projection.outputs);
  private readonly probabilities = new Float32Array(projection.outputs);
  private readonly sourceBin = new Uint16Array(trained.bins);
  private readonly sourceFraction = new Float32Array(trained.bins);
  private readonly outputBin: Uint16Array;
  private readonly outputFraction: Float32Array;
  private readonly outputSupported: Uint8Array;
  private readonly highestInputBin: number;
  private frame = 0;

  constructor(sampleRate: number, private readonly fftSize: number) {
    const bins = fftSize / 2 + 1;
    this.magnitude = new Float64Array(bins);
    this.mask = new Float32Array(bins);
    this.outputBin = new Uint16Array(bins);
    this.outputFraction = new Float32Array(bins);
    this.outputSupported = new Uint8Array(bins);
    let highest = 0;
    while (highest + 1 < frequencies.length && frequencies[highest + 1] <= sampleRate / 2) highest++;
    this.highestInputBin = highest;
    for (let i = 0; i < trained.bins; i++) {
      const source = Math.min(bins - 1, frequencies[i] * fftSize / sampleRate);
      this.sourceBin[i] = Math.floor(source);
      this.sourceFraction[i] = source - this.sourceBin[i];
    }
    let targetBin = 0;
    for (let k = 0; k < bins; k++) {
      const hz = k * sampleRate / fftSize;
      this.outputSupported[k] = hz <= frequencies[frequencies.length - 1] ? 1 : 0;
      while (targetBin + 1 < frequencies.length && frequencies[targetBin + 1] <= hz) targetBin++;
      this.outputBin[k] = targetBin;
      const next = Math.min(targetBin + 1, frequencies.length - 1);
      this.outputFraction[k] = next === targetBin ? 0 :
        (hz - frequencies[targetBin]) / (frequencies[next] - frequencies[targetBin]);
    }
  }

  predict(): void {
    const bins = trained.bins;
    let mean = 0;
    for (let i = 0; i < bins; i++) {
      const k = this.sourceBin[i];
      const next = Math.min(k + 1, this.magnitude.length - 1);
      const mag = i <= this.highestInputBin ?
        (this.magnitude[k] + this.sourceFraction[i] * (this.magnitude[next] - this.magnitude[k])) / this.fftSize : 0;
      this.input[i] = Math.log1p(1400 * mag);
      this.input[i + bins] = mag;
      if (i < trained.normalizationBins) mean += mag;
    }
    const scale = 3 / (.00003 + mean / trained.normalizationBins);
    for (let i = bins; i < this.input.length; i++) this.input[i] = Math.log1p(scale * this.input[i]);

    const at = this.frame % embeddingSlots;
    embedding.evaluate(this.input, this.savedEmbedding[at]);
    const anchor = this.frame - gunshotLookaheadFrames;
    this.frame++;
    if (anchor < 0) {
      this.mask.fill(0);
      return;
    }
    for (let j = 0; j < trained.near.length; j++) {
      const slot = (anchor + trained.near[j] + embeddingSlots) % embeddingSlots;
      this.nearInput.set(this.savedEmbedding[slot], j * embedding.outputs);
    }
    const center = this.savedContext[anchor % contextSlots];
    near.evaluate(this.nearInput, center);
    for (let j = 0; j < trained.far.length; j++) {
      const slot = (anchor + trained.far[j] + contextSlots) % contextSlots;
      this.farInput.set(this.savedContext[slot], j * near.outputs);
    }
    far.evaluate(this.farInput, this.broad);
    this.projectionInput.set(this.savedEmbedding[anchor % embeddingSlots], 0);
    this.projectionInput.set(center, embedding.outputs);
    this.projectionInput.set(this.broad, embedding.outputs + near.outputs);
    // evaluate() normally applies ReLU to hidden layers; the last layer needs
    // its signed log-odds to apply the held-back per-frequency bias.
    projection.logits(this.projectionInput, this.logits);
    for (let i = 0; i < bins; i++) {
      const p = 1 / (1 + Math.exp(-Math.max(-20, Math.min(20, this.logits[i] - offset))));
      this.probabilities[i] = p;
    }
    for (let k = 0; k < this.mask.length; k++) {
      const i = this.outputBin[k], next = Math.min(i + 1, bins - 1);
      // Each band through 24 kHz has its own supervised estimate. Frequencies
      // outside the model's measured bandwidth remain unchanged.
      this.mask[k] = this.outputSupported[k] === 0 ? 0 :
        this.probabilities[i] + this.outputFraction[k] * (this.probabilities[next] - this.probabilities[i]);
    }
  }
}
