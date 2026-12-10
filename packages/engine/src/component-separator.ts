import trained from './component-mask-v3.json';
import { COMPONENT_IDS, componentLatencySamples, type ComponentId } from './component-contract';
import { ComponentFFT } from './component-fft';
import { Dense } from './mask-dense';
import { RepeatedSoundMatcher, type ExactSound } from './repeated-sound';

export { COMPONENT_IDS, componentLatencySamples, type ComponentId } from './component-contract';

const groups = COMPONENT_IDS.length;
const edges = trained.edges;
const bands = edges.length - 1;
const layers = trained.layers.map(layer => new Dense(layer));
const groupLayers = trained.impactLayers.map(layer => new Dense(layer));
if (trained.impactFeatures !== 'joint' || groupLayers[0].inputs !== bands * 4 ||
    groupLayers[3].outputs !== bands * 8) throw new Error('Unexpected impact model layout');
const nearLags = [0, 1, 3, 8, 20];
const farLags = [0, 1, 5, 16];
if (trained.classes.join(',') !== COMPONENT_IDS.join(',')) throw new Error('Component model class order mismatch');

class BandGrid {
  readonly at: Int16Array;
  readonly inverseCounts = new Float32Array(bands);
  readonly lower: Int16Array;
  readonly fraction: Float32Array;

  constructor(rate: number, size: number) {
    const length = size / 2 + 1;
    this.at = new Int16Array(length);
    this.lower = new Int16Array(length);
    this.fraction = new Float32Array(length);
    const centers = Array.from({length: bands}, (_, i) => (edges[i] + edges[i + 1] - 1) / 2);
    let band = 0, lower = 0;
    for (let k = 0; k < length; k++) {
      const index = k * rate * trained.size / (size * trained.rate);
      if (index > trained.size / 2) {
        this.at[k] = this.lower[k] = -1;
        continue;
      }
      while (band + 1 < bands && index >= edges[band + 1]) band++;
      this.at[k] = band;
      this.inverseCounts[band]++;
      while (lower + 1 < bands && index >= centers[lower + 1]) lower++;
      this.lower[k] = lower;
      if (lower + 1 < bands) this.fraction[k] = Math.max(0, (index-centers[lower])/(centers[lower+1]-centers[lower]));
    }
    for (let i = 0; i < bands; i++) this.inverseCounts[i] = 1 / Math.max(1, this.inverseCounts[i]);
  }
}

function ring(length: number, width: number) {
  return Array.from({length}, () => new Float32Array(width));
}

/** Past-only encoding shared by the category and impact heads. Each channel
 * owns separate history; matrices are loaded only once in the worklet module. */
class TemporalHead {
  private readonly embedding: Float32Array[];
  private readonly context: Float32Array[];
  private readonly near: Float32Array;
  private readonly far: Float32Array;
  private readonly deep: Float32Array;
  private readonly combined: Float32Array;
  readonly output: Float32Array;
  private frame = 0;

  constructor(private readonly matrices: Dense[]) {
    this.embedding = ring(21, matrices[0].outputs);
    this.context = ring(17, matrices[1].outputs);
    this.near = new Float32Array(matrices[1].inputs);
    this.far = new Float32Array(matrices[2].inputs);
    this.deep = new Float32Array(matrices[2].outputs);
    this.combined = new Float32Array(matrices[3].inputs);
    this.output = new Float32Array(matrices[3].outputs);
  }

  predict(features: Float32Array) {
    const embedding = this.embedding[this.frame % this.embedding.length];
    const context = this.context[this.frame % this.context.length];
    this.matrices[0].evaluate(features, embedding);
    for (let i=0;i<nearLags.length;i++) {
      const slot = (this.frame + this.embedding.length - nearLags[i]) % this.embedding.length;
      this.near.set(this.embedding[slot],i*embedding.length);
    }
    this.matrices[1].evaluate(this.near,context);
    for (let i=0;i<farLags.length;i++) {
      const slot = (this.frame + this.context.length - farLags[i]) % this.context.length;
      this.far.set(this.context[slot],i*context.length);
    }
    this.matrices[2].evaluate(this.far,this.deep);
    this.combined.set(embedding);
    this.combined.set(context,embedding.length);
    this.combined.set(this.deep,embedding.length+context.length);
    this.matrices[3].logits(this.combined,this.output);
    this.frame++;
  }
}

