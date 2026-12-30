import type { Row } from "./state";

// 支持单步用量与客户端累计读数。按后一次读数的上报时刻归组，不假设每秒消耗相同。
export function tokenPeriods(
  samples: Row[],
  minutes: number,
  from = -Infinity,
  to = Infinity,
) {
  const groups = new Map<number, Row>();
  let total = 0,
    count = 0,
    baselines = 0;
  for (const [i, s] of samples.entries()) {
    if (s.ts < from || s.ts >= to) continue;
    const local = new Date(s.ts * 1000);
    const boundary =
      Math.floor(s.ts / 60) * 60 - (local.getMinutes() % minutes) * 60;
    const start = Math.max(from, boundary);
    const row = groups.get(start) ?? {
      start,
      end: Math.min(to, boundary + minutes * 60),
      total: 0,
      input: 0,
      output: 0,
      cached: 0,
      count: 0,
      baselines: 0,
      cross: false,
    };
    groups.set(start, row);
    const prev = samples[i - 1];
    // 单步用量直接归入上报时段，不能再减去上一条。
    if (s.increment) {
      row.id = s.id;
      total += s.increment.total;
      row.total += s.increment.total;
      row.count++;
      count++;
      for (const k of ["input", "output", "cached"])
        row[k] =
          row[k] == null || s.increment[k] == null
            ? null
            : row[k] + s.increment[k];
      continue;
    }
    if (s.delta == null || !prev) {
      baselines++;
      row.baselines++;
      continue;
    }
    if (prev.ts < start) row.cross = true;
    row.id = s.id;
    row.total += s.delta;
    total += s.delta;
    count++;
    row.count++;
    // 分项只要少一次读数就标为未知，避免把不完整的缓存或输入展示成整段合计。
    for (const k of ["input", "output", "cached"]) {
      if (row[k] == null || s[k] == null || prev[k] == null || s[k] < prev[k])
        row[k] = null;
      else row[k] += s[k] - prev[k];
    }
  }
  return { total, count, baselines, rows: [...groups.values()].reverse() };
}
