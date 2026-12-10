import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest';
import { StreamedEstimates, type Block, type Reply } from '../src/component/exact-stream';
import { ComponentSeparator } from '../../../packages/engine/src/component-separator';
import { encodeExactSound } from '../src/component-reference/exact';

const frames = 128, delay = 512, sampleRate = 48000;

class Port<T> {
  readonly sent: T[] = [];
  closed = false;
  onmessage?: (event: {data: unknown}) => void;
  postMessage(message: T) { this.sent.push(message); }
  close() { this.closed = true; }
  deliver(value: unknown) { this.onmessage?.({data: value}); }
  asPort() { return this as unknown as MessagePort; }
}

interface RenderNode {
  port: Port<unknown>;
  process(inputs: Float32Array[][], outputs: Float32Array[][]): boolean;
}
let Worklet: new (options: AudioWorkletNodeOptions) => RenderNode;
let attachWorker: typeof import('../src/component/exact-worker').attachExactWorker;
beforeAll(async () => {
  vi.stubGlobal('sampleRate', sampleRate);
  vi.stubGlobal('AudioWorkletProcessor', class { port = new Port(); });
  vi.stubGlobal('registerProcessor', (_: string, type: typeof Worklet) => { Worklet = type; });
  vi.stubGlobal('onmessage', null);
  await import('../src/component/worklet');
  ({attachExactWorker: attachWorker} = await import('../src/component/exact-worker'));
});
afterAll(() => vi.unstubAllGlobals());

const silence = new Float32Array(frames);
function render(node: RenderNode, l = silence, r = silence) {
  const correction = [new Float32Array(frames), new Float32Array(frames)];
  node.process([[l, r]], [correction]);
  return correction;
}
function reply(block: Block, valueAt: (pos: number) => number): Reply {
  const last = block.start + block.frames, first = Math.max(0, last - delay), count = last - first;
  const estimate = Float32Array.from({length: 2 * count}, (_, i) => valueAt(first + i % count));
  return {...block, first, last, estimate: estimate.buffer};
}
function reference(seed: number) {
  let state = seed;
  const samples = Float32Array.from({length: 2048}, () => {
    state = (Math.imul(1664525, state) + 1013904223) >>> 0;
    return state / 2 ** 31 - 1;
  });
  return {samples, sound: encodeExactSound(samples)};
}
const sounds = [1771, 98004, 7577, 45512, 60591].map(reference);
const registrations = sounds.map(({sound}) => ({sound, amount: 1}));
const references = sounds.map(({sound}, i) => ({
  id: String(i), name: String(i), level: 0, enabled: true, exact: sound,
  spectra: [Array.from({length: 257}, (_, k) => k === 25 ? 255 : 0)],
}));

