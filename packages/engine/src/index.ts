import { CLASS_IDS, TRANSIENT_IDS, defaultConfig } from './contract';
import type { ClassId, Detection, EngineConfig, GainTarget, Reason, TopFamily } from './contract';
import { GuardAnalyzer, type OnsetFrame } from './onset';
import { Resampler } from './resampler';

export * from './contract';
export * from './onset';

const HEARTBEAT_MS = 1500;
export class Engine {
  private config: EngineConfig;
  private readonly resampler = new Resampler();
  private readonly analyzer = new GuardAnalyzer();
  private now = 0;
  private lastResultAt: number | undefined;
  private lastWindowEnd = -Infinity;
  private readonly hits = new Map<ClassId, { at: number; endMs: number; score: number; negative: boolean }>();
  private readonly runs = new Map<ClassId, {windows:number; admitted:boolean; threshold:number}>();
  private readonly votes = new Map<ClassId, {mask:number; threshold:number}>();
  private appliedConfirmation?: EngineConfig['confirmation'];
  private appliedImpulse?: EngineConfig['transientGuard']['spectralImpulse'];
  private appliedContext?: EngineConfig['transientGuard']['contextEvidence'];
  private lastCompetingEnd = -Infinity;
  private guardUntil = -Infinity;
  private fault = false;
  private recoveryCount = 0;
  private lastFamily: TopFamily = 'other';
  private guardLevel?: number;
  private impactLevel?: number;
  private impactUntil = -Infinity;
  private impactRising = false;
  private spectralLevel?: number;
  private spectralUntil = -Infinity;
  private spectralRising = false;
  private readonly spectralPeaks: {end:number; db:number}[] = [];
  private rising = false;
  private target: GainTarget;

  constructor(config: EngineConfig = defaultConfig()) {
    this.config = config;
    this.snapshotConfirmation();
    this.snapshotAcoustics();
    this.updateGuardLevel();
    this.target = { value: 1, timeConstantMs: config.releaseMs, reason: 'pass' };
  }

  configure(config: EngineConfig): void {
    this.config = config;
    this.updateGuardLevel();
    if (this.guardLevel === undefined) this.guardUntil = -Infinity;
    if (this.impactLevel === undefined) this.impactUntil = -Infinity;
    const impulse = config.transientGuard.spectralImpulse;
    if (this.spectralLevel === undefined || this.appliedImpulse?.minDbfs !== impulse?.minDbfs ||
      this.appliedImpulse?.immediateShare !== impulse?.immediateShare || this.appliedImpulse?.decayShare !== impulse?.decayShare ||
      this.appliedImpulse?.decayDb !== impulse?.decayDb ||
      this.appliedImpulse?.loud?.minDbfs !== impulse?.loud?.minDbfs || this.appliedImpulse?.loud?.share !== impulse?.loud?.share) {
      this.spectralUntil = -Infinity;
      this.spectralRising = false;
      this.spectralPeaks.length = 0;
    }
    const context = config.transientGuard.contextEvidence;
    if (this.appliedContext?.brightHighRiseDb !== context?.brightHighRiseDb || this.appliedContext?.impactNovelShare !== context?.impactNovelShare) {
      this.rising = this.impactRising = false;
      this.guardUntil = this.impactUntil = -Infinity;
    }
    this.snapshotAcoustics();
    const old = this.appliedConfirmation, next = config.confirmation;
    if (!old || !next || old.otherWindows !== next.otherWindows || old.familyWindows !== next.familyWindows ||
      old.instantMargin !== next.instantMargin || old.maxGapMs !== next.maxGapMs ||
      old.contextHoldMs !== next.contextHoldMs || old.priorSupport?.contextOnly !== next.priorSupport?.contextOnly ||
      old.priorSupport?.fraction !== next.priorSupport?.fraction || old.priorSupport?.required !== next.priorSupport?.required) {
      this.clearConfirmation();
    } else {
      for (const [id, run] of this.runs) {
        const rule = config.rules[id];
        if (!rule.enabled || rule.threshold !== run.threshold) this.runs.delete(id);
      }
      for (const [id, vote] of this.votes) {
        const rule = config.rules[id];
        if (!rule.enabled || rule.threshold !== vote.threshold) this.votes.delete(id);
      }
    }
    this.snapshotConfirmation();
    for (const [id, hit] of this.hits) {
      const rule = config.rules[id];
      if (!rule.enabled || hit.score < rule.threshold) this.hits.delete(id);
    }
    this.refresh();
  }

