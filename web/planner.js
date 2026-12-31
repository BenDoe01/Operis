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

// Pure workload projection: no additional records and no writes to the workspace.
function workload(state, anchor, mode, today) {
  const d = new Date(anchor+"T12:00:00Z");
  if (!Number.isFinite(+d) || d.getUTCFullYear()<1900 || d.getUTCFullYear()>2100 || !["day","week","month","year"].includes(mode)) throw new RangeError("Invalid period");
  const iso = x => x.toISOString().slice(0,10);
  const shift = (s,n) => {const x=new Date(s+"T12:00:00Z"); x.setUTCDate(x.getUTCDate()+n); return iso(x);};
  const year=d.getUTCFullYear(), month=d.getUTCMonth();
  const start = mode==="day"?anchor:mode==="week"?shift(anchor,-((d.getUTCDay()+6)%7)):mode==="month"?iso(new Date(Date.UTC(year,month,1,12))):year+"-01-01";
  const end = mode==="day"?start:mode==="week"?shift(start,6):mode==="month"?iso(new Date(Date.UTC(year,month+1,0,12))):year+"-12-31";
  const records = state.records.filter(r=>!r.archived);
  const by = new Map(records.map(r=>[r.id,r]));
  const events = records.filter(r=>r.kind==="event");
  const tasks = records.filter(r=>r.kind==="task");
  const eligible = t => ["todo","doing"].includes(t.status) && (!t.project || by.get(t.project)?.status==="doing");
  const minutes = e => ({start:e.all_day?0:parseTime(e.start),end:e.all_day?1440:parseTime(e.end)});
  const total = ranges => mergeIntervals(ranges.filter(valid)).reduce((n,r)=>n+r.end-r.start,0);
  const reservations=new Map();
  for (const e of events) if (e.task && !e.all_day && e.date>=today) {
    const key=e.task+"|"+e.date;
    const a=reservations.get(key)||[]; a.push(minutes(e)); reservations.set(key,a);
  }
  const future=new Map();
  for (const [key,ranges] of reservations) {
    const id=key.split("|")[0]; future.set(id,(future.get(id)||0)+total(ranges));
  }
  const planned = new Map(), days=[];
  let capacity=0, free=0, googleDays=0, reserved=0;
  const window={start:parseTime(state.prefs.start),end:parseTime(state.prefs.end)};
  for(let day=start;day<=end;day=shift(day,1)){
    const onDay=events.filter(e=>e.date<=day && (e.end_date||e.date)>=day);
    const snap=state.calendar_busy?.[day];
    const intervals=onDay.filter(e=>e.busy!==false && !(snap && e.external?.provider==="calendar")).map(minutes).filter(valid);
    if(snap) {googleDays++; for(const [a,b] of snap.ranges||[]) if(valid({start:a,end:b})) intervals.push({start:a,end:b});}
    const workday=![0,6].includes(new Date(day+"T12:00:00Z").getUTCDay());
    const nominal=workday&&valid(window)?window.end-window.start:0;
    const available=nominal?planDay(window,intervals,1440,state.prefs.margin||0).availableMinutes:0;
    let bookedDay=0;
    const linked=onDay.filter(e=>e.task&&!e.all_day);
    for(const id of new Set(linked.map(e=>e.task))){
      const n=total(linked.filter(e=>e.task===id).map(minutes));
      planned.set(id,(planned.get(id)||0)+n);
    }
    bookedDay=total(linked.map(minutes)); // overlapping reservations count once in calendar occupancy
    reserved+=bookedDay; capacity+=nominal; free+=available;
    days.push({date:day,nominal,available,booked:bookedDay,google:!!snap});
  }
  const rows=tasks.map(t=>{
    const actual=Number.isInteger(t.actual_minutes)?t.actual_minutes:null;
    const estimate=Number.isInteger(t.duration)?t.duration:null;
    const futureBooked=future.get(t.id)||0;
    const remaining=estimate===null?null:Math.max(0,estimate-(actual??0)-futureBooked);
    const bucket=!eligible(t)?"inactive":!t.due?"undated":t.due<start?"backlog":t.due<=end?"due":"later";
    return {id:t.id,project:t.project,bucket,estimate,actual,futureBooked,remaining,planned:planned.get(t.id)||0};
  });
  const due=rows.filter(r=>r.bucket==="due"), backlog=rows.filter(r=>r.bucket==="backlog"), undated=rows.filter(r=>r.bucket==="undated");
  const sum=(rs,k)=>rs.reduce((n,r)=>n+(r[k]??0),0);
  return {start,end,days,rows,capacity,free,reserved,googleDays,due,backlog,undated,remaining:sum(due,"remaining"),unknown:due.filter(r=>r.estimate===null).length};
}
globalThis.OperisPlanner.workload=workload;
