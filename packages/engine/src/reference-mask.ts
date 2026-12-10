import { validExactSound, type ExactSound } from './repeated-sound';

/** Frequencies in the spectral profile are k * 48000 / 512 Hz. */
export const REFERENCE_BINS = 257;
export const MAX_REFERENCES = 8;

export interface SoundReference {
  id: string;
  name: string;
  level: number;
  enabled: boolean;
  spectra: number[][];
  exact?: ExactSound;
}

export function readReferences(value: unknown): SoundReference[] {
  if (!Array.isArray(value)) return [];
  const seen = new Set<string>();
  const result: SoundReference[] = [];
  for (const item of value) {
    if (!item || typeof item.id !== 'string' || !item.id || item.id.length > 64 || seen.has(item.id) ||
        typeof item.name !== 'string' || !item.name.trim() || !Array.isArray(item.spectra) ||
        !item.spectra.length || item.spectra.length > 4 || !item.spectra.every(validSpectrum)) continue;
    seen.add(item.id);
    if (item.exact !== undefined && !validExactSound(item.exact)) continue;
    result.push({id:item.id, name:item.name.trim().slice(0,64), spectra:item.spectra,
      ...(item.exact ? {exact:item.exact} : {}),
      level: Number.isFinite(item.level) ? Math.max(0, Math.min(1, item.level)) : 1,
      enabled: item.enabled === true});
    if (result.length === MAX_REFERENCES) break;
  }
  return result;
}

function validSpectrum(s: unknown): s is number[] {
  return Array.isArray(s) && s.length === REFERENCE_BINS &&
    s.every(n => Number.isInteger(n) && n >= 0 && n <= 255) && s.some(n => n >= 64);
}

class SpectrumFit {
  readonly bins: number[] = [];
  readonly weights: number[] = [];
  private readonly neighbors: number[] = [];
  private readonly anchors: number[];
  private readonly ratios: Float64Array;
  private readonly power: number;
  amplitude = 0;
  confidence = 0;

  constructor(source: number[], rate: number, size: number) {
    const n = size / 2 + 1;
    const values = new Float64Array(n);
    let power = 0;
    for (let k = 1; k < n; k++) {
      const offset = k * rate / size * 512 / 48000;
      if (offset > source.length - 1) break;
      const lo = Math.floor(offset), fraction = offset - lo;
      const w = ((1 - fraction) * source[lo] + fraction * source[Math.min(lo + 1, source.length - 1)]) / 255;
      if (w < 0.025) continue;
      values[k] = w;
      this.bins.push(k);
      this.weights.push(w);
      power += w * w;
    }
    this.power = power;
    // Include adjacent low-template bins when assessing spectral shape. An
    // unrelated broad signal can also energize the exact bins of a narrow tone.
    for (let k = 1; k < n; k++) {
      if (values[k] || values[k-1] || values[k+1] || values[k-2] || values[k+2]) this.neighbors.push(k);
    }
    this.anchors = this.weights.map((_,i) => i).sort((a,b) => this.weights[b] - this.weights[a])
      .filter(i => this.weights[i] >= 0.15).slice(0,16);
    this.ratios = new Float64Array(this.anchors.length);
  }

  fit(magnitude: Float32Array): number {
    if (!this.anchors.length) return 0;
    let localPower = 0, dot = 0;
    for (const bin of this.neighbors) localPower += magnitude[bin] ** 2;
    if (localPower <= 1e-15) return 0;
    for (let i = 0; i < this.bins.length; i++) dot += magnitude[this.bins[i]] * this.weights[i];
    const cosine = dot / Math.sqrt(this.power * localPower);
    this.confidence = Math.max(0, Math.min(1, (cosine - 0.68) / 0.27));
    if (!this.confidence) return 0;
    for (let j = 0; j < this.anchors.length; j++) {
      const i = this.anchors[j];
      this.ratios[j] = magnitude[this.bins[i]] / this.weights[i];
    }
    this.ratios.sort();
    // A single overlapping musical peak should not set the entire example's gain.
    this.amplitude = Math.min(dot / this.power, this.ratios[Math.floor(0.35 * (this.ratios.length - 1))]) * 1.025;
    return this.power * this.amplitude ** 2 * this.confidence;
  }

  remove(magnitude: Float32Array, removal: Float32Array, amount: number) {
    for (let i = 0; i < this.bins.length; i++) {
      const bin = this.bins[i];
      const ratio = this.amplitude * this.weights[i] / Math.max(1e-9, magnitude[bin]);
      removal[bin] = Math.max(removal[bin], amount * this.confidence * Math.min(1, ratio * ratio));
    }
  }
}

/** Configure on state changes. The renderer supplies a zeroed removal array for each shared STFT hop. */
export function configureReferences(value: unknown, rate: number, size: number):
  ((magnitude: Float32Array, removal: Float32Array) => void) | undefined {
  const active = readReferences(value).filter(r => !r.exact && r.enabled && r.level < 1).map(r => ({
    amount: 1 - r.level, templates: r.spectra.map(s => new SpectrumFit(s, rate, size)),
  }));
  if (!active.length) return undefined;
  return (magnitude, removal) => {
    for (const entry of active) {
      let best: SpectrumFit | undefined, bestScore = 0;
      for (const template of entry.templates) {
        const score = template.fit(magnitude);
        if (score > bestScore) { bestScore = score; best = template; }
      }
      best?.remove(magnitude, removal, entry.amount);
    }
  };
}