class ChannelEstimate {
  readonly power: Float64Array;
  readonly estimatedRemoval: Float32Array;
  private readonly bandRms = new Float32Array(bands);
  private readonly previousRms = new Float32Array(bands);
  private readonly features = new Float32Array(Math.max(layers[0].inputs, groupLayers[0].inputs));
  private readonly net = new TemporalHead(layers);
  private readonly impact = new TemporalHead(groupLayers);
  private readonly otherRemoval = new Float32Array(bands);
  private readonly bandImpact = new Float32Array(bands);
  private readonly nonImpact = new Float32Array(bands);
  private conditionalImpactRemoval = 0;
  private readonly magnitude: Float64Array;
  private readonly shortBed: Float64Array;
  private readonly longBed: Float64Array;
  private readonly phase: Float32Array;
  private readonly persistence: Float32Array;
  private readonly previousReal: Float64Array;
  private readonly previousImag: Float64Array;
  private readonly previousAdvanceReal: Float64Array;
  private readonly previousAdvanceImag: Float64Array;
  private readonly previousMagnitude: Float64Array;
  private readonly previousAdvanceMagnitude: Float64Array;
  private readonly sumMagnitude = new Float64Array(bands);
  private readonly persistentMagnitude = new Float64Array(bands);

  constructor(private readonly size: number, private readonly grid: BandGrid) {
    this.power = new Float64Array(grid.at.length);
    this.estimatedRemoval = new Float32Array(grid.at.length);
    this.magnitude = new Float64Array(grid.at.length);
    this.shortBed = new Float64Array(grid.at.length);
    this.longBed = new Float64Array(grid.at.length);
    const length = grid.at.length;
    this.phase = new Float32Array(length);
    this.persistence = new Float32Array(length);
    this.previousReal = new Float64Array(length);
    this.previousImag = new Float64Array(length);
    this.previousAdvanceReal = new Float64Array(length);
    this.previousAdvanceImag = new Float64Array(length);
    this.previousMagnitude = new Float64Array(length);
    this.previousAdvanceMagnitude = new Float64Array(length);
  }

  observe(k:number, real:number, imag:number) {
    const power = real*real + imag*imag;
    this.power[k] = power;
    const mag = Math.sqrt(power) / this.size;
    this.magnitude[k] = mag;
    const r = real / this.size, i = imag / this.size;
    const ar = r*this.previousReal[k] + i*this.previousImag[k];
    const ai = i*this.previousReal[k] - r*this.previousImag[k];
    const advanceMagnitude = mag*this.previousMagnitude[k];
    const dot = ar*this.previousAdvanceReal[k] + ai*this.previousAdvanceImag[k];
    const correlation = Math.max(-1,Math.min(1,dot / (advanceMagnitude*this.previousAdvanceMagnitude[k]+1e-20)));
    this.phase[k] = correlation;
    this.persistence[k] = Math.min(1,this.previousMagnitude[k]/(.000012+mag))*(.5+.5*correlation);
    this.previousReal[k] = r;
    this.previousImag[k] = i;
    this.previousAdvanceReal[k] = ar;
    this.previousAdvanceImag[k] = ai;
    this.previousMagnitude[k] = mag;
    this.previousAdvanceMagnitude[k] = advanceMagnitude;
  }

