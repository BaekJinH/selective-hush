import { FastPeakReducer } from '../../../../packages/engine/src/fast-peak';

declare const sampleRate: number;
declare class AudioWorkletProcessor { readonly port: MessagePort; }
declare function registerProcessor(name: string, type: typeof AudioWorkletProcessor): void;

class PeakProcessor extends AudioWorkletProcessor {
  private readonly reducer = new FastPeakReducer(sampleRate);
  private silence = new Float32Array(128);
  private frames = 0;
  private minimumGain = 1;

  constructor(options?: AudioWorkletNodeOptions) {
    super();
    this.reducer.setCeiling(options?.processorOptions?.ceiling ?? 0.25);
    this.reducer.setMutePeaks(options?.processorOptions?.mute === true);
    this.port.onmessage = ({data}) => {
      if (data?.type === 'ceiling' && Number.isFinite(data.value)) {
        this.reducer.setCeiling(data.value);
        this.reducer.setMutePeaks(data.mute === true);
      }
    };
    this.port.postMessage({type:'ready', latencySamples:this.reducer.latencySamples});
  }

  process(inputs: Float32Array[][], outputs: Float32Array[][]): boolean {
    const [left, right] = outputs[0];
    if (!left || !right) return true;
    if (this.silence.length !== left.length) this.silence = new Float32Array(left.length);
    const inputLeft = inputs[0]?.[0] ?? this.silence;
    this.reducer.process(inputLeft, inputs[0]?.[1] ?? inputLeft, left, right);
    this.minimumGain = Math.min(this.minimumGain, this.reducer.minimumBlockGain);
    this.frames += left.length;
    if (this.frames >= sampleRate / 4) {
      this.port.postMessage({type:'meter', gain:this.minimumGain});
      this.minimumGain = 1;
      this.frames = 0;
    }
    return true;
  }
}

registerProcessor('hush-fast-peak', PeakProcessor);
