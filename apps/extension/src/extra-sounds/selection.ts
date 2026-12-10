export interface ExtraSelection {
  indices: number[];
  level: number;
}

export function normalizeSelection(value: unknown): ExtraSelection {
  const raw = value as Partial<ExtraSelection> | null;
  const indices = Array.isArray(raw?.indices) ? raw.indices : [];
  const level = raw?.level;
  return {
    indices: [...new Set(indices.filter(i => Number.isInteger(i) && i >= 0 && i < 521))],
    level: typeof level === 'number' && Number.isFinite(level) ? Math.min(1, Math.max(0, level)) : 0.15,
  };
}