  /** tMs is the capture timestamp of the FIRST input sample. Returns classifier PCM. */
  pushFrames(samples: Float32Array, sampleRate: number, tMs: number): Float32Array {
    if (!Number.isFinite(tMs) || !Number.isInteger(sampleRate) || sampleRate <= 0) {
      throw new RangeError('Expected finite capture time and a positive integer sample rate');
    }
    this.beginBlock(tMs);
    this.analyzer.push(samples, sampleRate, tMs, this.observe);
    this.now = tMs + samples.length * 1000 / sampleRate;
    this.refresh();
    return this.resampler.push(samples, sampleRate);
  }

  /** Replay cached GuardAnalyzer output on the same clock, without computing classifier PCM. */
  pushAnalyzedFrames(frames: readonly OnsetFrame[], tMs: number, endMs: number): void {
    this.beginBlock(tMs);
    for (const frame of frames) this.observe(frame);
    this.now = endMs;
    this.refresh();
  }

  private beginBlock(tMs: number): void {
    if (this.lastResultAt === undefined) this.lastResultAt = tMs;
    if (Math.abs(tMs - this.now) > 1) {
      this.rising = this.impactRising = this.spectralRising = false;
      this.spectralPeaks.length = 0;
      this.clearConfirmation();
    }
  }

  private updateGuardLevel(): void {
    this.guardLevel = this.impactLevel = this.spectralLevel = undefined;
    if (!this.config.transientGuard.enabled) return;
    for (const id of TRANSIENT_IDS) {
      const rule = this.config.rules[id];
      if (rule.enabled) {
        const level = rule.action === 'mute' ? 0 : rule.level;
        this.guardLevel = Math.min(this.guardLevel ?? 1, level);
        if (this.config.transientGuard.impact && (id === 'gunshot' || id === 'explosion')) {
          this.impactLevel = Math.min(this.impactLevel ?? 1, level);
        }
        if (this.config.transientGuard.spectralImpulse && (id === 'gunshot' || id === 'explosion' || id === 'glass_break')) {
          this.spectralLevel = Math.min(this.spectralLevel ?? 1, level);
        }
      }
    }
  }

