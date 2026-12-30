/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import "../web/planner.js";
const {mergeIntervals,planDay,parseTime,formatTime}=globalThis.OperisPlanner;
test("strict time parsing and formatting", () => {
  assert.equal(parseTime("09:15"), 555);
  assert.equal(parseTime("24:00"), undefined);
  assert.equal(parseTime("09:60"), undefined);
  assert.equal(parseTime("9:00"), undefined);
  assert.equal(formatTime(555), "09:15");
});
test("merge overlapping/touching intervals without modifying original order", () => {
  const given = [{start:30,end:60},{start:10,end:40},{start:60,end:90}];
  const before=structuredClone(given);
  assert.deepEqual(mergeIntervals(given), [{start:10,end:90}]);
  assert.deepEqual(given,before);
  assert.deepEqual(mergeIntervals([]),[]);
});
test("buffer, clip, and calculate only suitable slots", () => {
  const result=planDay({start:540,end:1020},[{start:720,end:780}],60,15);
  assert.deepEqual(result.free,[{start:540,end:705},{start:795,end:1020}]);
  assert.equal(result.availableMinutes,390);
  assert.equal(result.suggestions.length,20);
  assert.ok(result.suggestions.every(s=>s.end-s.start===60 && (s.end<=705 || s.start>=795)));
});
test("outside-day events with margins applied and clipped",()=>{
  const result=planDay({start:540,end:600},[{start:510,end:535}],15,15);
  assert.deepEqual(result.free,[{start:550,end:600}]);
  assert.equal(result.suggestions[0].start,555);
});
test("no fit and fully occupied window",()=>{
  assert.equal(planDay({start:540,end:600},[],90,0).suggestions.length,0);
  assert.deepEqual(planDay({start:540,end:600},[{start:530,end:610}],15,0),{free:[],suggestions:[],availableMinutes:0});
});
test("invalid inputs rejected",()=>{
  assert.throws(()=>planDay({start:600,end:540},[],30,0),RangeError);
  assert.throws(()=>planDay({start:540,end:600},[],0,0),RangeError);
  assert.throws(()=>planDay({start:540,end:600},[{start:590,end:560}],30,0),RangeError);
  assert.throws(()=>planDay({start:540,end:600},[],30,-1),RangeError);
});
test("deterministic and no overlaps across 100 synthetic cases",()=>{
  for(let i=0;i<100;i++){
    const busy=[{start:600+i,end:640+i},{start:685,end:720}];
    const x=planDay({start:540,end:1020},busy,45,10),y=planDay({start:540,end:1020},busy,45,10);
    assert.deepEqual(x,y);
    for(const slot of x.suggestions){
      assert.ok(slot.start>=540&&slot.end<=1020&&busy.every(b=>slot.end<=b.start-10||slot.start>=b.end+10));
    }
  }
});