  predict(reduction: Float32Array) {
    this.bandRms.fill(0);
    this.sumMagnitude.fill(0);
    this.persistentMagnitude.fill(0);
    const {at,inverseCounts,lower,fraction} = this.grid;
    for (let k=0;k<this.power.length;k++) {
      const b = at[k];
      if (b < 0) continue;
      this.bandRms[b] += this.power[k];
      this.sumMagnitude[b] += this.magnitude[k];
      this.persistentMagnitude[b] += this.magnitude[k]*this.persistence[k];
    }
    let sum = 0;
    for (let b=0;b<bands;b++) {
      this.bandRms[b] = Math.sqrt(this.bandRms[b]*inverseCounts[b])/this.size;
      sum += this.bandRms[b];
    }
    const norm = 3/(.00001+sum/bands);
    for (let b=0;b<bands;b++) {
      const x=this.bandRms[b], old=this.previousRms[b];
      this.features[b]=Math.log1p(1700*x);
      this.features[bands+b]=Math.log1p(norm*x);
      this.features[2*bands+b]=Math.min(4,Math.log1p(x/(.00003+old)));
      this.features[3*bands+b]=this.persistentMagnitude[b]/(this.sumMagnitude[b]+1e-8);
      this.previousRms[b]=old+(x>old ? .10 : .36)*(x-old);
    }
    this.net.predict(this.features);
    this.impact.predict(this.features);
    const logits=this.net.output;
    // A softmax partitions every band among the nine targets and a background.
    for (let b=0;b<bands;b++) {
      const bed=logits[groups*bands+b]+trained.backgroundLogitOffset;
      let maximum=bed;
      for (let g=0;g<groups;g++) maximum=Math.max(maximum,logits[g*bands+b]);
      let total=Math.exp(bed-maximum), impact=0, other=0, otherRemoval=0;
      for (let g=0;g<groups;g++) {
        const share=Math.exp(logits[g*bands+b]-maximum);
        total+=share;
        if (g<3) impact+=share;
        else {
          other+=share;
          otherRemoval+=reduction[g]*share;
        }
      }
      this.otherRemoval[b]=otherRemoval/total;
      this.bandImpact[b]=impact/total;
      this.nonImpact[b]=other/total;
    }
    for (let k=0;k<lower.length;k++) {
      const lo=lower[k];
      if (lo<0) { this.estimatedRemoval[k]=0; continue; }
      const hi=Math.min(bands-1,lo+1), f=fraction[k];
      const otherCut=this.otherRemoval[lo]+f*(this.otherRemoval[hi]-this.otherRemoval[lo]);
      const group=this.bandImpact[lo]+f*(this.bandImpact[hi]-this.bandImpact[lo]);
      const nonImpact=this.nonImpact[lo]+f*(this.nonImpact[hi]-this.nonImpact[lo]);
      const veto=trained.nonImpactVeto*Math.log1p(nonImpact/(.025+group));
      const assigned=this.impactEstimate(k,lo,hi,f,this.impact.output,veto,reduction);
      // The impact network now also estimates each of its three sources. The
      // six remaining selectable groups share the complementary signal with the bed.
      this.estimatedRemoval[k]=Math.max(0,Math.min(1,
        assigned*this.conditionalImpactRemoval + (1-assigned)*otherCut/(1-group+1e-12)));
    }
  }

