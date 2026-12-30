const { JSDOM, VirtualConsole } = require(process.env.JSDOM_PATH || "jsdom"),
  fs = require("node:fs"),
  path = require("node:path"),
  assert = require("node:assert/strict");
const vc = new VirtualConsole(),
  errors = [];
vc.on("jsdomError", (e) => errors.push(e.message));
let d = new JSDOM(fs.readFileSync(path.resolve(__dirname, "../demo.html"), "utf8"), {
  url: "http://example.test/",
  runScripts: "dangerously",
  pretendToBeVisual: true,
  virtualConsole: vc,
  beforeParse(w) {
    w.structuredClone = structuredClone;
    w.confirm = () => true;
    w.HTMLDialogElement.prototype.showModal = function () {
      this.open = true;
    };
    w.HTMLDialogElement.prototype.close = function () {
      this.open = false;
    };
    w.fetch = () => {
      throw Error("unexpected network call");
    };
  },
});
(async () => {
  let q = (s) => d.window.document.querySelector(s),
    wait = () => new Promise((r) => setTimeout(r, 80));
  await wait();
  assert.equal(q("h1").textContent, "Aujourd’hui");
  assert.ok(q("body").textContent.includes("Préparer la note de synthèse"));
  q("#quick input").value = "Test autonome";
  q("#quick").dispatchEvent(new d.window.Event("submit", { bubbles: true, cancelable: true }));
  await wait();
  assert.ok(q("body").textContent.includes("Test autonome"));
  let saved = JSON.parse(d.window.localStorage.getItem("operis-demo-v2"));
  assert.ok(saved.spaces[0].records.some((r) => r.title === "Test autonome"));
  assert.deepEqual(errors, []);
  console.log("PASS : démo autonome, jeu fictif, saisie, sauvegarde navigateur, aucun appel réseau.");
  d.window.close();
})().catch((e) => {
  console.error(e);
  d.window.close();
  process.exitCode = 1;
});
