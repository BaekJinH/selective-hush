import { componentLatencySamples } from '../../../../packages/engine/src/component-contract';
import { componentIdle, levelsFromStorage } from './state';
import { MAX_SYNC_EXACT_REFERENCES, exactRegistrations } from './exact-stream';

interface Options { levels: unknown; references?: unknown; error?: string }

class Graph {
  readonly ctx = new AudioContext({latencyHint: 'interactive'});
  readonly status = {...componentIdle(), active: true, sessionId: crypto.randomUUID()};
  private readonly source: MediaStreamAudioSourceNode;
  private readonly correction = this.ctx.createGain();
  private readonly terminal = this.ctx.createGain();
  private processor?: AudioWorkletNode;
  private worker?: Worker;
  private lease?: ReturnType<typeof setTimeout>;
  private startup?: ReturnType<typeof setTimeout>;
  private closed = false;
  private levelsRevision = 0;
  private refsRevision = 0;
  private references: unknown;
  private lastEditTime = -Infinity;
  private notifications = Promise.resolve();

  constructor(readonly id: number, readonly stream: MediaStream) {
    this.status.sampleRate = this.ctx.sampleRate;
    try {
      this.status.latencySamples = componentLatencySamples(this.ctx.sampleRate);
    } catch {
      this.status.error = 'unsupportedSampleRate';
      this.status.reason = 'fault';
    }
    this.source = this.ctx.createMediaStreamSource(stream);
    const delay = this.ctx.createDelay(0.2);
    delay.delayTime.value = this.status.latencySamples / this.ctx.sampleRate;
    this.correction.gain.value = 0;
    this.terminal.channelCount = 2;
    this.terminal.channelCountMode = 'explicit';
    this.source.connect(delay).connect(this.terminal);
    this.correction.connect(this.terminal);
    this.terminal.connect(this.ctx.destination);
  }

  async start() {
    for (const track of this.stream.getAudioTracks()) track.onended = () => { void remove(this.id, true); };
    const levelsRevision = this.levelsRevision, refsRevision = this.refsRevision;
    await this.ctx.resume();
    if (this.closed || this.status.error) return;
    const options: Options = await chrome.runtime.sendMessage({dest: 'component-sw', type: 'options'});
    if (options.error) throw Error(options.error);
    if (this.closed) return;
    if (this.levelsRevision === levelsRevision) this.status.levels = levelsFromStorage(options.levels);
    if (this.refsRevision === refsRevision) this.references = options.references;
    await this.ctx.audioWorklet.addModule('components.js');
    if (this.closed) return;
    const node = new AudioWorkletNode(this.ctx, 'hush-components', {
      channelCount: 2, channelCountMode: 'explicit', channelInterpretation: 'speakers', outputChannelCount: [2],
      processorOptions: {levels: this.status.levels, references: this.references},
    });
    this.processor = node;
    node.onprocessorerror = () => this.fail('componentProcessorError');
    this.startup = setTimeout(() => this.fail('processorStartupTimeout'), 3500);
    node.port.onmessage = ({data}) => {
      if (this.closed || this.status.error) return;
      if (data.type === 'ready') {
        clearTimeout(this.startup);
        if (data.latencySamples !== this.status.latencySamples) return this.fail('componentLatencyMismatch');
        this.status.ready = this.status.armed = true;
        this.updateCorrection();
        this.notify();
      } else if (data.type === 'meter') {
        if (this.refsRevision === data.revision) this.status.exactWorker = data.exact ?? null;
        this.status.differenceRms = this.status.bypassed ? 0 : data.differenceRms;
        if (!this.status.bypassed && data.differenceRms >= 0.0001 && data.differenceRms > data.dryRms * 0.025) {
          this.lastEditTime = this.ctx.currentTime;
        }
        const editing = !this.status.bypassed && this.ctx.currentTime - this.lastEditTime < 0.4;
        if (editing !== this.status.editing) {
          this.status.editing = editing;
          if (editing) ++this.status.editedRuns;
          this.notify();
        }
      }
    };
    // No exact search runs on the rendering thread during worker initialization.
    this.routeExact(true);
    this.source.connect(node).connect(this.correction);
  }

  configureLevels(value: unknown) {
    ++this.levelsRevision;
    this.status.levels = levelsFromStorage(value);
    this.processor?.port.postMessage({type: 'levels', levels: this.status.levels});
  }

  configureReferences(value: unknown) {
    ++this.refsRevision;
    this.references = value;
    this.routeExact(false);
  }

