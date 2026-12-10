import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { configured } from './release-replay.mjs';

export const rules = JSON.parse(await readFile(new URL('./r5-protocol.json', import.meta.url)));

function merge(intervals) {
  const result = [];
  for (const {onsetMs, offsetMs} of [...intervals].sort((a, b) => a.onsetMs - b.onsetMs)) {
    const last = result.at(-1);
    if (last && onsetMs <= last.offsetMs) last.offsetMs = Math.max(last.offsetMs, offsetMs);
    else result.push({onsetMs, offsetMs});
  }
  return result;
}

const length = intervals => intervals.reduce((total, r) => total + r.offsetMs - r.onsetMs, 0);
const inside = (interval, time) => interval.onsetMs <= time && time < interval.offsetMs;

export function review(truth) {
  assert.equal(truth.reviewed, true, 'Missing blind review');
  assert.ok(Number.isFinite(truth.durationMs) && truth.durationMs > 0);
  assert.ok(Array.isArray(truth.events) && Array.isArray(truth.uncertain));
  for (const e of [...truth.events, ...truth.uncertain]) {
    assert.ok(Number.isFinite(e.onsetMs) && Number.isFinite(e.offsetMs) &&
      e.onsetMs >= 0 && e.onsetMs < e.offsetMs && e.offsetMs <= truth.durationMs, 'Bad label bounds');
  }
  assert.ok(truth.events.every(e => rules.targetClasses.includes(e.id)), 'Unknown target label');
  const excluded = merge([...truth.events, ...truth.uncertain]);
  const unknown = merge(truth.uncertain);
  return {excluded, cleanMs:truth.durationMs - length(excluded), uncertainMs:length(unknown)};
}

function overlap(a, b) {
  return Math.max(0, Math.min(a.offsetMs, b.offsetMs) - Math.max(a.onsetMs, b.onsetMs));
}

export function scoreStarts(episodes, truth) {
  const {excluded, cleanMs, uncertainMs} = review(truth);
  const byCause = {guard:0, classifier:0, fault:0};
  const byReason = {};
  let matched = 0, unknown = 0, wrongReason = 0, longestMs = 0, cleanReducedMs = 0;
  for (const e of episodes) {
    const labels = truth.events.filter(i => inside(i, e.onsetMs));
    if (truth.uncertain.some(i => inside(i, e.onsetMs))) unknown++;
    else if (labels.length) {
      matched++;
      if (e.reason.startsWith('rule:') && !labels.some(i => 'rule:' + i.id === e.reason)) wrongReason++;
    } else {
      const cause = e.reason === 'transient' ? 'guard' : e.reason.startsWith('rule:') ? 'classifier' : 'fault';
      byCause[cause]++;
      byReason[e.reason] = (byReason[e.reason] || 0) + 1;
    }
    const duration = e.offsetMs - e.onsetMs;
    longestMs = Math.max(longestMs, duration);
    cleanReducedMs += duration - excluded.reduce((total, i) => total + overlap(e, i), 0);
  }
  const falseStarts = byCause.guard + byCause.classifier + byCause.fault;
  return {durationMs:truth.durationMs, cleanMs, uncertainMs, matched, unknown, wrongReason,
    falseStarts, byCause, byReason, cleanReducedMs, longestMs, totalStarts:episodes.length,
    per10min:cleanMs > 0 ? falseStarts * 600000 / cleanMs : null};
}

// Every engine gets its own version of GuardAnalyzer, but receives the same native windows.
export function versionRow(core, row) {
  const analyzer = new core.GuardAnalyzer();
  const ticks = row.ticks.map(t => {
    const features = [];
    analyzer.push(t.block, row.rate, t.start, frame => features.push(frame));
    return {...t, features};
  });
  return {...row, ticks};
}

export function wetTimeline(core, row, enabledIds, guard = true, collectDuty = false) {
  const engine = new core.Engine(configured(core, enabledIds, guard));
  const episodes = [];
  let wet = 1, di = 0, active = null;
  let onsetWet = null, firstEndpointMs = null, firstNewEndpointMs = null;
  let commandedAtMs = null;
  let atTargetMs = 0, reducedMs = 0;
  for (const t of row.ticks) {
    const target = engine.gainTarget();
    if (target.value < 0.95) commandedAtMs ??= t.start;
    else commandedAtMs = null;
    const gainAfter = ms => target.value + (wet - target.value) * Math.exp(-ms / target.timeConstantMs);
    if (collectDuty) {
      const start = Math.max(row.onsetMs,t.start), end = Math.min(row.offsetMs,t.end);
      if (end > start) {
        const a = gainAfter(start-t.start), b = gainAfter(end-t.start);
        // Integrate the monotone gain curve within this command, clipping both event edges.
        const timeBelow = threshold => {
          if (Math.max(a,b) <= threshold) return end-start;
          if (Math.min(a,b) >= threshold) return 0;
          const crossing = -target.timeConstantMs*Math.log((threshold-target.value)/(a-target.value));
          return b < a ? end-start-crossing : crossing;
        };
        atTargetMs += timeBelow(.20);
        reducedMs += timeBelow(.95);
      }
    }
    if (t.start <= row.onsetMs && row.onsetMs < t.end) onsetWet = gainAfter(row.onsetMs - t.start);
    wet = gainAfter(t.end - t.start);
    if (!active && wet < 0.95) {
      active = {onsetMs:t.end, offsetMs:row.durationMs, reason:target.reason, commandedAtMs};
      assert.notEqual(target.reason, 'pass', 'Start without reduction command');
      episodes.push(active);
    }
    if (active && wet >= 0.95) {
      active.offsetMs = t.end;
      active = null;
    }
    if (wet <= 0.20 && t.end >= row.onsetMs && t.end <= row.offsetMs) {
      firstEndpointMs ??= t.end;
      if (onsetWet !== null && onsetWet >= 0.95 && active?.commandedAtMs != null &&
          active.commandedAtMs >= row.onsetMs) firstNewEndpointMs ??= t.end;
    }
    engine.pushAnalyzedFrames(t.features, t.start, t.end);
    while (di < row.detections.length && row.detections[di].arrives <= t.end) {
      engine.pushDetection(row.detections[di++]);
    }
  }
  return {episodes, onsetWet, firstEndpointMs, firstNewEndpointMs, atTargetMs, reducedMs};
}

export function sumScenes(rows) {
  const totals = {durationMs:0, cleanMs:0, uncertainMs:0, cleanReducedMs:0, falseStarts:0,
    matched:0, unknown:0, wrongReason:0, totalStarts:0};
  const byCause = {guard:0, classifier:0, fault:0}, byReason = {};
  for (const row of rows) {
    for (const key of Object.keys(totals)) totals[key] += row[key];
    for (const [key, value] of Object.entries(row.byCause)) byCause[key] += value;
    for (const [key, value] of Object.entries(row.byReason)) byReason[key] = (byReason[key] || 0) + value;
  }
  return {...totals, byCause, byReason, longestMs:Math.max(0, ...rows.map(r => r.longestMs)),
    per10min:totals.cleanMs > 0 ? totals.falseStarts * 600000 / totals.cleanMs : null};
}
