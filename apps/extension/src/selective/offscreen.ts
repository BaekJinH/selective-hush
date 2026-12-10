import { selectiveLatencySamples } from '../../../../packages/engine/src/selective-timing';
import { selectiveIdle, validGain } from './state';

class Graph {
  readonly ctx = new AudioContext({latencyHint:'interactive'});
  readonly status = {...selectiveIdle(), active:true, sessionId:crypto.randomUUID()};
  private readonly source: MediaStreamAudioSourceNode;
  private readonly fallback = this.ctx.createGain();
  private readonly processed = this.ctx.createGain();
  private selector?: AudioWorkletNode;
  private lease?: ReturnType<typeof setTimeout>;
  private startupTimer?: ReturnType<typeof setTimeout>;
  private closed = false;
  private lastEdit = -Infinity;
  private settingsRevision = 0;
  private notifications = Promise.resolve();

  constructor(readonly id:number, readonly stream:MediaStream) {
    this.status.sampleRate = this.ctx.sampleRate;
    this.status.latencySamples = selectiveLatencySamples(this.ctx.sampleRate);
    this.source = this.ctx.createMediaStreamSource(stream);
    const delay = this.ctx.createDelay(0.2);
    delay.delayTime.value = this.status.latencySamples / this.ctx.sampleRate;
    this.processed.gain.value = 0;
    this.source.connect(delay).connect(this.fallback).connect(this.ctx.destination);
    this.processed.connect(this.ctx.destination);
  }
  async start() {
    for (const track of this.stream.getAudioTracks()) track.onended = () => { void remove(this.id,true); };
    const revision = this.settingsRevision;
    const settings = await chrome.runtime.sendMessage({dest:'selective-sw',type:'gain'});
    if (this.settingsRevision === revision) this.status.targetGain = validGain(settings?.gain);
    await this.ctx.resume();
    await this.ctx.audioWorklet.addModule('selective-gunshot.js');
    if (this.closed) return;
    const node = new AudioWorkletNode(this.ctx,'selective-gunshot',{
      outputChannelCount:[2],channelCount:2,channelCountMode:'explicit',channelInterpretation:'speakers'
    });
    this.selector = node;
    node.onprocessorerror = () => this.fail('selectiveProcessorError');
    this.startupTimer = setTimeout(() => this.fail('processorStartupTimeout'),2500);
    node.port.onmessage = ({data}) => {
      if (this.closed || this.status.error) return;
      if (data.type === 'ready') {
        clearTimeout(this.startupTimer);
        if (data.latencySamples !== this.status.latencySamples) { this.fail('latencyMismatch'); return; }
        // The dry and processed paths have identical delay. Wait one full
        // worklet window before fading between them on initial capture.
        const start = this.ctx.currentTime + this.status.latencySamples / this.ctx.sampleRate + 0.01;
        this.fallback.gain.setValueAtTime(1,start).linearRampToValueAtTime(0,start+0.02);
        this.processed.gain.setValueAtTime(0,start).linearRampToValueAtTime(1,start+0.02);
        this.status.ready = this.status.armed = true;
        this.notify();
      } else if (data.type === 'meter') {
        this.status.estimatedShare = data.share;
        this.status.differenceRms = data.differenceRms;
        const now = this.ctx.currentTime;
        if (data.differenceRms >= 0.001 && data.differenceRms >= data.dryRms*0.02) this.lastEdit = now;
        const editing = !this.status.bypassed && this.status.targetGain !== 1 && now-this.lastEdit < 0.4;
        if (editing !== this.status.editing) {
          this.status.editing = editing;
          this.status.reason = editing ? 'rule:gunshot' : 'pass';
          if (editing) this.status.editedRuns++;
          this.notify();
        }
      }
    };
    this.source.connect(node).connect(this.processed);
    this.sendGain();
    // The streaming estimator itself recognizes gunshot components. No
    // classifier-window admission or mix-wide duck is in this signal path.
    node.port.postMessage({type:'arm',armed:true});
  }
  private sendGain() {
    this.selector?.port.postMessage({type:'gain',gain:this.status.bypassed || this.status.error ? 1 : this.status.targetGain});
  }
  configure(value:unknown) {
    this.settingsRevision++;
    this.status.targetGain = validGain(value);
    this.sendGain();
    this.notify();
  }
  compare(held:boolean) {
    clearTimeout(this.lease);
    if (held) this.lease = setTimeout(() => this.compare(false),3000);
    if (this.status.bypassed === held) return;
    this.status.bypassed = held;
    this.sendGain();
    this.notify();
  }
  fail(message:string) {
    if (this.closed) return;
    clearTimeout(this.startupTimer);
    this.status.ready = this.status.armed = this.status.editing = false;
    this.status.reason = 'fault';
    this.status.error = message;
    this.selector?.port.postMessage({type:'arm',armed:false});
    this.sendGain();
    // A failed worklet outputs silence. Keep captured playback audible on
    // the independent aligned dry path even after an interrupted crossfade.
    const now = this.ctx.currentTime;
    this.fallback.gain.cancelScheduledValues(now).setValueAtTime(1,now);
    this.processed.gain.cancelScheduledValues(now).setValueAtTime(0,now);
    this.notify();
  }
  private notify() {
    this.notifications = this.notifications.then(async () => {
      if (this.closed) return;
      await chrome.runtime.sendMessage({dest:'sw',type:'changed',tabId:this.id,status:this.status});
      if (!this.closed) await chrome.runtime.sendMessage({dest:'selective-sw',type:'feedback',tabId:this.id});
    }).catch(() => {});
  }
  async close() {
    this.closed = true;
    clearTimeout(this.lease);
    clearTimeout(this.startupTimer);
    this.selector?.port.close();
    this.source.disconnect();
    for (const t of this.stream.getTracks()) {t.onended = null; t.stop();}
    await this.ctx.close();
  }
}

const graphs = new Map<number,Graph>();
async function remove(id:number,announce=false) {
  const graph = graphs.get(id);
  if (!graph) return;
  graphs.delete(id);
  await graph.close();
  if (announce) await chrome.runtime.sendMessage({dest:'sw',type:'changed',tabId:id,status:selectiveIdle()}).catch(() => {});
}
chrome.runtime.onMessage.addListener((m,sender,respond) => {
  if (m?.dest !== 'audio' || sender.id !== chrome.runtime.id) return;
  (async () => {
    const graph = graphs.get(m.tabId);
    if (m.type === 'status') return graph?.status ?? selectiveIdle();
    if (m.type === 'count') return graphs.size;
    if (m.type === 'tabIds') return [...graphs.keys()];
    if (m.type === 'stop') return remove(m.tabId);
    if (m.type === 'compare') return graph?.compare(m.held === true);
    if (m.type === 'selectiveGain') {for (const g of graphs.values()) g.configure(m.gain); return;}
    if (m.type !== 'start') return;
    if (graph || graphs.size >= 3) throw Error('limit');
    const stream = await navigator.mediaDevices.getUserMedia({audio:{mandatory:{chromeMediaSource:'tab',
      chromeMediaSourceId:m.streamId}} as MediaTrackConstraints,video:false});
    try {
      const fresh = new Graph(m.tabId,stream);
      graphs.set(m.tabId,fresh);
      await fresh.start().catch(e => fresh.fail(String(e)));
    } catch (e) {
      await remove(m.tabId);
      for (const t of stream.getTracks()) t.stop();
      throw e;
    }
  })().then(value => respond({ok:true,value}), e => respond({ok:false,error:String(e)}));
  return true;
});
