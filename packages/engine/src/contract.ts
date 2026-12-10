import calibration from './calibration.json';
import { GUARD_DEFAULT_ON } from './release-policy';

export const CLASS_IDS = [
  'scream', 'gunshot', 'explosion', 'chewing', 'dog_bark', 'siren', 'baby_cry', 'glass_break',
] as const;

export type ClassId = typeof CLASS_IDS[number];
export const TRANSIENT_IDS = ['scream', 'gunshot', 'explosion', 'glass_break'] as const;
export type TopFamily = 'speech' | 'music' | 'other';
export type Sensitivity = 'low' | 'med' | 'high';
export interface Detection {
  tStartMs: number;
  tEndMs: number;
  scores: Partial<Record<ClassId, number>>;
  topFamily?: TopFamily;
}
export interface ClassRule {
  enabled: boolean;
  action: 'mute' | 'reduce';
  level: number;
  threshold: number;
}
export interface EngineConfig {
  rules: Record<ClassId, ClassRule>;
  transientGuard: {
    enabled: boolean;
    riseDb: number;
    hfRatio: number;
    minDbfs: number;
    holdUntilClassifiedMs: number;
    impact?: {minDbfs:number; riseDb:number; corroboration?:{localRiseDb:number; highRiseDb:number}};
    spectralImpulse?: {minDbfs:number; immediateShare:number; decayShare?:number; decayDb?:number;
      loud?:{minDbfs:number; share:number}};
    contextEvidence?: {brightHighRiseDb:number; impactNovelShare:number};
    attackMs?: number;
  };
  confirmation?: {otherWindows:number; familyWindows:number; instantMargin:number; maxGapMs:number;
    contextHoldMs?:number; priorSupport?:{fraction:number; required:number; contextOnly?:boolean}};
  attackMs: number;
  holdMs: number;
  detectionEndOffsetMs: number;
  releaseMs: number;
  safeLevel: number;
}
export type Reason = 'pass' | `rule:${ClassId}` | 'transient' | 'fault';
export interface GainTarget {
  value: number;
  timeConstantMs: number;
  reason: Reason;
}

export function sensitivityThreshold(id: ClassId, sensitivity: Sensitivity): number {
  const med = calibration.med[id];
  if (sensitivity === 'med') return med;
  const offset = sensitivity === 'low' ? 0.10 : -0.10;
  return Math.max(0.05, Math.min(0.9, Number((med + offset).toFixed(8))));
}

export function defaultConfig(): EngineConfig {
  const stored = calibration as typeof calibration & {
    spectralImpulse?: EngineConfig['transientGuard']['spectralImpulse'];
    contextEvidence?: EngineConfig['transientGuard']['contextEvidence'];
    confirmation: NonNullable<EngineConfig['confirmation']>;
  };
  const startle = new Set<ClassId>(TRANSIENT_IDS);
  const rules = {} as Record<ClassId, ClassRule>;
  for (const id of CLASS_IDS) {
    rules[id] = { enabled: startle.has(id), action: 'reduce', level: 0.15, threshold: sensitivityThreshold(id, 'med') };
  }
  return {
    rules,
    transientGuard: {
      enabled: GUARD_DEFAULT_ON, riseDb: calibration.riseDb, hfRatio: calibration.hfRatio,
      minDbfs: calibration.minDbfs, holdUntilClassifiedMs: 1100,
      impact: {...calibration.impact, corroboration:{...calibration.impact.corroboration}}, attackMs: calibration.transientAttackMs,
      ...(stored.spectralImpulse && {spectralImpulse:{...stored.spectralImpulse,
        ...(stored.spectralImpulse.loud && {loud:{...stored.spectralImpulse.loud}})}}),
      ...(stored.contextEvidence && {contextEvidence:{...stored.contextEvidence}}),
    },
    confirmation: {...stored.confirmation,
      ...(stored.confirmation.priorSupport && {priorSupport:{...stored.confirmation.priorSupport}})},
    attackMs: 15,
    holdMs: calibration.holdMs,
    detectionEndOffsetMs: calibration.detectionEndOffsetMs,
    releaseMs: 300,
    safeLevel: 0.2,
  };
}