  private readonly observe = (frame: OnsetFrame): void => {
    if (frame.rmsDbfs > -60 && frame.endMs - this.lastResultAt! > HEARTBEAT_MS) this.workerError();
    const guard = this.config.transientGuard;
    const context = this.lastFamily === 'other' ? undefined : guard.contextEvidence;
    const onset = frame.rmsDbfs >= guard.minDbfs && frame.hfRatio >= guard.hfRatio && frame.riseDb >= guard.riseDb;
    const veto = this.lastFamily !== 'other' && frame.riseDb < guard.riseDb + 6;
    const qualified = onset && !veto && (!context || (frame.highRiseDb ?? -Infinity) >= context.brightHighRiseDb);
    if (qualified && !this.rising && this.guardLevel !== undefined && !this.fault) {
      this.guardUntil = frame.endMs + guard.holdUntilClassifiedMs;
    }
    this.rising = qualified;
    const impact = guard.impact;
    const extra = this.lastFamily === 'other' ? 0 : 6;
    const corroboration = impact?.corroboration;
    const corroborated = !corroboration ||
      (frame.localRiseDb ?? -Infinity) >= corroboration.localRiseDb + extra ||
      (frame.highRiseDb ?? -Infinity) >= corroboration.highRiseDb + extra;
    const bandOnset = impact !== undefined && frame.impactDbfs !== undefined && frame.impactRiseDb !== undefined &&
      frame.impactDbfs >= impact.minDbfs && frame.impactRiseDb >= impact.riseDb + extra && corroborated &&
      (!context || (frame.novelBinShare ?? 0) >= context.impactNovelShare);
    if (bandOnset && !this.impactRising && this.impactLevel !== undefined && !this.fault) {
      this.impactUntil = frame.endMs + guard.holdUntilClassifiedMs;
    }
    this.impactRising = bandOnset;
    const impulse = guard.spectralImpulse;
    if (impulse && this.spectralLevel !== undefined && !this.fault) {
      while (this.spectralPeaks.length && frame.endMs - this.spectralPeaks[0].end > 30.001) this.spectralPeaks.shift();
      const share = frame.novelBinShare ?? 0;
      const loud = impulse.loud && frame.rmsDbfs >= impulse.loud.minDbfs && share >= impulse.loud.share;
      const instant = frame.rmsDbfs >= impulse.minDbfs && (share >= impulse.immediateShare || Boolean(loud));
      const decayDb = impulse.decayDb ?? Infinity;
      const decayed = this.spectralPeaks.some(peak => peak.db - frame.rmsDbfs >= decayDb);
      if ((instant && !this.spectralRising) || decayed) {
        this.spectralUntil = frame.endMs + guard.holdUntilClassifiedMs;
        this.spectralPeaks.length = 0;
      }
      if (!instant && impulse.decayShare !== undefined && frame.rmsDbfs >= impulse.minDbfs && share >= impulse.decayShare) {
        this.spectralPeaks.push({end:frame.endMs, db:frame.rmsDbfs});
      }
      this.spectralRising = instant;
    }
  };
  /** Window times identify results. Hold and recovery start on arrival, never retroactively. */
  pushDetection(d: Detection): void {
    if (!Number.isFinite(d.tStartMs) || !Number.isFinite(d.tEndMs) || d.tStartMs > d.tEndMs ||
      d.tEndMs <= this.lastWindowEnd || d.tEndMs > this.now + 0.001) return;
    for (const score of Object.values(d.scores)) {
      if (!Number.isFinite(score) || score < 0 || score > 1) return;
    }
    if (this.config.confirmation && d.tEndMs - this.lastWindowEnd > this.config.confirmation.maxGapMs) this.clearConfirmation();
    this.lastWindowEnd = d.tEndMs;
    this.lastFamily = d.topFamily ?? 'other';
    if (this.lastFamily !== 'other') this.lastCompetingEnd = d.tEndMs;
    this.lastResultAt = this.now;
    if (this.fault) {
      if (++this.recoveryCount < 2) return;
      this.fault = false;
    }
    for (const id of CLASS_IDS) {
      const score = d.scores[id];
      const rule = this.config.rules[id];
      const qualifies = score !== undefined && rule.enabled && score >= rule.threshold;
      const supported = rule.enabled && this.observeSupport(id,score ?? 0,rule.threshold);
      if (!qualifies) this.runs.delete(id);
      if (qualifies && this.admit(id, score, rule.threshold, supported)) {
        this.hits.set(id, { at: this.now, endMs: d.tEndMs, score, negative: false });
        this.guardUntil = this.impactUntil = this.spectralUntil = -Infinity;
        this.spectralPeaks.length = 0;
      } else {
        const hit = this.hits.get(id);
        if (hit) hit.negative = true;
      }
    }
    this.refresh();
  }

  private clearConfirmation(): void {
    this.runs.clear();
    this.votes.clear();
    this.lastCompetingEnd = -Infinity;
  }

  private snapshotAcoustics(): void {
    const {spectralImpulse,contextEvidence} = this.config.transientGuard;
    this.appliedImpulse = spectralImpulse && {...spectralImpulse, loud:spectralImpulse.loud && {...spectralImpulse.loud}};
    this.appliedContext = contextEvidence && {...contextEvidence};
    this.analyzer.setNovelty(Boolean(spectralImpulse || contextEvidence));
  }

