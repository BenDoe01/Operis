/* Integration test with jsdom; use JSDOM_PATH=<node_modules/jsdom> or install jsdom 23.2.0. */
const assert = require("node:assert/strict"),
  fs = require("node:fs"),
  path = require("node:path"),
  { spawn } = require("node:child_process"),
  os = require("node:os");
const { JSDOM, VirtualConsole } = require(process.env.JSDOM_PATH || "jsdom");
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "operis-ui-")),
  project = path.resolve(__dirname, ".."),
  db = path.join(tmp, "test.sqlite3"),
  auth = "Basic " + Buffer.from("tester:fictional-passphrase-2027").toString("base64");
const python = process.env.PYTHON || "python3";
const init = require("node:child_process").spawnSync(
  python,
  [
    "-c",
    "from server import Store; import sys; Store(sys.argv[1]).add_user('tester','fictional-passphrase-2027')",
    db,
  ],
  { cwd: project },
);
assert.equal(init.status, 0, init.stderr?.toString());
const port = 18595,
  base = "http://127.0.0.1:" + port,
  server = spawn(python, ["server.py", "--db", db, "serve", "--port", String(port)], {
    cwd: project,
    stdio: ["ignore", "pipe", "pipe"],
  });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function waitFor(fn, desc) {
  for (let i = 0; i < 100; i++) {
    if (await fn()) return;
    await sleep(40);
  }
  throw Error("Timeout: " + desc);
}
async function main() {
  await waitFor(async () => {
    try {
      return (await fetch(base + "/health")).ok;
    } catch {
      return false;
    }
  }, "server startup");
  const get = async (p) => {
    let r = await fetch(base + p, { headers: { Authorization: auth } });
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
      w.fetch = (p, opts = {}) =>
        fetch(new URL(p, base), { ...opts, headers: { ...(opts.headers || {}), Authorization: auth } });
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
    d = w.document;
  const $ = (s) => d.querySelector(s),
    text = () =>
      ["#app", "#toast", "#editor[open]"].map((s) => d.querySelector(s)?.textContent || "").join(" ");
  const click = (s) => {
    const b = $(s);
    assert.ok(b, s);
    b.click();
  };
  const set = (s, v) => {
    const a = $(s);
    assert.ok(a, s);
    a.value = v;
    a.dispatchEvent(new w.Event("change", { bubbles: true }));
  };
  const submit = (s) => {
    const f = $(s);
    assert.ok(f, s);
    f.dispatchEvent(new w.Event("submit", { bubbles: true, cancelable: true }));
  };
  const nav = (v) => click('[data-action="nav"][data-view="' + v + '"]');
  const save = async () => {
    submit("#edit-form");
    await waitFor(
      () => {
        if ($("#editor-error").textContent) throw Error($("#editor-error").textContent);
        return !$("#editor").open;
      },
      "save: " + errors.join(";"),
    );
  };
  try {
    await waitFor(() => $("h1")?.textContent === "Aujourd’hui", "initial render");
    set("#quick input", "Action fictive");
    submit("#quick");
    await waitFor(() => text().includes("Action fictive"), "quick task");
    click('[data-action="guided-toggle"]');
    await waitFor(() => $(".guided-more"), "guided mode");
    assert.ok($(".guided-focus"));
    click('[data-action="guided-toggle"]');
    await waitFor(() => !$(".guided-more"), "normal mode");
    nav("inbox");
    assert.ok(text().includes("Action fictive"));
    click(".record-main");
    set("#edit-form select[name=status]", "todo");
    await save();
    nav("projects");
    click('[data-kind="project"]');
    set("#edit-form input[name=title]", "Projet fictif");
    await save();
    click(".project");
    assert.equal($("h1").textContent, "Projet fictif");
    assert.ok(text().includes("Reprendre le dossier"));
    click('[data-action="review-project"]');
    await waitFor(
      () => text().includes("Dernière revue") && !$('[data-action="review-project"]').disabled,
      "project review",
    );
    click('[data-kind="task"][data-project]');
    set("#edit-form input[name=title]", "Préparer dossier");
    set("#edit-form input[name=due]", "2027-01-05");
    set("#edit-form textarea[name=step_text]", "Lire le dossier\nPréparer la note");
    await save();
    assert.ok(text().includes("Préparer dossier"));
    assert.ok($("#template-form"));
    submit("#template-form");
    await waitFor(() => text().includes("Vérifier la recevabilité"), "template import");
    click('[data-kind="document"][data-project]');
    set("#edit-form input[name=title]", "Pièce test");
    set("#edit-form input[name=location]", "NAS / fictif.docx");
    await save();
    assert.ok(text().includes("Pièce test"));
    click('[data-kind="note"][data-project]');
    set("#edit-form input[name=title]", "Note fictive");
    set("#edit-form textarea[name=body]", "Texte de contrôle");
    await save();
    nav("agenda");
    click('[data-action="agenda-mode"][data-mode="week"]');
    assert.equal($('[data-action="agenda-mode"][data-mode="week"]').getAttribute("aria-pressed"), "true");
    click('[data-action="agenda-mode"][data-mode="day"]');
    click('[data-kind="event"]');
    set("#edit-form input[name=title]", "Réunion fictive");
    set("#edit-form input[name=start]", "10:00");
    set("#edit-form input[name=end]", "11:00");
    await save();
    const task = [...d.querySelectorAll("#planner-form select option")].find((x) =>
      x.textContent.includes("Préparer dossier"),
    );
    assert.ok(task);
    set("#planner-form select[name=task]", task.value);
    submit("#planner-form");
    assert.ok($("#planner-result").textContent.includes("disponibles"));
    click("[data-action=book]");
    await waitFor(
      () =>
        $(".agenda-line .event") &&
        [...d.querySelectorAll(".agenda-line")].some((x) => x.textContent.includes("Préparer dossier")),
      "plan booking",
    );
    set("#search input", "Pièce test");
    submit("#search");
    assert.equal($("h1").textContent, "Recherche");
    assert.ok(text().includes("Pièce test"));
    click(".record-main");
    click('[data-action="archive"]');
    await waitFor(() => !$("#editor").open, "archive");
    nav("settings");
    set('#prefs select[name="theme"]', "contrast");
    submit("#prefs");
    await waitFor(() => d.documentElement.dataset.theme === "contrast", "contrast theme");
    click('[data-action="restore"]');
    await waitFor(() => !$('[data-action="restore"]'), "restore");
    click('[data-action="space-new"]');
    set("#edit-form input[name=name]", "Autre espace");
    await save();
    assert.ok(!text().includes("Préparer dossier"));
    const options = [...$("#space-select").options];
    assert.equal(options.length, 2);
    set("#space-select", options[0].value);
    await waitFor(
      () => $("#space-select").value === options[0].value && text().includes("Action fictive"),
      "switch back",
    );
    nav("journal");
    assert.ok(text().includes("Création · Projet fictif"));
    nav("settings");
    click('[data-action="integrations"]');
    await waitFor(() => text().includes("NAS partagé") && text().includes("Gemini"), "integration status");
    assert.ok(text().includes("Désactivé"));
    assert.deepEqual(errors, []);
    console.log(
      "PASS HTTP + DOM : création rapide, qualification, projet, tâche, document, note, rendez-vous, créneau, recherche, archive/restauration, isolement des espaces, journal, écran Intégrations, revue de dossier, procédure, semaine, contraste, mode guidé et étapes.",
    );
  } finally {
    dom.window.close();
  }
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