  private routeExact(initial: boolean) {
    const node = this.processor;
    if (!node) return;
    this.worker?.terminate();
    this.worker = undefined;
    this.status.exactWorkerError = '';
    this.status.exactWorker = null;
    const entries = exactRegistrations(this.references);
    const revision = this.refsRevision;
    // A change before asynchronous startup may advance the initial generation.
    const attachOnly = initial && revision === 0;
    if (entries.length <= MAX_SYNC_EXACT_REFERENCES) {
      if (!attachOnly) node.port.postMessage({type: 'references', references: this.references, revision});
      return;
    }
    let channel: MessageChannel | undefined;
    const onError = () => {
      if (this.closed || revision !== this.refsRevision) return;
      this.status.exactWorkerError = 'referenceWorkerUnavailable';
      this.worker?.terminate();
      this.worker = undefined;
      node.port.postMessage({type: 'exactError', revision});
      this.notify();
    };
    try {
      const worker = this.worker = new Worker(chrome.runtime.getURL('exact-worker.js'));
      worker.onerror = onError;
      worker.onmessageerror = onError;
      channel = new MessageChannel();
      worker.postMessage({port: channel.port1, entries, rate: this.ctx.sampleRate,
        delay: this.status.latencySamples}, [channel.port1]);
      node.port.postMessage({type: attachOnly ? 'attachExact' : 'references', port: channel.port2,
        revision, references: attachOnly ? undefined : this.references}, [channel.port2]);
    } catch {
      channel?.port1.close();
      channel?.port2.close();
      if (!attachOnly) node.port.postMessage({type: 'references', references: this.references, revision});
      onError();
    }
  }

  private updateCorrection() {
    const now = this.ctx.currentTime;
    const gain = this.correction.gain;
    gain.cancelAndHoldAtTime(now);
    gain.linearRampToValueAtTime(this.status.ready && !this.status.bypassed ? 1 : 0, now + 0.008);
  }

  compare(held: boolean) {
    clearTimeout(this.lease);
    if (held) this.lease = setTimeout(() => this.compare(false), 3000);
    if (this.status.bypassed === held) return;
    this.status.bypassed = held;
    this.status.editing = false;
    this.lastEditTime = -Infinity;
    this.updateCorrection();
    this.notify();
  }

  fail(message: string) {
    if (this.closed) return;
    clearTimeout(this.startup);
    this.status.error = message;
    this.status.ready = this.status.armed = this.status.editing = false;
    this.status.reason = 'fault';
    const now = this.ctx.currentTime;
    this.correction.gain.cancelScheduledValues(now).setValueAtTime(0, now);
    this.notify();
  }

  private notify() {
    this.notifications = this.notifications.then(async () => {
      if (this.closed) return;
      await chrome.runtime.sendMessage({dest: 'sw', type: 'changed', tabId: this.id, status: this.status});
      if (!this.closed && this.status.editing) await chrome.runtime.sendMessage({dest: 'component-sw',
        type: 'feedback', tabId: this.id, session: this.status.sessionId, run: this.status.editedRuns});
    }).catch(() => {});
  }

  async close() {
    this.closed = true;
    this.worker?.terminate();
    this.worker = undefined;
    clearTimeout(this.startup);
    clearTimeout(this.lease);
    this.processor?.port.close();
    this.source.disconnect();
    for (const t of this.stream.getTracks()) { t.onended = null; t.stop(); }
    await this.ctx.close();
  }
}

const graphs = new Map<number, Graph>();
async function remove(id: number, announce = false) {
  const graph = graphs.get(id);
  if (!graph) return;
  graphs.delete(id);
  await graph.close();
  if (announce) await chrome.runtime.sendMessage({dest:'sw', type:'changed', tabId:id, status:componentIdle()}).catch(() => {});
}

chrome.runtime.onMessage.addListener((m, sender, reply) => {
  if (m?.dest !== 'audio' || sender.id !== chrome.runtime.id) return;
  (async () => {
    const graph = graphs.get(m.tabId);
    if (m.type === 'status') return graph?.status ?? componentIdle();
    if (m.type === 'count') return graphs.size;
    if (m.type === 'tabIds') return [...graphs.keys()];
    if (m.type === 'stop') return remove(m.tabId);
    if (m.type === 'compare') return graph?.compare(m.held === true);
    if (m.type === 'componentOptions') {
      for (const g of graphs.values()) {
        if ('levels' in m) g.configureLevels(m.levels);
        if ('references' in m) g.configureReferences(m.references);
      }
      return;
    }
    if (m.type !== 'start') return;
    if (graph || graphs.size >= 3) throw Error('limit');
    const stream = await navigator.mediaDevices.getUserMedia({audio: {mandatory: {
      chromeMediaSource: 'tab', chromeMediaSourceId: m.streamId,
    }} as MediaTrackConstraints, video: false});
    try {
      const fresh = new Graph(m.tabId, stream);
      graphs.set(m.tabId, fresh);
      await fresh.start().catch(e => fresh.fail(String(e)));
    } catch (e) {
      await remove(m.tabId);
      for (const t of stream.getTracks()) t.stop();
      throw e;
    }
  })().then(value => reply({ok: true, value}), e => reply({ok: false, error: String(e)}));
  return true;
});