  private impactEstimate(k:number, lo:number, hi:number, f:number, coefficients:Float32Array, veto:number, reduction:Float32Array) {
    const mag=this.magnitude[k], short=this.shortBed[k], long=this.longBed[k];
    const neighbors=(this.magnitude[Math.max(0,k-1)]+this.magnitude[Math.min(k+1,this.magnitude.length-1)])*.5;
    const streak=Math.min(4,Math.log1p(mag/(.000012+short)))-Math.LN2;
    const rise=Math.min(4,Math.log1p(mag/(.000012+long)))-Math.LN2;
    const focus=Math.min(4,Math.log1p(mag/(.000012+neighbors)))-Math.LN2;
    this.shortBed[k]+= (mag>short ? .13 : .38)*(mag-short);
    this.longBed[k]+= (mag>long ? .029 : .24)*(mag-long);
    const shot=coefficients[lo]+f*(coefficients[hi]-coefficients[lo]);
    const boom=coefficients[bands+lo]+f*(coefficients[bands+hi]-coefficients[bands+lo]);
    const fragment=coefficients[2*bands+lo]+f*(coefficients[2*bands+hi]-coefficients[2*bands+lo]);
    const maximum=Math.max(shot,boom,fragment);
    const a=Math.exp(shot-maximum), b=Math.exp(boom-maximum), c=Math.exp(fragment-maximum);
    this.conditionalImpactRemoval=(a*reduction[0]+b*reduction[1]+c*reduction[2])/(a+b+c);
    let logit=maximum+Math.log(a+b+c)-trained.impactOffset-veto;
    const w1=coefficients[3*bands+lo]+f*(coefficients[3*bands+hi]-coefficients[3*bands+lo]);
    const w2=coefficients[4*bands+lo]+f*(coefficients[4*bands+hi]-coefficients[4*bands+lo]);
    const w3=coefficients[5*bands+lo]+f*(coefficients[5*bands+hi]-coefficients[5*bands+lo]);
    logit+=3*(Math.tanh(w1)*streak+Math.tanh(w2)*rise+Math.tanh(w3)*focus);
    const w4=coefficients[6*bands+lo]+f*(coefficients[6*bands+hi]-coefficients[6*bands+lo]);
    const w5=coefficients[7*bands+lo]+f*(coefficients[7*bands+hi]-coefficients[7*bands+lo]);
    logit+=3*(Math.tanh(w4)*this.phase[k]+Math.tanh(w5)*this.persistence[k]);
    return 1/(1+Math.exp(-Math.max(-30,Math.min(30,trained.impactTemperature*logit))));
  }
}

/** Fill removal fractions in [0,1] for optional exemplar matching using |FFT|/N. */
export type ComponentResidualMask = (magnitude: Float32Array, removal: Float32Array) => void;

type ExactEstimates = Pick<RepeatedSoundMatcher, 'push' | 'estimate' | 'finished'>;
type TimedEstimates = ExactEstimates & {readonly position: number; readonly hasMatch: boolean};

class MaskFrame {
  first = 0;
  active = false;
  readonly exactL: Float32Array;
  readonly exactR: Float32Array;
  readonly gainL: Float64Array;
  readonly gainR: Float64Array;
  constructor(n: number) {
    this.exactL = new Float32Array(n);
    this.exactR = new Float32Array(n);
    this.gainL = new Float64Array(n / 2 + 1);
    this.gainR = new Float64Array(n / 2 + 1);
  }
}

/** Reconcile the last two overlap-add frames if a signed estimate changed
 * after those frames' causal gain decisions. Works on the pending output only. */
class PendingCorrection {
  readonly frames: MaskFrame[];
  private next = 0;
  left = new Float64Array(128);
  right = new Float64Array(128);
  constructor(readonly source: TimedEstimates, n: number) {
    this.frames = [new MaskFrame(n), new MaskFrame(n)];
  }

  snapshot(n: number) {
    const frame = this.frames[this.next];
    this.next = 1 - this.next;
    frame.first = this.source.position - n;
    frame.active = false;
    return frame;
  }

