declare const currentTime: number;
declare const sampleRate: number;
declare class AudioWorkletProcessor { readonly port: MessagePort; }
declare function registerProcessor(name:string, type:typeof AudioWorkletProcessor): void;

// A mono analysis input is downmixed by Web Audio. The stereo playback stays on its own branch.
class Tap extends AudioWorkletProcessor {
  private size = Math.max(128, Math.round(sampleRate / 100));
  private buffer = new Float32Array(this.size);
  private count = 0;
  private start = 0;
  process(inputs: Float32Array[][]) {
    const frames = inputs[0]?.[0];
    if (!frames) return true;
    let offset = 0;
    while (offset < frames.length) {
      if (this.count === 0) this.start = currentTime * 1000 + offset * 1000 / sampleRate;
      const n = Math.min(frames.length - offset, this.buffer.length - this.count);
      this.buffer.set(frames.subarray(offset,offset+n), this.count);
      this.count += n;
      offset += n;
      if (this.count === this.buffer.length) {
        this.port.postMessage({samples:this.buffer,tMs:this.start},[this.buffer.buffer]);
        this.buffer = new Float32Array(this.size);
        this.count = 0;
      }
    }
    return true;
  }
}
registerProcessor('tap', Tap);

