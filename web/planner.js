/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 *
 * Operis: interval merge adapted from Cal.diy (MIT), Copyright
 * (c) 2020-present Cal.com, Inc. See licences/Cal-diy-MIT.md.
 */
                                                                
                                                                                           
const parseTime = (input        )                     => {
  if (!/^\d{2}:\d{2}$/.test(input)) return undefined;
  const [h, m] = input.split(":").map(Number);
  return h >= 0 && h < 24 && m >= 0 && m < 60 ? h * 60 + m : undefined;
};
const formatTime = (minutes        ) =>
  `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;

// Adaptation of Cal.diy mergeOverlappingDateRanges: minutes instead of DateRange,
// copies input before sorting, handles touching half-open intervals.
function mergeIntervals(dateRanges                     )             {
  const ranges = [...dateRanges].sort((a, b) => a.start - b.start);
  const merged             = [];
  let current = ranges[0];
  if (!current) return [];
  for (let i = 1; i < ranges.length; i++) {
    const next = ranges[i];
    if (current.start <= next.start && current.end >= next.start) {
      current = { start: current.start, end: Math.max(current.end, next.end) };
    } else {
      merged.push(current);
      current = next;
    }
  }
  merged.push(current);
  return merged;
}
function valid(value          )          {
  return Number.isInteger(value.start) && Number.isInteger(value.end) &&
    value.start >= 0 && value.end <= 1440 && value.start < value.end;
}
function planDay(window          , busy                     , duration        , margin        , step = 15)       {
  if (!valid(window) || busy.some((r) => !valid(r)) || !Number.isInteger(duration) ||
      duration < 1 || duration > 1440 || !Number.isInteger(margin) || margin < 0 || margin > 240 ||
      !Number.isInteger(step) || step < 1 || step > 1440) throw new RangeError("Invalid same-day planning inputs");
  const blocked = mergeIntervals(
    busy.map((r) => ({ start: Math.max(window.start, r.start - margin), end: Math.min(window.end, r.end + margin) }))
        .filter((r) => r.start < r.end)
  );
  const free             = [];
  let cursor = window.start;
  for (const r of blocked) {
    if (cursor < r.start) free.push({ start: cursor, end: r.start });
    cursor = Math.max(cursor, r.end);
  }
  if (cursor < window.end) free.push({ start: cursor, end: window.end });
  const suggestions             = [];
  for (const r of free) {
    for (let t = Math.ceil(r.start / step) * step; t + duration <= r.end; t += step) {
      suggestions.push({ start: t, end: t + duration });
    }
  }
  return { free, suggestions, availableMinutes: free.reduce((n, r) => n + r.end - r.start, 0) };
}

 globalThis.OperisPlanner={parseTime,formatTime,mergeIntervals,planDay};
