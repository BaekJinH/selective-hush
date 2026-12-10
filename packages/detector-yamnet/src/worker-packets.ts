import { HOP_SAMPLES, SAMPLE_RATE, WINDOW_SAMPLES } from './index';

// End a packet at the first complete window, then at each subsequent hop.
// This preserves the classifier's sample sequence and avoids a transport wait
// between window completion and the next unrelated packet boundary.
const firstPacket = WINDOW_SAMPLES % HOP_SAMPLES || HOP_SAMPLES;
export class WorkerPackets {
  private buffer = new Float32Array(firstPacket);
  private filled = 0;
  private lastEndMs?: number;

  reset(): void {
    this.buffer = new Float32Array(firstPacket);
    this.filled = 0;
    this.lastEndMs = undefined;
  }

  push(frames: Float32Array, endMs: number, send: (packet:Float32Array, endMs:number) => boolean): void {
    const startMs = endMs - frames.length * 1000 / SAMPLE_RATE;
    if (this.lastEndMs !== undefined && Math.abs(startMs - this.lastEndMs) > 1) this.reset();
    this.lastEndMs = endMs;
    let offset = 0;
    while (offset < frames.length) {
      const count = Math.min(this.buffer.length - this.filled, frames.length - offset);
      this.buffer.set(frames.subarray(offset, offset + count), this.filled);
      this.filled += count;
      offset += count;
      if (this.filled === this.buffer.length) {
        const packetEndMs = endMs - (frames.length - offset) * 1000 / SAMPLE_RATE;
        const delivered = send(this.buffer, packetEndMs);
        // The worker resets its ring when it next sees the timestamp gap.
        this.buffer = new Float32Array(delivered ? HOP_SAMPLES : firstPacket);
        this.filled = 0;
      }
    }
  }
}
