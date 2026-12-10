import { normalizeSelection, type ExtraSelection } from './selection';

/** Optional AudioSet selections share a single gain stage and one classifier invocation per hop. */
export class ExtraSoundPlayback {
  readonly node: GainNode;
  private selection: ExtraSelection = normalizeSelection(undefined);
  private indices = new Set<number>();
  private activeUntil = 0;
  private held = false;

  constructor(private readonly ctx: AudioContext, destination: AudioNode) {
    this.node = ctx.createGain();
    this.node.connect(destination);
  }

  configure(value: unknown) {
    this.selection = normalizeSelection(value);
    this.indices = new Set(this.selection.indices);
    this.activeUntil = 0;
    this.schedule();
  }

  onDetection(data: { tEndMs: number; extraHits?: number[] }) {
    if (!this.indices.size || !data.extraHits?.some(index => this.indices.has(index))) return;
    // Schedule against the audio clock. A delayed worker result cannot extend an expired match.
    const until = data.tEndMs / 1000 + 0.24;
    if (!Number.isFinite(until) || until <= this.ctx.currentTime || until <= this.activeUntil) return;
    this.activeUntil = until;
    if (!this.held) this.schedule();
  }

  compare(held: boolean) {
    if (this.held === held) return;
    this.held = held;
    this.schedule();
  }

  private schedule() {
    const time = this.ctx.currentTime;
    const gain = this.node.gain;
    gain.cancelAndHoldAtTime(time);
    if (this.held || this.activeUntil <= time) {
      gain.linearRampToValueAtTime(1, time + 0.008);
      return;
    }
    gain.linearRampToValueAtTime(this.selection.level, Math.min(time + 0.008, this.activeUntil));
    gain.setValueAtTime(this.selection.level, this.activeUntil);
    gain.linearRampToValueAtTime(1, this.activeUntil + 0.12);
  }

  close() {
    this.node.disconnect();
  }
}
