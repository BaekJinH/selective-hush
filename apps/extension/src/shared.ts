import { CLASS_IDS, defaultConfig, sensitivityThreshold, type ClassId, type ClassRule, type EngineConfig, type Reason } from '@selective-hush/engine';

export type Preset = 'startle' | 'chewingOnly' | 'pets' | 'custom';
export const tiers = ['low', 'med', 'high'] as const;
type Tier = typeof tiers[number];
type SettingsRule = ClassRule & { sensitivity: Tier };
export interface Settings {
  peakEnabled?: boolean;
  peakCeiling?: number;
  peakMute?: boolean;
  preset: Preset;
  rules: Record<ClassId, SettingsRule>;
  preDelayMs: number;
  guard: boolean;
  overlay: boolean;
}
export type DuckReason = 'transient' | `rule:${ClassId}`;
export interface FeedbackEvent {
  id: number;
  reason: DuckReason;
  level: number;
  at: number;
  videoTimeSec?: number;
}
export interface Status {
  peakReady?: boolean;
  peakError?: string;
  peakLatencySamples?: number;
  peakReductionDb?: number;
  sampleRate?: number;
  active: boolean;
  reason: Reason;
  last: { reason: Reason; level: number; at: number } | null;
  sessionId?: string;
  bypassed: boolean;
  counts: Partial<Record<ClassId, number>>;
  guardCount: number;
  events: FeedbackEvent[];
  currentEvent: FeedbackEvent | null;
  recoveryUntil: number;
  error?: string;
}
export const idle = (): Status => ({ active: false, reason: 'pass', last: null,
  bypassed: false, counts: {}, guardCount: 0, events: [], currentEvent: null, recoveryUntil:0 });
export function presetRules(preset: Preset) {
  const base = defaultConfig().rules;
  const rules = {} as Settings['rules'];
  for (const id of CLASS_IDS) rules[id] = {...base[id], sensitivity:'med'};
  if (preset === 'pets' || preset === 'chewingOnly') {
    for (const id of CLASS_IDS) {
      rules[id].enabled = preset === 'pets' ? id === 'dog_bark' || id === 'siren' : id === 'chewing';
      if (rules[id].enabled) {
        rules[id].action = preset === 'pets' ? 'reduce' : 'mute';
        rules[id].level = preset === 'pets' ? 0.3 : 0;
      }
    }
  }
  return rules;
}
export function defaults(): Settings {
  return { preset: 'startle', rules: presetRules('startle'), preDelayMs: 0, guard: defaultConfig().transientGuard.enabled, overlay: true };
}
export function sanitize(value?: Partial<Settings>): Settings {
  const s = defaults();
  FAST_PREVIEW: {
    s.peakEnabled = typeof value?.peakEnabled === 'boolean' ? value.peakEnabled : true;
    s.peakMute = value?.peakMute === true;
    const ceiling = value?.peakCeiling;
    s.peakCeiling = typeof ceiling === 'number' && Number.isFinite(ceiling)
      ? Math.min(1, Math.max(0.0625, ceiling)) : 0.25;
  }
  if (!value) return s;
  if (['startle','chewingOnly','pets','custom'].includes(String(value.preset))) s.preset = value.preset!;
  if (typeof value.guard === 'boolean') s.guard = value.guard;
  if (typeof value.overlay === 'boolean') s.overlay = value.overlay;
  if (Number.isFinite(value.preDelayMs)) s.preDelayMs = Math.max(0, Math.min(250, value.preDelayMs!));
  for (const id of CLASS_IDS) {
    const rule = value.rules?.[id];
    if (!rule) continue;
    if (typeof rule.enabled === 'boolean') s.rules[id].enabled = rule.enabled;
    if (rule.action === 'mute' || rule.action === 'reduce') s.rules[id].action = rule.action;
    if (Number.isFinite(rule.level)) s.rules[id].level = Math.min(1, Math.max(0, rule.level));
    // v0.1 saved the old numeric preset. Preserve the user's chosen tier on upgrade.
    let tier: Tier = 'med';
    if (tiers.includes(rule.sensitivity)) tier = rule.sensitivity;
    else if (rule.threshold === 0.3) tier = 'high';
    else if (rule.threshold === 0.6) tier = 'low';
    s.rules[id].sensitivity = tier;
    s.rules[id].threshold = sensitivityThreshold(id, tier);
  }
  return s;
}
export function config(s: Settings): EngineConfig {
  const cfg = defaultConfig();
  cfg.rules = s.rules;
  cfg.transientGuard.enabled = s.guard;
  return cfg;
}
