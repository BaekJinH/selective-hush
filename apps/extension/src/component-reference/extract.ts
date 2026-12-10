import { ComponentFFT } from '../../../../packages/engine/src/component-fft';
import { REFERENCE_BINS } from '../../../../packages/engine/src/reference-mask';

const N = 512;
const hop = N / 2;
const maxFrames = 144;

function normalize(spectrum: Float64Array) {
  let power = 0;
  for (const v of spectrum) power += v * v;
  const norm = Math.sqrt(power) || 1;
  for (let k = 0; k < spectrum.length; k++) spectrum[k] /= norm;
}

function closest(frame: Float64Array, centers: Float64Array[]) {
  let best = 0, score = -1;
  for (let i = 0; i < centers.length; i++) {
    let dot = 0;
    for (let k = 1; k < frame.length; k++) dot += frame[k] * centers[i][k];
    if (dot > score) { score = dot; best = i; }
  }
  return {best, score};
}

/** The ordinary 48 kHz similarity profile stores normalized magnitudes. */
export function extractReference(left: Float32Array, right: Float32Array): number[][] {
  if (left.length !== right.length || !left.length || left.length > 48000 * 12) throw Error('length');
  const offsets: number[] = [], powers: number[] = [];
  let largest = 0, loudest = 0;
  for (let at = -hop; at < left.length; at += hop) {
    let energy = 0;
    for (let i = Math.max(0, at); i < Math.min(left.length, at + N); i++) {
      energy += left[i] ** 2 + right[i] ** 2;
    }
    if (energy > largest) { largest = energy; loudest = at; }
    powers.push(energy); offsets.push(at);
  }
  if (largest < 1e-11 || !Number.isFinite(largest)) throw Error('silent');
  const active = offsets.filter((_,i) => powers[i] >= largest * 0.003);
  const take = new Set([active[0], loudest]);
  const count = Math.min(active.length, maxFrames);
  for (let i = 0; i < count; i++) take.add(active[Math.round(i * (active.length - 1) / Math.max(1, count - 1))]);
  const spectra: Float64Array[] = [];
  const fft = new ComponentFFT(N);
  const taper = Float64Array.from({length:N}, (_,i) => Math.sin(Math.PI * (i + 0.5) / N));
  for (const at of take) {
    for (let j = 0; j < N; j++) {
      fft.real[j] = (left[at+j] ?? 0) * taper[j];
      fft.imag[j] = (right[at+j] ?? 0) * taper[j];
    }
    fft.run(false);
    const frame = new Float64Array(REFERENCE_BINS);
    for (let k = 1; k < frame.length; k++) {
      const mirror = (N-k) % N;
      // Packed stereo FFT. Summed channel power is proportional to the sum
      // of the conjugate-bin powers, even for anti-phase stereo examples.
      frame[k] = Math.hypot(fft.real[k], fft.imag[k], fft.real[mirror], fft.imag[mirror]);
    }
    normalize(frame); spectra.push(frame);
  }
  const centers = [spectra[1] ?? spectra[0]];
  while (centers.length < 4) {
    let worstScore = 1, farthest = spectra[0];
    for (const frame of spectra) {
      const {score} = closest(frame, centers);
      if (score < worstScore) { worstScore = score; farthest = frame; }
    }
    if (worstScore > 0.93) break;
    centers.push(farthest);
  }
  for (let step = 0; step < 5; step++) {
    const sums = centers.map(() => new Float64Array(REFERENCE_BINS));
    const counts = centers.map(() => 0);
    for (const frame of spectra) {
      const {best} = closest(frame, centers);
      counts[best]++;
      for (let k = 1; k < frame.length; k++) sums[best][k] += frame[k];
    }
    for (let i = 0; i < centers.length; i++) {
      if (counts[i]) { normalize(sums[i]); centers[i] = sums[i]; }
    }
  }
  return centers.map(c => {
    const peak = Math.max(...c);
    return Array.from(c, v => Math.round(255 * v / Math.max(peak, 1e-15)));
  });
}
