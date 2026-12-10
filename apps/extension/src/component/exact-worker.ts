import { RepeatedSoundMatcher } from '../../../../packages/engine/src/repeated-sound';
import type { Block, Registrations, Reply } from './exact-stream';

export function attachExactWorker(port: MessagePort, entries: Registrations, rate: number, delay: number) {
  const matcher = new RepeatedSoundMatcher(entries, rate, delay);
  let expected = 0, origin = 0;
  port.onmessage = (e: MessageEvent<Block>) => {
    const {start, frames, pcm} = e.data;
    if (start !== expected) {
      origin = start;
      matcher.resetStream();
    }
    const input = new Float32Array(pcm);
    for (let i = 0; i < frames; ++i) matcher.push(input[i], input[i + frames]);
    const last = expected = start + frames;
    const first = Math.max(origin, last - delay);
    const count = last - first;
    let estimate: ArrayBuffer | undefined;
    if (matcher.hasVoices) {
      const values = new Float32Array(count * 2);
      for (let i = 0; i < count; ++i) {
        values[i] = matcher.estimate(count - i, false);
        values[i+count] = matcher.estimate(count - i, true);
      }
      estimate = values.buffer;
    }
    const reply: Reply = {start, frames, pcm, first, last, estimate};
    port.postMessage(reply, estimate ? [pcm, estimate] : [pcm]);
  };
}

globalThis.onmessage = ({data}) => attachExactWorker(data.port, data.entries, data.rate, data.delay);
