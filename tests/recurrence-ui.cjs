const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const app = fs.readFileSync(path.join(__dirname,"../web/app.js"),"utf8");
const start = app.indexOf("function recurrenceAudit(");
const end = app.indexOf("function recurrenceCard(",start);
assert(start >= 0 && end > start);
const audit = vm.runInNewContext(app.slice(start,end)+"\nrecurrenceAudit");
const old = [
  {id:"a",kind:"task",repeat:"daily",due:"2030-05-04",series_next:"b",status:"done"},
  {id:"b",kind:"task",repeat:"daily",due:"2030-05-03",archived:true},
];
assert.equal(audit(old).length,1);
assert.equal(audit(old)[0].members.length,2);
assert.equal(audit(old.map(r=>({...r,series_stopped:true})))[0].stopped,true);
const stable = [
  {id:"a",kind:"task",repeat:"daily",series_id:"s",occurrence_date:"2030-05-04",due:"2030-05-07",series_next:"b"},
  {id:"b",kind:"task",repeat:"daily",series_id:"s",occurrence_date:"2030-05-05",due:"2030-05-05"},
];
assert.equal(audit(stable).length,0);
assert.equal(audit([...stable,{...stable[1],id:"c",archived:true}]).length,1);
assert.equal(audit([{...stable[0],series_next:"missing"}]).length,1);
console.log("UI audit: archived history, backwards links, stable occurrence, duplicate and missing link OK");