  private snapshotConfirmation(): void {
    const config = this.config.confirmation;
    this.appliedConfirmation = config && {...config, priorSupport:config.priorSupport && {...config.priorSupport}};
  }

  private observeSupport(id: ClassId, score: number, threshold: number): boolean {
    const support = this.config.confirmation?.priorSupport;
    if (!support) return false;
    const vote = this.votes.get(id) ?? {mask:0, threshold};
    // One bit per accepted classifier window, newest in the least significant bit.
    vote.mask = ((vote.mask << 1) | Number(score >= threshold * support.fraction)) & 0xff;
    this.votes.set(id,vote);
    if (support.contextOnly && this.lastFamily === 'other') return false;
    let count = 0;
    for (let bit = 0; bit < 8; bit++) count += (vote.mask >>> bit) & 1;
    return count >= support.required;
  }

  private admit(id: ClassId, score: number, threshold: number, supported: boolean): boolean {
    const confirmation = this.config.confirmation;
    if (!confirmation) return true;
    const run = this.runs.get(id) ?? {windows:0, admitted:false, threshold};
    run.windows++;
    const recentlyCompeting = confirmation.contextHoldMs !== undefined &&
      this.lastWindowEnd - this.lastCompetingEnd <= confirmation.contextHoldMs;
    const needed = this.lastFamily !== 'other' || recentlyCompeting ? confirmation.familyWindows : confirmation.otherWindows;
    run.admitted ||= run.windows >= needed || supported || score >= Math.min(1, threshold + confirmation.instantMargin);
    this.runs.set(id, run);
    return run.admitted;
  }

  workerError(): void {
    this.fault = true;
    this.recoveryCount = 0;
    this.hits.clear();
    this.clearConfirmation();
    this.spectralPeaks.length = 0;
    this.guardUntil = this.impactUntil = this.spectralUntil = -Infinity;
    this.refresh();
  }

  gainTarget(): Readonly<GainTarget> {
    return this.target;
  }

  private refresh(): void {
    let value = 1;
    let reason: Reason = 'pass';
    if (this.fault) {
      value = this.config.safeLevel;
      reason = 'fault';
    } else {
      for (const [id, hit] of this.hits) {
        const stale = this.now - hit.at >= this.config.holdMs;
        const ended = hit.negative && this.config.detectionEndOffsetMs > 0 &&
          this.now >= hit.endMs - this.config.detectionEndOffsetMs;
        if (stale || ended) {
          this.hits.delete(id);
          continue;
        }
        const rule = this.config.rules[id];
        const level = rule.action === 'mute' ? 0 : rule.level;
        if (level < value || reason === 'pass') {
          value = level;
          reason = `rule:${id}`;
        }
      }
      if (this.guardLevel !== undefined && this.now < this.guardUntil &&
          (reason === 'pass' || this.guardLevel < value)) {
        value = this.guardLevel;
        reason = 'transient';
      }
      if (this.impactLevel !== undefined && this.now < this.impactUntil &&
          (reason === 'pass' || this.impactLevel < value)) {
        value = this.impactLevel;
        reason = 'transient';
      }
      if (this.spectralLevel !== undefined && this.now < this.spectralUntil &&
          (reason === 'pass' || this.spectralLevel < value)) {
        value = this.spectralLevel;
        reason = 'transient';
      }
    }
    if (value === this.target.value && reason === this.target.reason) return;
    const transient = reason === 'transient' || TRANSIENT_IDS.some(id => reason === 'rule:' + id);
    const attack = transient ? this.config.transientGuard.attackMs ?? this.config.attackMs : this.config.attackMs;
    const timeConstantMs = reason === 'fault' || value < this.target.value ? attack :
      value > this.target.value ? this.config.releaseMs : this.target.timeConstantMs;
    this.target = { value, timeConstantMs, reason };
  }
}
