import { readReferences } from '../../../../packages/engine/src/reference-mask';
import type { ExactSound } from '../../../../packages/engine/src/repeated-sound';

export type Registrations = {sound: ExactSound; amount: number}[];
// The render thread remains sample-synchronous for up to four active distinct
// registrations. Larger searches use the bounded worker at the same dry delay.
export const MAX_SYNC_EXACT_REFERENCES = 4;

export function exactRegistrations(value: unknown): Registrations {
  const unique = new Map<string, Registrations[number]>();
  for (const r of readReferences(value)) {
    if (!r.enabled || !r.exact || r.level >= 1) continue;
    const entry = {sound: r.exact, amount: 1 - r.level};
    const old = unique.get(r.exact.pcm16);
    if (!old || entry.amount > old.amount) unique.set(r.exact.pcm16, entry);
  }
  return [...unique.values()];
}

export interface Block {
  start: number;
  frames: number;
  pcm: ArrayBuffer;
}
export interface Reply extends Block {
  first: number;
  last: number;
  estimate?: ArrayBuffer;
}
export const exactWorkerMetrics = () => ({
  submittedBlocks: 0, skippedBlocks: 0, missingAtPlayback: 0, appliedFrames: 0,
  observedLateMatchFrames: 0, lateUnclassifiedFrames: 0, highWater: 0, errors: 0,
});

/** Only the private port for the current reference selection can supply this cache. */
export class StreamedEstimates {
  readonly finished = false;
  readonly metrics = exactWorkerMetrics();
  private readonly tags: Float64Array;
  private readonly left: Float32Array;
  private readonly right: Float32Array;
  private readonly emitted: Float64Array;
  private readonly lateMatches: Float64Array;
  private readonly wrap: number;
  private time = 0;
  private lastMatch = -1e12;
  private inFlight = 0;
  private readonly pool: ArrayBuffer[] = [];
  private retired = false;
  get position() { return this.time; }
  get hasMatch() { return this.time - this.lastMatch <= 3 * this.delay; }

  constructor(private readonly port: MessagePort, private readonly delay: number) {
    const capacity = 2 ** Math.ceil(Math.log2(Math.max(8192, delay * 16)));
    this.tags = new Float64Array(capacity).fill(-1);
    this.emitted = new Float64Array(capacity).fill(-1);
    this.lateMatches = new Float64Array(capacity).fill(-1);
    this.left = new Float32Array(capacity);
    this.right = new Float32Array(capacity);
    this.wrap = capacity - 1;
    port.onmessage = e => this.accept(e.data);
    port.onmessageerror = () => { ++this.metrics.errors; this.close(); };
  }

  close() {
    this.retired = true;
    this.port.close();
    this.pool.length = 0;
  }

  send(left: Float32Array, right: Float32Array) {
    if (this.retired || this.inFlight >= 4) { ++this.metrics.skippedBlocks; return; }
    const frames = left.length, bytes = frames * 8;
    const previous = this.pool.pop();
    const pcm = previous?.byteLength === bytes ? previous : new ArrayBuffer(bytes);
    new Float32Array(pcm, 0, frames).set(left);
    new Float32Array(pcm, frames * 4, frames).set(right);
    try {
      this.port.postMessage({start: this.time, frames, pcm} satisfies Block, [pcm]);
      ++this.metrics.submittedBlocks;
      this.metrics.highWater = Math.max(this.metrics.highWater, ++this.inFlight);
    } catch {
      ++this.metrics.errors;
      this.close();
    }
  }

  private accept(reply: Reply) {
    if (this.retired) return;
    this.inFlight--;
    this.pool.push(reply.pcm);
    const count = reply.last - reply.first;
    const values = reply.estimate && new Float32Array(reply.estimate);
    const earliest = this.time - this.delay;
    for (let i = 0; i < count; ++i) {
      const pos = reply.first + i, idx = pos & this.wrap;
      const l = values?.[i] ?? 0, r = values?.[i+count] ?? 0;
      if (pos < earliest) {
        if (pos < earliest - this.wrap) {
          // The outcome ring no longer retains this frame. No unique missed-match claim.
          if (l || r) ++this.metrics.lateUnclassifiedFrames;
        } else if ((l || r) && this.emitted[idx] !== pos && this.lateMatches[idx] !== pos) {
          ++this.metrics.observedLateMatchFrames;
          this.lateMatches[idx] = pos;
        }
        continue;
      }
      this.tags[idx] = pos; this.left[idx] = l; this.right[idx] = r;
      if (l || r) this.lastMatch = Math.max(this.lastMatch, pos);
    }
  }

  estimate(age: number, right: boolean) {
    const pos = this.time - age, idx = pos & this.wrap;
    return pos >= 0 && this.tags[idx] === pos ? (right ? this.right[idx] : this.left[idx]) : 0;
  }

  push() {
    const pos = this.time++ - this.delay;
    if (pos < 0) return;
    const idx = pos & this.wrap;
    if (this.tags[idx] !== pos) ++this.metrics.missingAtPlayback;
    else if (this.left[idx] || this.right[idx]) {
      ++this.metrics.appliedFrames;
      this.emitted[idx] = pos;
    }
  }
}