  prepare(count: number, fft: ComponentFFT, window: Float64Array) {
    if (this.left.length < count) {
      this.left = new Float64Array(count); this.right = new Float64Array(count);
    }
    this.left.fill(0, 0, count); this.right.fill(0, 0, count);
    if (!this.source.hasMatch) return;
    const {real, imag} = fft, n = window.length, wrap = n - 1, clock = this.source.position;
    for (const frame of this.frames) {
      const offset = clock - n - frame.first;
      const start = Math.max(0, offset), end = Math.min(n, offset + count);
      if (!frame.active || end <= start) continue;
      let changed = false;
      for (let i = 0; i < n; ++i) {
        const age = clock - frame.first - i;
        const l = this.source.estimate(age, false) - frame.exactL[i];
        const r = this.source.estimate(age, true) - frame.exactR[i];
        real[i] = l * window[i]; imag[i] = r * window[i];
        if (l || r) changed = true;
      }
      if (!changed) continue;
      fft.run(false);
      for (let k = 0; k <= n / 2; ++k) {
        const j = (n-k)&wrap, l = frame.gainL[k], r = frame.gainR[k];
        const lr=(real[k]+real[j])*.5, li=(imag[k]-imag[j])*.5;
        const rr=(imag[k]+imag[j])*.5, ri=(real[j]-real[k])*.5;
        real[k]=l*lr-r*ri; imag[k]=l*li+r*rr;
        real[j]=l*lr+r*ri; imag[j]=-l*li+r*rr;
      }
      fft.run(true);
      for(let i=start;i<end;++i) {
        this.left[i-offset]+=real[i]*window[i]/n;
        this.right[i-offset]+=imag[i]*window[i]/n;
      }
    }
  }
}

export class ComponentSeparator {
  readonly latencySamples: number;
  readonly fftSize: number;
  private readonly fft: ComponentFFT;
  private readonly window: Float64Array;
  private readonly dryL: Float32Array;
  private readonly dryR: Float32Array;
  private readonly removeL: Float64Array;
  private readonly removeR: Float64Array;
  private readonly left: ChannelEstimate;
  private readonly right: ChannelEstimate;
  private readonly reductions = new Float32Array(groups);
  private readonly jointMagnitude: Float32Array;
  private readonly extra: Float32Array;
  private residual?: ComponentResidualMask;
  private exact?: ExactEstimates;
  private pending?: PendingCorrection;
  private cursor = 0;

  constructor(readonly sampleRate: number) {
    const n = componentLatencySamples(sampleRate);
    this.latencySamples = this.fftSize = n;
    this.fft = new ComponentFFT(n);
    this.window = Float64Array.from({length:n},(_,i)=>Math.sin(Math.PI*(i+.5)/n));
    this.dryL = new Float32Array(n); this.dryR = new Float32Array(n);
    this.removeL = new Float64Array(n); this.removeR = new Float64Array(n);
    const grid = new BandGrid(sampleRate,n);
    this.left = new ChannelEstimate(n,grid); this.right = new ChannelEstimate(n,grid);
    this.jointMagnitude = new Float32Array(n/2+1); this.extra = new Float32Array(n/2+1);
  }

  /** Replaces the entire selection. Omitted classes retain unity gain. */
  setLevels(levels: Partial<Record<ComponentId,number>>) {
    for (const id of COMPONENT_IDS) {
      const gain = levels[id] ?? 1;
      if (!Number.isFinite(gain) || gain < 0 || gain > 1) throw new RangeError('Component level outside [0,1]');
    }
    for (let i = 0; i < groups; i++) this.reductions[i] = 1 - (levels[COMPONENT_IDS[i]] ?? 1);
  }

  setResidualMask(callback?: ComponentResidualMask) { this.residual = callback; }

  setRepeatedSounds(entries: {sound: ExactSound; amount: number}[]) {
    this.pending = undefined;
    if (this.exact instanceof RepeatedSoundMatcher) this.exact.configure(entries);
    else this.exact = entries.length ? new RepeatedSoundMatcher(entries,this.sampleRate,this.fftSize) : undefined;
  }

  setStreamedEstimates(source?: TimedEstimates) {
    this.exact = source;
    this.pending = source && new PendingCorrection(source, this.fftSize);
  }

