import type { ClassId, GainTarget } from '@selective-hush/engine';
import type { FeedbackEvent, Status } from './shared';

// One journal per captured tab. Capture, inference and DSP keep running while
// the listener holds comparison. Only reductions sent to the actuator count.
export class ReductionJournal {
  private sequence = 0;
  private episode: FeedbackEvent | null = null;
  constructor(private readonly status: Status) {}

  observe(target: GainTarget, comparing: boolean, at: number) {
    const { reason, value } = target;
    this.status.reason = reason;
    this.status.bypassed = comparing && reason !== 'fault';
    this.status.currentEvent = null;
    if (reason === 'fault' || reason === 'pass' || value >= 1) {
      this.episode = null;
      if (reason === 'fault') this.status.last = {reason, level:value, at};
      return;
    }
    if (this.episode && this.episode.reason !== reason && this.episode.reason !== 'transient') {
      this.episode = null; // A different winning rule (or a fresh guard) took over.
    }
    if (comparing) return;
    if (!this.episode) {
      this.episode = {id:++this.sequence, reason, level:value, at};
      this.status.events.unshift(this.episode);
      if (this.status.events.length > 5) this.status.events.pop();
      if (reason === 'transient') this.status.guardCount++;
      else this.count(reason.slice(5) as ClassId);
    } else if (this.episode.reason === 'transient' && reason !== 'transient') {
      // Reattribute the existing onset. Keep its start, video time and row.
      this.status.guardCount--;
      this.count(reason.slice(5) as ClassId);
      this.episode.reason = reason;
    }
    this.episode.level = value;
    this.status.last = {reason, level:value, at:this.episode.at};
    this.status.currentEvent = this.episode;
  }

  markVideoTime(id: number, seconds: number) {
    const event = this.status.events.find(e => e.id === id);
    if (event && event.videoTimeSec === undefined && Number.isFinite(seconds) && seconds >= 0) {
      event.videoTimeSec = seconds;
    }
  }
  private count(id: ClassId) { this.status.counts[id] = (this.status.counts[id] ?? 0) + 1; }
}

// Fault always owns the audio path. A short ramp in both directions avoids
// a discontinuity when the listener presses or releases comparison.
export function playbackTarget(engine: GainTarget, comparing: boolean, wasComparing: boolean): GainTarget {
  if (engine.reason === 'fault') return engine;
  if (comparing) return {value:1, timeConstantMs:15, reason:'pass'};
  return wasComparing ? {...engine, timeConstantMs:15} : engine;
}

// Matches setTargetAtTime. A pass target can precede audible recovery by
// several release time constants, so badge timing follows the gain envelope.
export class GainEnvelope {
  private start = 1;
  private time = 0;
  private target = 1;
  private tau = 1;
  retarget(target: GainTarget, audioMs: number, wallMs: number): number {
    this.start = this.target + (this.start - this.target) * Math.exp(-Math.max(0,audioMs-this.time)/this.tau);
    this.target = target.value;
    this.time = audioMs;
    this.tau = Math.max(1,target.timeConstantMs);
    return target.value === 1 && this.start < 0.95
      ? wallMs + Math.ceil(this.tau * Math.log((1-this.start)/0.05)) : 0;
  }
}

export class BadgeHold {
  private eventKey = '';
  private until = 0;
  private hasDuck = false;
  private session?: string;
  paintedAt(now: number) { this.until = Math.max(this.until, now + 400); }
  update(status: Status, now: number) {
    if (this.session !== status.sessionId || !status.active || status.reason === 'fault' || status.error) {
      this.eventKey = '';
      this.until = 0;
      this.hasDuck = false;
    }
    this.session = status.sessionId;
    if (status.active && status.reason !== 'fault' && !status.error && status.currentEvent) {
      const key = status.sessionId + '/' + status.currentEvent.id;
      const fresh = key !== this.eventKey;
      if (fresh) this.paintedAt(now);
      this.eventKey = key;
      this.hasDuck = true;
      return {visible:true, remaining:0, fresh};
    } else this.eventKey = '';
    const recovery = this.hasDuck ? status.recoveryUntil : 0;
    const remaining = Math.max(0, this.until - now, recovery - now);
    if (remaining === 0) this.hasDuck = false;
    return {visible:remaining > 0, remaining, fresh:false};
  }
}
