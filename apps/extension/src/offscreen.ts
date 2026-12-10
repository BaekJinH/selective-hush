import { Engine, type GainTarget } from '@selective-hush/engine';
import { config, idle, type Settings, type Status } from './shared';
import { GainEnvelope, playbackTarget, ReductionJournal } from './feedback-events';
import { WorkerPackets } from '../../../packages/detector-yamnet/src/worker-packets';
import { FastPeakPath } from './fast/peak-path';
import { ExtraSoundPlayback } from './extra-sounds/playback';

class Graph {
  readonly engine: Engine;
  readonly ctx = new AudioContext({latencyHint:'interactive'});
  readonly delay = this.ctx.createDelay(0.251);
  readonly gain = this.ctx.createGain();
  readonly source: MediaStreamAudioSourceNode;
  readonly status: Status = {...idle(), active:true, sessionId:crypto.randomUUID()};
  readonly journal = new ReductionJournal(this.status);
  private tap?: AudioWorkletNode;
  private worker?: Worker;
  private ready = false;
  private pending: number[] = [];
  private readonly packets = new WorkerPackets();
  private lastTarget?: GainTarget;
  private comparing = false;
  private lastComparing = false;
  private comparisonTimeout?: ReturnType<typeof setTimeout>;
  private applied?: GainTarget;
  private readonly envelope = new GainEnvelope();
  private retryTimer?: ReturnType<typeof setTimeout>;
  private attempts = 0;
  private closed = false;
  private analysisStopped = false;
  declare private peakPath?: FastPeakPath;
  declare readonly extra?: ExtraSoundPlayback;
  constructor(readonly id:number, readonly stream:MediaStream, settings:Settings) {
    this.engine = new Engine(config(settings));
    this.source = this.ctx.createMediaStreamSource(stream);
    this.delay.delayTime.value = settings.preDelayMs / 1000;
    FAST_PREVIEW: {
      this.gain.channelCountMode = 'explicit';
      this.gain.channelCount = 2;
      this.gain.connect(this.ctx.destination);
      this.extra = new ExtraSoundPlayback(this.ctx, this.gain);
      this.peakPath = new FastPeakPath(this.ctx, this.delay, this.extra.node, this.status, settings);
      this.source.connect(this.delay);
      return;
    }
    this.source.connect(this.delay).connect(this.gain).connect(this.ctx.destination);
  }
  async start() {
    for (const t of this.stream.getAudioTracks()) t.onended = () => { void remove(this.id, true); };
    FAST_PREVIEW: {
      await this.peakPath?.start();
      if (this.closed) return;
    }
    await this.ctx.audioWorklet.addModule('tap.js');
    this.tap = new AudioWorkletNode(this.ctx,'tap',{
      numberOfOutputs:0, channelCount:1,channelCountMode:'explicit',channelInterpretation:'speakers'
    });
    // A broken processor cannot produce frames again. Discard pending detections
    // so they cannot clear its fault while the playback branch is still live.
    this.tap.onprocessorerror = () => this.stopAnalysis('tapProcessorError');
    this.tap.port.onmessage = ({data}:{data:{samples:Float32Array;tMs:number}}) => {
      if (this.closed || this.analysisStopped) return;
      const frames = this.engine.pushFrames(data.samples,this.ctx.sampleRate,data.tMs);
      this.apply();
      if (!this.ready) return;
      if (this.pending.length && performance.now()-this.pending[0] > 950) {
        this.fail('workerTimeout');
        return;
      }
      this.packets.push(frames, data.tMs + 1000 * data.samples.length / this.ctx.sampleRate, this.sendPacket);
    };
    this.source.connect(this.tap);
    await this.ctx.resume();
    this.launch();
  }
  private readonly sendPacket = (frames:Float32Array, tEndMs:number) => {
    if (this.pending.length >= 5) return false; // Bound the queue to 500 ms of audio.
    this.worker!.postMessage({type:'frames',frames,tEndMs},[frames.buffer]);
    this.pending.push(performance.now());
    return true;
  };
  configure(settings:Settings) {
    FAST_PREVIEW: this.peakPath?.configure(settings);
    this.engine.configure(config(settings));
    this.delay.delayTime.setTargetAtTime(settings.preDelayMs/1000,this.ctx.currentTime,0.015);
    this.apply();
  }
  compare(held:boolean) {
    clearTimeout(this.comparisonTimeout);
    this.comparing = held;
    // A vanished popup/worker cannot leave this tab bypassed. The popup
    // renews the lease once per second while a key or pointer remains down.
    if (held) this.comparisonTimeout = setTimeout(() => this.compare(false),3000);
    this.apply();
  }
  private launch() {
    if (this.closed || this.analysisStopped) return;
    try {
      const w = new Worker('detector-worker.js');
      this.worker = w;
      this.retryTimer = setTimeout(() => this.fail('workerStartupTimeout'),10000);
      w.onerror = e => { e.preventDefault(); if (w === this.worker) this.fail(e.message); };
      w.onmessageerror = () => { if (w === this.worker) this.fail('workerMessage'); };
      w.onmessage = ({data}) => {
        if (this.closed || this.worker !== w) return;
        if (data.type === 'ready') { this.ready = true; clearTimeout(this.retryTimer); }
        if (data.type === 'processed') this.pending.shift();
        if (data.type === 'error') this.fail(data.message);
        if (data.type === 'detection') {
          FAST_PREVIEW: this.extra?.onDetection(data.detection);
          this.attempts = 0;
          this.engine.pushDetection(data.detection);
          this.apply();
        }
      };
    } catch (e) { this.fail(String(e)); }
  }
  stopAnalysis(message:string) {
    this.analysisStopped = true;
    this.fail(message,false);
  }
  private fail(message:string, retry=true) {
    this.worker?.terminate();
    this.worker = undefined;
    this.ready = false;
    this.pending = [];
    this.packets.reset();
    clearTimeout(this.retryTimer);
    this.engine.workerError();
    this.status.error = message;
    this.apply(true);
    if (retry && !this.closed && this.attempts++ < 3) this.retryTimer = setTimeout(() => this.launch(),1200);
  }
  private apply(force=false) {
    const next = this.engine.gainTarget();
    FAST_PREVIEW: {
      const bypass = this.comparing && next.reason !== 'fault';
      this.peakPath?.compare(bypass);
      this.extra?.compare(bypass);
    }
    if (next.reason !== 'fault') delete this.status.error;
    if (!force && next === this.lastTarget && this.comparing === this.lastComparing) return;
    const output = playbackTarget(next,this.comparing,this.lastComparing);
    if (this.applied?.value !== output.value || this.applied.timeConstantMs !== output.timeConstantMs) {
      const audioTime = this.ctx.currentTime;
      this.gain.gain.setTargetAtTime(output.value,audioTime,Math.max(0.001,output.timeConstantMs/1000));
      this.status.recoveryUntil = this.envelope.retarget(output,audioTime*1000,Date.now());
    }
    this.applied = output;
    this.lastTarget = next;
    this.lastComparing = this.comparing;
    this.journal.observe(next,this.comparing,Date.now());
    // Carry the transition itself; fetching only the latest graph state loses
    // brief onsets that have already ended when the service worker wakes up.
    void notify(this.id,this.status);
  }
  async close() {
    this.closed = true;
    FAST_PREVIEW: {
      this.peakPath?.close();
      this.extra?.close();
    }
    clearTimeout(this.comparisonTimeout);
    clearTimeout(this.retryTimer);
    this.worker?.terminate();
    this.tap?.port.close();
    this.source.disconnect();
    for (const t of this.stream.getTracks()) { t.onended = null; t.stop(); }
    await this.ctx.close();
  }
}
const graphs = new Map<number,Graph>();
async function notify(tabId:number, status:Status) {
  await chrome.runtime.sendMessage({dest:'sw',type:'changed',tabId,status}).catch(() => {});
}
async function remove(tabId:number, announce=false) {
  const graph = graphs.get(tabId);
  if (!graph) return;
  graphs.delete(tabId);
  await graph.close();
  if (announce) await notify(tabId,idle());
}
chrome.runtime.onMessage.addListener((m, sender, respond) => {
  if (m.dest !== 'audio' || sender.id !== chrome.runtime.id) return;
  (async () => {
    if (m.type === 'status') return graphs.get(m.tabId)?.status ?? idle();
    FAST_PREVIEW: if (m.type === 'extraSettings') {
      for (const graph of graphs.values()) graph.extra?.configure(m.fastExtraSounds);
      return;
    }
    if (m.type === 'count') return graphs.size;
    if (m.type === 'tabIds') return [...graphs.keys()];
    if (m.type === 'stop') return remove(m.tabId);
    if (m.type === 'compare') return graphs.get(m.tabId)?.compare(m.held === true);
    if (m.type === 'videoTime') {
      const graph = graphs.get(m.tabId);
      if (graph?.status.sessionId === m.sessionId) graph?.journal.markVideoTime(m.eventId,m.seconds);
      return;
    }
    if (m.type === 'settings') {
      for (const g of graphs.values()) g.configure(m.settings);
    } else if (m.type === 'start') {
      if (graphs.size >= 3 || graphs.has(m.tabId)) throw new Error('limit');
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {mandatory:{chromeMediaSource:'tab',chromeMediaSourceId:m.streamId}} as MediaTrackConstraints,
        video:false
      });
      try {
        const graph = new Graph(m.tabId,stream,m.settings);
        FAST_PREVIEW: graph.extra?.configure(m.fastExtraSounds);
        graphs.set(m.tabId,graph);
        // Once capture succeeds, a failed analysis setup must keep the tab on
        // the controlled playback path until the user explicitly stops it.
        await graph.start().catch(error => graph.stopAnalysis(String(error)));
      } catch(e) {
        await remove(m.tabId);
        for (const t of stream.getTracks()) t.stop();
        throw e;
      }
    }
  })().then(value => respond({ok:true,value}),e => respond({ok:false,error:String(e)}));
  return true;
});
