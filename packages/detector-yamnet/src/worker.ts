import { createBrowserDetector } from './browser';
import { WindowStream } from './index';

interface FrameMessage {
  type: 'frames';
  frames: Float32Array;
  tEndMs: number;
}

function fault(error: unknown) {
  self.onmessage = null;
  self.postMessage({ type: 'error', message: error instanceof Error ? error.message : String(error) });
}

async function start() {
  const detector = await createBrowserDetector();
  const stream = new WindowStream();
  self.onmessage = ({ data }: MessageEvent<FrameMessage>) => {
    try {
      if (data.type !== 'frames') return;
      for (const window of stream.push(data.frames, data.tEndMs)) {
        const detection = detector.classify(window.frames, window.tEndMs);
        self.postMessage({ type: 'detection', detection });
      }
      self.postMessage({ type: 'processed' });
    } catch (error) {
      fault(error);
    }
  };
  self.postMessage({ type: 'ready' });
}

void start().catch(fault);
