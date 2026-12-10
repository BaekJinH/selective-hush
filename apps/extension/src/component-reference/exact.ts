import { MAX_EXACT_SAMPLES, hasExactSignature, type ExactSound } from '../../../../packages/engine/src/repeated-sound';

/** Only called when the user selects storage of a local waveform. */
export function encodeExactSound(samples: Float32Array): ExactSound {
  if (samples.length > MAX_EXACT_SAMPLES || samples.length < 256) throw Error('exactLength');
  let peak = 0;
  for (const x of samples) peak = Math.max(peak,Math.abs(x));
  if (!Number.isFinite(peak) || peak < .00001) throw Error('silent');
  let start = 0;
  while (start < samples.length && Math.abs(samples[start]) < .003*peak) ++start;
  const count = samples.length - start;
  if (count < 256) throw Error('exactLength');
  const bytes = new Uint8Array(count*2), view = new DataView(bytes.buffer);
  for (let i=0; i<count; i++) view.setInt16(2*i,Math.round(samples[start+i]/peak*32767),true);
  let binary='';
  for (let i=0; i<bytes.length; i+=4096) binary+=String.fromCharCode(...bytes.subarray(i,i+4096));
  const sound={samples:count,pcm16:btoa(binary)};
  if(!hasExactSignature(sound)) throw Error('exactIndistinct');
  return sound;
}
