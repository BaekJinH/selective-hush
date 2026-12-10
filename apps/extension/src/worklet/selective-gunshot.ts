import { SelectiveGunshot } from '../../../../packages/engine/src/selective-gunshot';

declare const sampleRate: number;
declare class AudioWorkletProcessor { readonly port: MessagePort; }
declare function registerProcessor(name:string, type:typeof AudioWorkletProcessor): void;

class SelectiveProcessor extends AudioWorkletProcessor {
  private readonly processor = new SelectiveGunshot(sampleRate);
  private silence = new Float32Array(128);
  private readonly dryLeft = new Float32Array(this.processor.latencySamples);
  private readonly dryRight = new Float32Array(this.processor.latencySamples);
  private cursor = 0;
  private metro = 0;
  private differencePower = 0;
  private inputPower = 0;
  private peakShare = 0;
  constructor() {
    super();
    this.port.onmessage = ({data}) => {
      if (data.type === 'arm') this.processor.setArmed(data.armed === true);
      if (data.type === 'gain' && Number.isFinite(data.gain)) this.processor.setTargetGain(data.gain);
    };
    this.port.postMessage({type:'ready', latencySamples:this.processor.latencySamples});
  }
  process(inputs: Float32Array[][], outputs: Float32Array[][]) {
    const [left, right] = outputs[0];
    if (!left || !right) return true;
    if (this.silence.length !== left.length) this.silence = new Float32Array(left.length);
    const inputLeft = inputs[0]?.[0] ?? this.silence;
    const inputRight = inputs[0]?.[1] ?? inputLeft;
    this.processor.process(inputLeft, inputRight, left, right);
    this.peakShare = Math.max(this.processor.estimatedTargetShare, this.peakShare);
    // Compare output against the original at the same sample index. Silence,
    // model confidence and unchanged dry audio cannot create applied events.
    for (let i=0; i<left.length; i++) {
      const a = this.dryLeft[this.cursor], b = this.dryRight[this.cursor];
      this.dryLeft[this.cursor] = inputLeft[i];
      this.dryRight[this.cursor] = inputRight[i];
      this.inputPower += a*a + b*b;
      this.differencePower += (left[i]-a)**2 + (right[i]-b)**2;
      if (++this.cursor === this.dryLeft.length) this.cursor = 0;
    }
    this.metro += left.length;
    if (this.metro >= sampleRate / 12) {
      this.port.postMessage({type:'meter', share:this.peakShare,
        differenceRms:Math.sqrt(this.differencePower/(2*this.metro)), dryRms:Math.sqrt(this.inputPower/(2*this.metro))});
      this.metro = this.differencePower = this.inputPower = this.peakShare = 0;
    }
    return true;
  }
}
registerProcessor('selective-gunshot', SelectiveProcessor);
