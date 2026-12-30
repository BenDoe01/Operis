/* DOM/HTTP test of admin and GED UI. No external traffic or real credentials. */
const assert = require("node:assert/strict"),
  fs = require("node:fs"),
  path = require("node:path"),
  os = require("node:os"),
  { spawn, spawnSync } = require("node:child_process"),
  { JSDOM, VirtualConsole } = require(process.env.JSDOM_PATH || "jsdom");
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "operis-ui")),
  db = path.join(tmp, "test.sqlite3"),
  root = path.resolve(__dirname, ".."),
  python = process.env.PYTHON || "python3";
const init = spawnSync(
  python,
  [
    "-c",
    "from server import Store; import sys; s=Store(sys.argv[1]); s.add_user('admin','test-admin-passphrase-2027','admin'); s.add_user('utilisateur','test-user-passphrase-2027')",
    db,
  ],
  { cwd: root },
);
assert.equal(init.status, 0, init.stderr?.toString());
const port = 18598,
  base = "http://127.0.0.1:" + port,
  server = spawn(python, ["server.py", "--db", db, "serve", "--port", String(port)], {
    cwd: root,
    stdio: "ignore",
  });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function until(fn, desc) {
  for (let i = 0; i < 120; i++) {
    try {
      if (await fn()) return;
    } catch {}
    await sleep(50);
  }
  throw Error("Timeout " + desc);
}
const auth = (name) =>
  "Basic " +
  Buffer.from(
    name + ":" + (name === "admin" ? "test-admin-passphrase-2027" : "test-user-passphrase-2027"),
  ).toString("base64");
async function open(name) {
  const get = async (p) => {
    const r = await fetch(base + p, { headers: { Authorization: auth(name) } });
    assert.equal(r.status, 200);
    return r.text();
  };
  const i18n = "<script>" + (await get("/i18n.js")) + "</script>";
  const html = (await get("/"))
    .replace('<script src="i18n.js"></script>', () => i18n)
    .replace('<script src="planner.js"></script>', "<script>" + (await get("/planner.js")) + "</script>")
    .replace('<script src="app.js"></script>', "<script>" + (await get("/app.js")) + "</script>");
  const errors = [],
    vc = new VirtualConsole();
  vc.on("jsdomError", (e) => errors.push(e.message));
  const dom = new JSDOM(html, {
    url: base,
    runScripts: "dangerously",
    pretendToBeVisual: true,
    virtualConsole: vc,
    beforeParse(w) {
      w.fetch = (p, o = {}) =>
        fetch(new URL(p, base), { ...o, headers: { ...(o.headers || {}), Authorization: auth(name) } });
      w.structuredClone = structuredClone;
      w.confirm = () => true;
      w.HTMLDialogElement.prototype.showModal = function () {
        this.open = true;
      };
      w.HTMLDialogElement.prototype.close = function () {
        this.open = false;
      };
    },
  });
  const w = dom.window,
    d = w.document,
    $ = (s) => d.querySelector(s),
    text = () =>
      ["#app", "#toast", "#editor[open]"].map((s) => d.querySelector(s)?.textContent || "").join(" ");
  const click = (s) => {
      assert.ok($(s), s);
      $(s).click();
    },
    submit = (s) => $(s).dispatchEvent(new w.Event("submit", { bubbles: true, cancelable: true }));
  await until(() => $("h1"), "startup");
  return { dom, w, d, $, text, click, submit, errors };
}
async function main() {
  await until(async () => (await fetch(base + "/health")).ok, "health");
  const login = await (await fetch(base + "/")).text();
  assert.ok(login.includes('id="login-form"'));
  const adm = await open("admin");
  adm.click('[data-view="admin"]');
  await until(() => adm.text().includes("utilisateur") && adm.$("#admin-create"), "admin list");
  assert.ok(adm.text().includes("Journal d’administration"));
  adm.$("#admin-create input[name=name]").value = "test-extra";
  adm.$("#admin-create input[name=password]").value = "a-new-password-2027";
  adm.submit("#admin-create");
  await until(() => adm.text().includes("test-extra"), "account created");
  assert.deepEqual(adm.errors, []);
  adm.dom.window.close();
  const response = await fetch(base + "/api/spaces", { headers: { Authorization: auth("utilisateur") } });
  const space = (await response.json()).spaces[0].id;
  const upload = await fetch(base + "/api/spaces/" + space + "/upload", {
    method: "POST",
    headers: {
      Authorization: auth("utilisateur"),
      "X-Operis-Request": "1",
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      rev: 0,
      new: { title: "Compte rendu fictif" },
      name: "compte rendu fictif.txt",
      data: "dGVzdA==",
      confirm: true,
    }),
  });
  assert.equal(upload.status, 200);
  const u = await open("utilisateur");
  assert.equal(u.$('[data-view="admin"]'), null);
  u.click('[data-view="docs"]');
  assert.ok(u.text().includes("Compte rendu fictif"));
  u.click('[data-action="doc-layout"][data-layout="grid"]');
  assert.ok(u.$(".document-tile"));
  u.click('[data-action="doc-scope"][data-scope="classify"]');
  assert.ok(u.text().includes("Aucune pièce correspondant"));
  u.click('[data-action="doc-scope"][data-scope="all"]');
  assert.ok(u.$(".document-tile"));
  u.click('[data-action="doc-batch"]');
  assert.ok(u.$("#doc-batch-form"));
  const mockFile = (name, body) => ({
    name,
    size: Buffer.byteLength(body),
    arrayBuffer: async () => Uint8Array.from(Buffer.from(body)).buffer,
  });
  function setBatch() {
    Object.defineProperty(u.$("#doc-batch-form input[type=file]"), "files", {
      configurable: true,
      value: [
        mockFile("questionnaire.txt", "contenu fictif"),
        mockFile("synthese.txt", "autre contenu"),
        mockFile("vide.txt", ""),
      ],
    });
  }
  setBatch();
  u.submit("#doc-batch-form");
  await until(
    () => u.$("#batch-progress")?.textContent.includes("2 déposé(s), 0 déjà présent(s), 1 à vérifier"),
    "batch upload",
  );
  assert.ok(u.text().includes("questionnaire"));
  assert.ok(u.text().includes("synthese"));
  setBatch();
  u.submit("#doc-batch-form");
  await until(
    () => u.$("#batch-progress")?.textContent.includes("0 déposé(s), 2 déjà présent(s), 1 à vérifier"),
    "batch dedup",
  );
  u.click('[data-action="batch-close"]');
  u.click('[data-action="doc-automation"]');
  await until(() => u.$("#automation-form"), "automation panel");
  u.$("#automation-form textarea").value = "Ateliers = questionnaire ; atelier";
  u.submit("#automation-form");
  await until(() => u.text().includes("Paramètres enregistrés."), "rules saved");
  assert.deepEqual(u.errors, []);
  u.dom.window.close();
  console.log(
    "PASS HTTP + DOM : administration, espaces, bibliothèque, import par lot, doublons stricts, fichier vide, filtres et automatisation.",
  );
}
main()
  .catch((e) => {
    console.error(e);
    process.exitCode = 1;
  })
  .finally(() => {
    server.kill();
    fs.rmSync(tmp, { recursive: true, force: true });
  });