  private analyse() {
    const n = this.fftSize, wrap = n-1;
    const {real,imag} = this.fft;
    const frame = this.pending?.snapshot(n);
    for (let i=0;i<n;i++) {
      const p = (this.cursor+i)&wrap;
      // Estimate the ordinary masks on the remaining mixture. The registered
      // waveform itself is subtracted at emission, with the full existing delay.
      const eL=this.exact?.estimate(n-i,false) ?? 0, eR=this.exact?.estimate(n-i,true) ?? 0;
      if (frame) { frame.exactL[i] = eL; frame.exactR[i] = eR; }
      const l=this.dryL[p] - eL, r=this.dryR[p] - eR;
      real[i] = l*this.window[i];
      imag[i] = r*this.window[i];
    }
    this.fft.run(false);
    for (let k=0;k<=n/2;k++) {
      const j=(n-k)&wrap;
      const lr=(real[k]+real[j])*.5, li=(imag[k]-imag[j])*.5;
      const rr=(imag[k]+imag[j])*.5, ri=(real[j]-real[k])*.5;
      this.left.observe(k,lr,li);
      this.right.observe(k,rr,ri);
      if (this.residual) this.jointMagnitude[k]=Math.sqrt((this.left.power[k]+this.right.power[k])*.5)/n;
    }
    this.left.predict(this.reductions);
    this.right.predict(this.reductions);
    this.extra.fill(0);
    this.residual?.(this.jointMagnitude,this.extra);
    for (let k=0;k<=n/2;k++) {
      const j=(n-k)&wrap;
      const extra=Number.isFinite(this.extra[k]) ? Math.min(1,Math.max(0,this.extra[k])) : 0;
      const ml=this.left.estimatedRemoval[k]+(1-this.left.estimatedRemoval[k])*extra;
      const mr=this.right.estimatedRemoval[k]+(1-this.right.estimatedRemoval[k])*extra;
      if (frame) {
        frame.gainL[k] = ml; frame.gainR[k] = mr;
        if (ml || mr) frame.active = true;
      }
      const lr=(real[k]+real[j])*.5, li=(imag[k]-imag[j])*.5;
      const rr=(imag[k]+imag[j])*.5, ri=(real[j]-real[k])*.5;
      real[k]=ml*lr-mr*ri; imag[k]=ml*li+mr*rr;
      real[j]=ml*lr+mr*ri; imag[j]=-ml*li+mr*rr;
    }
    this.fft.run(true);
    for (let i=0;i<n;i++) {
      const p=(this.cursor+i)&wrap, scale=this.window[i]/n;
      this.removeL[p]+=real[i]*scale;
      this.removeR[p]+=imag[i]*scale;
    }
  }

  /** Unity dry path and signed, overlap-added component subtraction are delay-aligned. */
  process(left: Float32Array, right: Float32Array, outLeft: Float32Array, outRight: Float32Array) {
    if (left.length!==right.length || left.length!==outLeft.length || left.length!==outRight.length) throw new RangeError('Stereo lengths differ');
    const wrap=this.fftSize-1, hopMask=this.fftSize/2-1;
    this.pending?.prepare(left.length, this.fft, this.window);
    for (let i=0;i<left.length;i++) {
      const p=this.cursor, l=left[i], r=right[i];
      outLeft[i]=this.dryL[p]-this.removeL[p];
      outRight[i]=this.dryR[p]-this.removeR[p];
      if (this.pending) {
        outLeft[i] += this.pending.left[i]; outRight[i] += this.pending.right[i];
      }
      if (this.exact) {
        outLeft[i]-=this.exact.estimate(this.fftSize,false);
        outRight[i]-=this.exact.estimate(this.fftSize,true);
        this.exact.push(l,r);
        if(this.exact.finished) this.exact=undefined;
      }
      this.dryL[p]=l; this.dryR[p]=r;
      this.removeL[p]=0; this.removeR[p]=0;
      this.cursor=(p+1)&wrap;
      if ((this.cursor&hopMask)===0) this.analyse();
    }
  }
}
