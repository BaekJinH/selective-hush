import { ComponentSeparator } from '../../../../packages/engine/src/component-separator';
import { configureReferences } from '../../../../packages/engine/src/reference-mask';
import { MAX_SYNC_EXACT_REFERENCES, exactRegistrations, StreamedEstimates } from './exact-stream';
import { levelsFromStorage } from './state';

declare const sampleRate: number;
declare class AudioWorkletProcessor { readonly port: MessagePort; }
declare function registerProcessor(name: string, type: typeof AudioWorkletProcessor): void;

class ComponentWorklet extends AudioWorkletProcessor {
  private readonly model = new ComponentSeparator(sampleRate);
  private readonly dryL = new Float32Array(this.model.latencySamples);
  private readonly dryR = new Float32Array(this.model.latencySamples);
  private cursor = 0;
  private silence = new Float32Array(128);
  private outputPower = 0;
  private deltaPower = 0;
  private frames = 0;
  private streamed?: StreamedEstimates;
  private revision = 0;

  constructor(options?: AudioWorkletNodeOptions) {
    super();
    const initial = options?.processorOptions ?? {};
    this.model.setLevels(levelsFromStorage(initial.levels));
    this.references(initial.references);
    this.port.onmessage = ({data}) => {
      if (data?.type === 'levels') this.model.setLevels(levelsFromStorage(data.levels));
      if (data?.type === 'references') {
        this.revision = data.revision;
        this.references(data.references);
        if (data.port) this.attach(data.port);
      }
      if (data?.type === 'attachExact' && data.revision === this.revision) this.attach(data.port);
      if (data?.type === 'exactError' && data.revision === this.revision && this.streamed) {
        ++this.streamed.metrics.errors;
        this.streamed.close();
      }
    };
    this.port.postMessage({type: 'ready', latencySamples: this.model.latencySamples});
  }

  private references(value: unknown) {
    this.streamed?.close();
    this.streamed = undefined;
    this.model.setResidualMask(configureReferences(value, sampleRate, this.model.fftSize));
    const entries = exactRegistrations(value);
    if (entries.length > MAX_SYNC_EXACT_REFERENCES) this.model.setStreamedEstimates();
    else this.model.setRepeatedSounds(entries);
  }

  private attach(port: MessagePort) {
    this.streamed?.close();
    this.streamed = new StreamedEstimates(port, this.model.latencySamples);
    this.model.setStreamedEstimates(this.streamed);
  }

  process(inputs: Float32Array[][], outputs: Float32Array[][]) {
    const [left, right] = outputs[0];
    if (!left || !right) return true;
    if (this.silence.length !== left.length) this.silence = new Float32Array(left.length);
    const inputL = inputs[0]?.[0] ?? this.silence;
    const inputR = inputs[0]?.[1] ?? inputL;
    this.streamed?.send(inputL, inputR);
    this.model.process(inputL, inputR, left, right);
    for (let i = 0; i < left.length; ++i) {
      const a = this.dryL[this.cursor], b = this.dryR[this.cursor];
      this.dryL[this.cursor] = inputL[i];
      this.dryR[this.cursor] = inputR[i];
      // The graph carries aligned dry audio continuously. Emit only the signed
      // correction, so a silent or failed processor leaves that dry path intact.
      left[i] -= a;
      right[i] -= b;
      this.outputPower += a * a + b * b;
      this.deltaPower += left[i] * left[i] + right[i] * right[i];
      if (++this.cursor === this.dryL.length) this.cursor = 0;
    }
    this.frames += left.length;
    if (this.frames >= sampleRate / 8) {
      this.port.postMessage({type: 'meter', dryRms: Math.sqrt(this.outputPower / (2 * this.frames)),
        differenceRms: Math.sqrt(this.deltaPower / (2 * this.frames)),
        revision: this.revision, exact: this.streamed?.metrics});
      this.frames = this.outputPower = this.deltaPower = 0;
    }
    return true;
  }
}
registerProcessor('hush-components', ComponentWorklet);
