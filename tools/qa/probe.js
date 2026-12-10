// Injected by DevTools into the private QA offscreen document before capture.
// The released extension gains a parallel measurement branch only in this run.
(() => {
  const qa = globalThis.qa = { blocks: [], detections: [], commands: [], ready: false, queued: [] };
  const stopTrack = MediaStreamTrack.prototype.stop;
  MediaStreamTrack.prototype.stop = function() {
    stopTrack.call(this);
    globalThis.hushTrackStopped?.(JSON.stringify({kind:this.kind,state:this.readyState}));
  };
  const makeGain = AudioContext.prototype.createGain;
  AudioContext.prototype.createGain = function () {
    qa.ctx = this;
    qa.gain = makeGain.call(this);
    return qa.gain;
  };
  const Target = AudioParam.prototype.setTargetAtTime;
  AudioParam.prototype.setTargetAtTime = function(value, time, tau) {
    if (this === qa.gain?.gain) qa.commands.push({value, time, tau, ms:performance.now()});
    return Target.call(this, value, time, tau);
  };
  const NativeWorker = Worker;
  globalThis.Worker = class extends NativeWorker {
    constructor(...args) {
      super(...args);
      qa.worker = this;
      this.addEventListener('message', event => {
        const {data}=event;
        if (data.type === 'ready') qa.ready = true;
        if (data.type === 'error') qa.error = data.message;
        if (data.type === 'detection') {
          qa.detections.push(data.detection);
          if(qa.queueDetections) {
            qa.queued.push(data);
            event.stopImmediatePropagation();
          }
        }
      });
    }
  };
  const NativeNode = AudioWorkletNode;
  globalThis.AudioWorkletNode = class extends NativeNode {
    constructor(ctx, ...args) {
      super(ctx, ...args);
      if (args[0] !== 'tap') return;
      qa.tap = this;
      const monitor = new NativeNode(ctx, 'tap', {numberOfOutputs:0, channelCount:1, channelCountMode:'explicit'});
      qa.gain.connect(monitor);
      qa.monitor = monitor;
      monitor.port.onmessage = ({data:{samples,tMs}}) => {
        const ts = ctx.getOutputTimestamp();
        let sum = 0, first = -1;
        for (let i = 0; i < samples.length; i++) {
          sum += samples[i]*samples[i];
          if (first < 0 && Math.abs(samples[i]) > .035) first = i;
        }
        qa.blocks.push({tMs, rms:Math.sqrt(sum/samples.length), first,
          received:performance.now(), sampleRate:ctx.sampleRate,
          outputClockMs:ts.contextTime*1000, outputWallMs:performance.timeOrigin + ts.performanceTime});
        if (qa.record && qa.record.length < 3050) {
          const pcm=Int16Array.from(samples,x=>Math.max(-32768,Math.min(32767,Math.round(x*32767))));
          qa.record.push(btoa(String.fromCharCode(...new Uint8Array(pcm.buffer))));
        }
      };
    }
  };
})();
