const assert=require("node:assert/strict");
require("../web/planner.js");
const base={prefs:{start:"09:00",end:"17:00",margin:0},records:[
{id:"p",kind:"project",status:"doing"},
{id:"blocked",kind:"project",status:"suspended"},
{id:"t",kind:"task",project:"p",status:"todo",duration:180,actual_minutes:30,due:"2027-01-05"},
{id:"x",kind:"task",project:"blocked",status:"todo",duration:900,due:"2027-01-05"},
{id:"u",kind:"task",project:"p",status:"todo",duration:null,due:"2027-01-05"},
{id:"past",kind:"task",project:"p",status:"todo",duration:60,due:"2026-12-30"},
{id:"undated",kind:"task",status:"todo",duration:30},
{kind:"event",task:"t",date:"2027-01-05",start:"09:00",end:"10:00"},
{kind:"event",task:"t",date:"2027-01-05",start:"09:30",end:"10:30"},
{kind:"event",date:"2027-01-06",end_date:"2027-01-07",all_day:true,start:"00:00",end:"24:00"},
],calendar_busy:{"2027-01-05":{ranges:[[540,630]]}}};
const before=JSON.stringify(base);
const w=OperisPlanner.workload(base,"2027-01-05","week","2027-01-04");
assert.equal(w.start,"2027-01-04");assert.equal(w.end,"2027-01-10");
assert.equal(w.capacity,2400);assert.equal(w.free,1350);
assert.equal(w.reserved,90);assert.equal(w.remaining,60);
assert.equal(w.unknown,1);assert.equal(w.backlog.length,1);assert.equal(w.undated.length,1);
assert.equal(w.rows.find(r=>r.id==="x").bucket,"inactive");
assert.equal(w.googleDays,1);assert.equal(JSON.stringify(base),before);
assert.equal(OperisPlanner.workload(base,"2028-02-20","month","2027-01-04").days.length,29);
assert.equal(OperisPlanner.workload(base,"2028-02-20","year","2027-01-04").days.length,366);
console.log("Workload: periods, overlap, absence, unknown estimate, blocked action and immutable projection OK");
