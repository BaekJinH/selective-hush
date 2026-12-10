import trained from './gunshot-mask-v2.json';

import { Dense } from './mask-dense';

const [embedding, context, output] = trained.layers.map(layer => new Dense(layer));
const lags = trained.lags;
const slots = Math.max(...lags) + 1;
const gridHz = trained.sampleRate / (2*(trained.bins-1));

/** Predicts a gunshot power-ratio mask using only the current and earlier spectra. */
export class GunshotMaskNet {
  readonly magnitude: Float64Array;
  readonly mask: Float32Array;
  frameConfidence = 0;
  private readonly input = new Float32Array(trained.bins);
  private readonly embeddingRing = Array.from({length:slots}, () => new Float32Array(embedding.outputs));
  private readonly contextInput = new Float32Array(context.inputs);
  private readonly hidden = new Float32Array(context.outputs);
  private readonly learned = new Float32Array(output.outputs);
  private readonly sourceBin = new Uint16Array(trained.bins);
  private readonly sourceFraction = new Float32Array(trained.bins);
  private readonly outputBin: Uint16Array;
  private readonly outputFraction: Float32Array;
  private cursor = 0;

  constructor(sampleRate: number, private readonly fftSize: number) {
    const bins = 1 + fftSize/2;
    this.magnitude = new Float64Array(bins);
    this.mask = new Float32Array(bins);
    this.outputBin = new Uint16Array(bins);
    this.outputFraction = new Float32Array(bins);
    for (let i = 0; i < trained.bins; i++) {
      const location = i*gridHz*fftSize/sampleRate;
      this.sourceBin[i] = Math.min(Math.floor(location),bins-1);
      this.sourceFraction[i] = location > bins-1 ? 0 : location-Math.floor(location);
    }
    for (let k = 0; k < bins; k++) {
      const location = Math.min(trained.bins-1,k*sampleRate/fftSize/gridHz);
      this.outputBin[k] = Math.floor(location);
      this.outputFraction[k] = location-Math.floor(location);
    }
  }

  predict(): void {
    const m = this.magnitude, scale = trained.logScale / this.fftSize;
    for (let i = 0; i < this.input.length; i++) {
      const k = this.sourceBin[i], w = this.sourceFraction[i];
      const magnitude = m[k] + w * (m[Math.min(k+1,m.length-1)]-m[k]);
      this.input[i] = Math.log1p(scale * magnitude);
    }
    embedding.evaluate(this.input,this.embeddingRing[this.cursor]);
    for (let j = 0; j < lags.length; j++) {
      this.contextInput.set(this.embeddingRing[(this.cursor+slots-lags[j]) % slots],j*embedding.outputs);
    }
    context.evaluate(this.contextInput,this.hidden);
    output.evaluate(this.hidden,this.learned,true);
    this.cursor = (this.cursor+1) % slots;
    const {lower, width, maskFloor} = trained.gate;
    this.frameConfidence = this.learned[trained.bins];
    const t = Math.min(1,Math.max(0,(this.frameConfidence-lower)/width));
    const gain = t*t*(3-2*t);
    for (let k = 0; k < this.mask.length; k++) {
      const i = this.outputBin[k], w = this.outputFraction[k];
      // Above the 8 kHz supervision band, use the high-band estimate. This is
      // an extrapolation and is reported separately from measured 16 kHz results.
      const p0 = Math.max(0,(this.learned[i]-maskFloor)/(1-maskFloor));
      const p1 = Math.max(0,(this.learned[Math.min(i+1,trained.bins-1)]-maskFloor)/(1-maskFloor));
      this.mask[k] = gain*(p0+w*(p1-p0));
    }
  }
}
