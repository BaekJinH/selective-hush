import { fastPeakLatencySamples } from '../../../../packages/engine/src/fast-peak';
import type { Settings, Status } from '../shared';

/** Keeps a delay-aligned native path running during startup and on processor failure. */
export class FastPeakPath {
  private readonly fallback: GainNode;
  private readonly fallbackMix: GainNode;
  private readonly wet: GainNode;
  private node?: AudioWorkletNode;
  private ceiling: number;
  private mute: boolean;
  private comparing = false;
  private closed = false;
  private startupTimer?: ReturnType<typeof setTimeout>;

  constructor(private readonly ctx: AudioContext, private readonly input: AudioNode, output: AudioNode,
      private readonly status: Status, settings: Settings) {
    this.ceiling = settings.peakEnabled === false ? 1 : settings.peakCeiling ?? .25;
    this.mute = settings.peakMute === true;
    const delay = ctx.createDelay(.01);
    status.peakLatencySamples = fastPeakLatencySamples(ctx.sampleRate);
    status.sampleRate = ctx.sampleRate;
    status.peakReady = false;
    delay.delayTime.value = status.peakLatencySamples / ctx.sampleRate;
    this.fallback = ctx.createGain();
    this.fallback.gain.value = this.fallbackLevel;
    this.fallbackMix = ctx.createGain();
    this.wet = ctx.createGain();
    this.wet.gain.value = 0;
    input.connect(delay).connect(this.fallback).connect(this.fallbackMix).connect(output);
    this.wet.connect(output);
  }

  async start(): Promise<void> {
    try {
      await this.ctx.audioWorklet.addModule('fast-peak.js');
      if (this.closed) return;
      const node = new AudioWorkletNode(this.ctx, 'hush-fast-peak', {
        outputChannelCount:[2], channelCount:2, channelCountMode:'explicit', channelInterpretation:'speakers',
        processorOptions:{ceiling:this.activeCeiling, mute:this.activeMute}
      });
      this.node = node;
      this.startupTimer = setTimeout(() => this.fail('peakStartupTimeout'), 2500);
      node.onprocessorerror = () => this.fail('peakProcessorError');
      node.port.onmessage = ({data}) => {
        if (this.closed || this.status.peakError) return;
        if (data.type === 'ready') {
          if (data.latencySamples !== this.status.peakLatencySamples) return this.fail('peakLatencyMismatch');
          clearTimeout(this.startupTimer);
          const at = this.ctx.currentTime + data.latencySamples / this.ctx.sampleRate + .01;
          this.wet.gain.setValueAtTime(0, at).linearRampToValueAtTime(1, at + .01);
          this.fallbackMix.gain.setValueAtTime(1, at).linearRampToValueAtTime(0, at + .01);
          this.status.peakReady = true;
        }
        if (data.type === 'meter' && this.status.peakReady) {
          this.status.peakReductionDb = this.comparing ? 0 : -20 * Math.log10(Math.max(data.gain, .00001));
        }
      };
      this.input.connect(node).connect(this.wet);
    } catch (e) { this.fail(String(e)); }
  }

  configure(settings: Settings): void {
    this.ceiling = settings.peakEnabled === false ? 1 : settings.peakCeiling ?? .25;
    this.mute = settings.peakMute === true;
    this.sync();
  }

  compare(held: boolean): void {
    if (held === this.comparing) return;
    this.comparing = held;
    this.sync();
  }

  private get activeCeiling(): number { return this.comparing ? 1 : this.ceiling; }
  private get activeMute(): boolean { return this.mute && this.activeCeiling < 1; }
  private get fallbackLevel(): number { return this.activeMute ? 0 : this.activeCeiling; }

  private sync(): void {
    this.fallback.gain.setValueAtTime(this.fallbackLevel, this.ctx.currentTime);
    if (!this.status.peakError) this.node?.port.postMessage({type:'ceiling', value:this.activeCeiling, mute:this.activeMute});
  }

  private fail(error: string): void {
    if (this.closed) return;
    clearTimeout(this.startupTimer);
    this.status.peakError = error;
    this.status.peakReady = false;
    this.status.peakReductionDb = undefined;
    const now = this.ctx.currentTime;
    this.wet.gain.cancelScheduledValues(now).setValueAtTime(0, now);
    this.fallbackMix.gain.cancelScheduledValues(now).setValueAtTime(1, now);
    this.fallback.gain.setValueAtTime(this.fallbackLevel, now);
  }

  close(): void {
    this.closed = true;
    clearTimeout(this.startupTimer);
    this.node?.port.close();
    this.node?.disconnect();
  }
}
