import { afterEach, expect, it, vi } from 'vitest';
import { FastPeakPath } from '../src/fast/peak-path';
import { idle, sanitize } from '../src/shared';

class Param {
  value = 1;
  events: Array<[number, number]> = [];
  setValueAtTime(v: number, t: number) { this.events.push([v, t]); return this; }
  linearRampToValueAtTime(v: number, t: number) { this.events.push([v, t]); return this; }
  cancelScheduledValues() { return this; }
}

class MockNode {
  gain = new Param();
  delayTime = new Param();
  connect(destination: MockNode) { return destination; }
  disconnect() {}
}

function graph() {
  const gains: MockNode[] = [];
  const ctx = {
    sampleRate:48000, currentTime:1, createDelay:() => new MockNode(),
    createGain:() => { const node = new MockNode(); gains.push(node); return node; },
    audioWorklet:{addModule:vi.fn(async () => {})},
  };
  const status = idle();
  const path = new FastPeakPath(ctx as unknown as AudioContext, new MockNode() as unknown as AudioNode,
    new MockNode() as unknown as AudioNode, status, sanitize({peakMute:true}));
  return {ctx, status, path, gains};
}

afterEach(() => vi.unstubAllGlobals());

it('uses a fixed gain or silence after worklet load failure and preserves compare and disable', async () => {
  const {ctx, status, path, gains:[fallback]} = graph();
  expect(status.peakLatencySamples).toBe(96);
  expect(fallback.gain.value).toBe(0);
  ctx.audioWorklet.addModule.mockRejectedValue(Error('missing worklet'));
  await path.start();
  expect(status.peakReady).toBe(false);
  expect(status.peakError).toContain('missing worklet');
  path.compare(true);
  expect(fallback.gain.events.at(-1)?.[0]).toBe(1);
  path.compare(false);
  expect(fallback.gain.events.at(-1)?.[0]).toBe(0);
  path.configure(sanitize({peakEnabled:false,peakMute:true}));
  expect(fallback.gain.events.at(-1)?.[0]).toBe(1);
  path.configure(sanitize({peakCeiling:.125}));
  expect(fallback.gain.events.at(-1)?.[0]).toBe(.125);
  path.close();
});

it('maintains the dry delay across bypass, settings changes and a failed active worklet', async () => {
  class Worklet extends MockNode {
    static current: Worklet;
    port = {onmessage: (_: {data: object}) => {}, postMessage:vi.fn(), close:vi.fn()};
    onprocessorerror = () => {};
    constructor(readonly ctx: unknown, readonly name: string, readonly options: AudioWorkletNodeOptions) {
      super(); Worklet.current = this;
    }
  }
  vi.stubGlobal('AudioWorkletNode', Worklet);
  const {path, status, gains:[fallback, mix, wet]} = graph();
  await path.start();
  const worklet = Worklet.current;
  expect(worklet.options.processorOptions).toEqual({ceiling:.25,mute:true});
  worklet.port.onmessage({data:{type:'ready',latencySamples:96}});
  expect(status.peakReady).toBe(true);
  expect(mix.gain.events.at(-1)?.[0]).toBe(0);
  expect(wet.gain.events.at(-1)?.[0]).toBe(1);
  path.compare(true);
  expect(worklet.port.postMessage).toHaveBeenLastCalledWith({type:'ceiling',value:1,mute:false});
  path.configure(sanitize({peakMute:true,peakCeiling:.5}));
  path.compare(false);
  expect(worklet.port.postMessage).toHaveBeenLastCalledWith({type:'ceiling',value:.5,mute:true});
  worklet.onprocessorerror();
  expect(status.peakError).toBe('peakProcessorError');
  expect(fallback.gain.events.at(-1)?.[0]).toBe(0);
  expect(mix.gain.events.at(-1)?.[0]).toBe(1);
  expect(wet.gain.events.at(-1)?.[0]).toBe(0);
  path.close();
  expect(worklet.port.close).toHaveBeenCalled();
});