describe('dedicated worker for multiple registered sounds', () => {
  it('renders four distinct exact registrations synchronously and waits for a worker with five', () => {
    function correction(count: number) {
      const node = new Worklet({processorOptions: {levels: {}, references: references.slice(0, count)}});
      const wave = sounds[0].samples;
      let power = 0;
      for (let t = 0; t < wave.length + 2048; t += frames) {
        const block = Float32Array.from({length: frames}, (_, i) => .25 * (wave[t + i - 512] ?? 0));
        const [left] = render(node, block, block);
        for (const sample of left) power += sample * sample;
      }
      return power;
    }
    expect(correction(4)).toBeGreaterThan(1);
    expect(correction(5)).toBe(0);
  });

  it('retires the old reply port and ignores stale attachment and failure after an edit', () => {
    const node = new Worklet({processorOptions: {levels: {}, references}});
    const old = new Port<Block>(), active = new Port<Block>(), stale = new Port<Block>();
    node.port.deliver({type: 'attachExact', revision: 0, port: old.asPort()});
    render(node);
    node.port.deliver({type: 'references', revision: 1, references, port: active.asPort()});
    expect(old.closed).toBe(true);
    node.port.deliver({type: 'attachExact', revision: 0, port: stale.asPort()});
    node.port.deliver({type: 'exactError', revision: 0});
    old.deliver(reply(old.sent[0], () => .75));
    for (let q = 0; q < 8; q++) {
      const out = render(node);
      // Two timely, overlapping replies describe the same input samples.
      if (q < 2) active.deliver(reply(active.sent[q], pos => pos < frames ? .25 : 0));
      const expected = q === delay / frames ? -.25 : 0;
      expect(out.every(channel => channel.every(v => v === expected))).toBe(true);
    }
    expect(active.closed).toBe(false);
    expect(stale.sent).toHaveLength(0);
  });

  it('passes expired frames through and counts overlapping late matches once', () => {
    const port = new Port<Block>(), source = new StreamedEstimates(port.asPort(), delay);
    for (let q = 0; q < 8; q++) {
      source.send(silence, silence);
      for (let i = 0; i < frames; i++) source.push();
    }
    expect(source.metrics).toMatchObject({highWater: 4, skippedBlocks: 4, missingAtPlayback: 512});
    for (const block of port.sent.slice(0, 2)) port.deliver(reply(block, pos => pos < frames ? .25 : 0));
    for (let i = 0; i < frames; i++) {
      expect(source.estimate(source.position - i, false)).toBe(0);
      expect(source.estimate(source.position - i, true)).toBe(0);
      expect(source.estimate(delay, false)).toBe(0);
      source.push();
    }
    expect(source.metrics).toMatchObject({appliedFrames: 0, observedLateMatchFrames: frames});
  });

  it('applies an overlapping ordinary filter once when signed evidence arrives mid-window', () => {
    const length = 8192;
    const target = Float32Array.from({length}, (_, i) => .2 * (sounds[0].samples[i - 2048] ?? 0));
    const input = target.map((sample, i) => sample + .08 * Math.sin(i * .091));
    function output(gain: number) {
      const engine = new ComponentSeparator(sampleRate), port = new Port<Block>();
      const source = new StreamedEstimates(port.asPort(), delay), result = new Float32Array(length);
      engine.setLevels({});
      if (gain < 1) engine.setResidualMask((_, cut) => { cut.fill(1 - gain); });
      engine.setStreamedEstimates(source);
      for (let t = 0; t < length; t += frames) {
        // The ordinary STFT has already seen samples when their signed estimate arrives.
        for (const req of port.sent.splice(0)) {
          port.deliver(reply(req, pos => pos < t - 384 ? target[pos] : 0));
        }
        const block = input.subarray(t, t + frames);
        source.send(block, block);
        engine.process(block, block, result.subarray(t, t + frames), new Float32Array(frames));
      }
      expect(source.metrics.appliedFrames).toBeGreaterThan(1000);
      return result;
    }
    const flat = output(1), half = output(.5);
    let peak = 0;
    for (let i = delay; i < length; i++) peak = Math.max(peak, Math.abs(half[i] - .5 * flat[i]));
    expect(peak).toBeLessThan(1e-7);
  });

  it('preserves the clean stereo bed and subtracts an on-time registered replay', () => {
    const node = new Worklet({processorOptions: {levels: {}, references}});
    const renderPort = new Port<Block>(), workerPort = new Port<Reply>();
    attachWorker(workerPort.asPort(), registrations, sampleRate, delay);
    node.port.deliver({type: 'attachExact', revision: 0, port: renderPort.asPort()});
    const onset = 2048, end = onset + sounds[0].samples.length, length = 8192;
    const bed = Float32Array.from({length}, (_, i) => .024 * Math.sin(i * .041));
    const left = new Float32Array(bed), right = bed.map(v => -.75 * v);
    for (let i = onset; i < end; i++) {
      left[i] += .32 * sounds[0].samples[i-onset];
      right[i] -= .20 * sounds[0].samples[i-onset];
    }
    let before = 0, after = 0, cleanPeak = 0;
    for (let t = 0; t < length; t += frames) {
      for (const request of renderPort.sent.splice(0)) workerPort.deliver(request);
      for (const result of workerPort.sent.splice(0)) renderPort.deliver(result);
      const out = render(node, left.subarray(t, t + frames), right.subarray(t, t + frames));
      for (let i = 0; i < frames; i++) {
        const pos = t + i - delay;
        if (pos < onset || pos >= end) {
          cleanPeak = Math.max(cleanPeak, Math.abs(out[0][i]), Math.abs(out[1][i]));
        } else {
          const l = left[pos] - bed[pos], r = right[pos] + .75 * bed[pos];
          before += l*l + r*r;
          after += (l + out[0][i])**2 + (r + out[1][i])**2;
        }
      }
    }
    expect(before).toBeGreaterThan(1);
    expect(cleanPeak).toBe(0);
    expect(after / before).toBeLessThan(.001);
  });
});
