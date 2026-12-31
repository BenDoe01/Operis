/* Operis, AGPL-3.0-only. External adapters opt-in. */
"use strict";
const $ = (s) => document.querySelector(s),
  root = $("#app"),
  dialog = $("#editor"),
  form = $("#edit-form"),
  fields = $("#editor-fields");
const demo = document.documentElement.dataset.demo === "1" || location.protocol === "file:";
const esc = (v) =>
  String(v ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
const uid = () =>
  globalThis.crypto?.randomUUID?.().replaceAll("-", "") ||
  Array.from({ length: 32 }, () => Math.floor(Math.random() * 16).toString(16)).join("");
const iso = (d = new Date()) =>
  [d.getFullYear(), String(d.getMonth() + 1).padStart(2, "0"), String(d.getDate()).padStart(2, "0")].join(
    "-",
  );
const dayPlus = (date, n) => {
  const d = new Date(date + "T12:00:00");
  d.setDate(d.getDate() + n);
  return iso(d);
};
const niceDate = (s, opts = { day: "numeric", month: "short" }) =>
  s ? new Date(s + "T12:00:00").toLocaleDateString(OperisLocale.locale, opts) : "";
const today = iso();
const csvStatus = {
  inbox: "Réception",
  todo: "À faire",
  doing: "En cours",
  waiting: "En attente",
  done: "Terminé",
};
let version = "1.4.0-rc1",
  statusNames,
  kindNames,
  nav,
  serviceNames;
function applyLanguage(code) {
  OperisLocale.set(code);
  statusNames = {
    inbox: L("Réception"),
    todo: L("À faire"),
    doing: L("En cours"),
    waiting: L("En attente"),
    done: L("Terminé"),
    suspended: L("Suspendu"),
    cancelled: L("Annulé"),
    not_applicable: L("Sans objet"),
  };
  kindNames = {
    task: L("Tâche"),
    project: L("Projet"),
    note: "Note",
    document: "Document",
    event: L("Agenda"),
    decision: L("Décision"),
    contact: "Contact",
  };
  nav = [
    ["today", L("Aujourd’hui"), "sun"],
    ["inbox", L("Réception"), "inbox"],
    ["projects", L("Projets"), "folder"],
    ["tasks", L("Tâches"), "check"],
    ["agenda", L("Agenda"), "calendar"],
    ["workload", L("Plan de charge"), "calendar"],
    ["docs", "Documents", "file"],
    ["notes", L("Notes & décisions"), "note"],
    ["contacts", "Contacts", "inbox"],
    ["journal", L("Journal"), "history"],
    ["settings", L("Paramètres"), "settings"],
  ];
  serviceNames = {
    nas: L("NAS partagé"),
    drive: "Google Drive",
    calendar: "Google Calendar",
    "calendar-write": L("Google Calendar — agenda partagé Operis"),
    gmail: "Gmail",
    people: "Google Contacts",
    openai: "OpenAI",
    gemini: "Gemini",
    claude: "Claude",
    mistral: "Mistral",
  };
}
applyLanguage(demo ? OperisLocale.read() : "fr");
const paths = {
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M4.9 4.9l1.4 1.4m11.4 11.4 1.4 1.4m0-14.2-1.4 1.4M6.3 17.7l-1.4 1.4"/>',
  inbox: '<path d="M4 5h16l2 10v4H2v-4zM2 15h6l2 2h4l2-2h6"/>',
  folder: '<path d="M3 5h7l2 2h9v12H3z"/>',
  check: '<rect x="3" y="3" width="18" height="18" rx="4"/><path d="m7 12 3 3 7-7"/>',
  calendar: '<rect x="3" y="5" width="18" height="16" rx="3"/><path d="M7 3v4m10-4v4M3 10h18"/>',
  file: '<path d="M6 3h8l4 4v14H6zM14 3v5h5M9 13h6m-6 4h6"/>',
  note: '<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 8h8m-8 4h8m-8 4h5"/>',
  history: '<path d="M3 12a9 9 0 1 1 3 6.7M3 5v7h7m2-5v5l3 2"/>',
  settings:
    '<circle cx="12" cy="12" r="3"/><path d="M12 2v3m0 14v3M2 12h3m14 0h3M5 5l2 2m10 10 2 2M19 5l-2 2M7 17l-2 2"/>',
  search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4 4"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
};
const icon = (n) =>
  '<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round">' +
  (paths[n] || paths.note) +
  "</svg>";
let view = "today",
  cur = null,
  allSpaces = [],
  user = "",
  filter = "open",
  projectId = "",
  query = "",
  selectedDay = today,
  planResult = null,
  planTask = "",
  editing = null,
  busy = false,
  toastTimer;
const defaults = () => ({
  records: [],
  journal: [],
  prefs: { start: "09:00", end: "17:00", margin: 15, concentration: false },
});
let batchPanel = false,
  batchReport = null,
  batchStop = false;
let local = null;
let docQuery = "",
  docResults = null,
  agendaMode = "day",
  workloadMode = "week",
  workloadDay = today,
  docScope = "all",
  docProject = "",
  docLayout = "list",
  automationState = null,
  adminState = null,
  role = "user";
function seed() {
  const p = uid(),
    p2 = uid(),
    task = uid(),
    stamp = new Date().toISOString();
  const obj = (kind, title, o = {}) => ({
    id: uid(),
    kind,
    title,
    body: "",
    project: "",
    created: stamp,
    updated: stamp,
    archived: false,
    ...o,
  });
  return {
    user: L("Démonstration"),
    spaces: [
      {
        id: uid(),
        name: L("Activités fictives"),
        rev: 0,
        ...defaults(),
        records: [
          obj("project", L("Programme des jardins"), {
            id: p,
            status: "doing",
            activity: L("Jardins"),
            body: L("Exemple fictif — préparer la concertation et les documents de travail."),
          }),
          obj("project", L("Suivi d’un site pilote"), { id: p2, status: "doing", activity: "Agriculture" }),
          obj("task", L("Préparer la note de synthèse"), {
            id: task,
            project: p,
            status: "todo",
            priority: 1,
            due: today,
            duration: 90,
          }),
          obj("task", L("Relire le règlement préparatoire"), {
            project: p,
            status: "doing",
            priority: 2,
            due: dayPlus(today, 2),
            duration: 60,
          }),
          obj("task", L("Attendre la réponse du service technique"), {
            project: p2,
            status: "waiting",
            priority: 2,
            due: dayPlus(today, 3),
            duration: 30,
          }),
          obj("task", L("Idée : créer une fiche de visite"), {
            status: "inbox",
            priority: 3,
            due: "",
            duration: 30,
          }),
          obj("event", L("Réunion de coordination fictive"), {
            date: today,
            start: "10:00",
            end: "11:00",
            project: p,
          }),
          obj("event", L("Pause déjeuner"), { date: today, start: "12:30", end: "13:30" }),
          obj("document", L("Modèle de compte rendu"), {
            project: p,
            location: L("NAS / Dossiers tests / modèle.docx"),
            check: "unverified",
            category: L("Comptes rendus"),
          }),
          obj("document", L("Convention fictive"), {
            project: p2,
            location: L("NAS / Dossiers tests / convention.pdf"),
            check: "verified",
            category: L("Conventions"),
          }),
          obj("document", L("Budget préparatoire"), {
            project: p,
            check: "expected",
            category: L("Finances"),
          }),
          obj("document", "Document reçu à qualifier", {
            location: "NAS / Dossiers tests / pièce.pdf",
            check: "unverified",
            category: "À classer",
          }),
          obj("decision", L("Privilégier les échanges écrits"), {
            project: p,
            body: L("Décision fictive pour tester le journal et la reprise de dossier."),
          }),
        ],
        journal: [{ at: stamp, label: L("Initialisation des exemples fictifs") }],
      },
    ],
  };
}
function validLocalBackup(b) {
  const id = (x) => typeof x === "string" && /^[a-f0-9]{32}$/.test(x);
  return (
    b &&
    b.format === "operis-1" &&
    Array.isArray(b.records) &&
    b.records.length <= 5000 &&
    b.records.every(
      (r) =>
        r &&
        id(r.id) &&
        Object.hasOwn(kindNames, r.kind) &&
        typeof r.title === "string" &&
        typeof r.body === "string" &&
        typeof r.project === "string" &&
        (!r.project || id(r.project)) &&
        (!r.task || id(r.task)),
    ) &&
    b.prefs &&
    /^\d{2}:\d{2}$/.test(b.prefs.start) &&
    /^\d{2}:\d{2}$/.test(b.prefs.end) &&
    Number.isInteger(b.prefs.margin) &&
    b.prefs.margin >= 0 &&
    b.prefs.margin <= 240 &&
    Array.isArray(b.journal) &&
    b.journal.every((j) => j && typeof j.at === "string" && typeof j.label === "string")
  );
}
function localSave() {
  try {
    localStorage.setItem("operis-demo-v2", JSON.stringify(local));
  } catch {}
}
function localInit() {
  try {
    local = JSON.parse(localStorage.getItem("operis-demo-v2"));
  } catch {}
  if (!local || !Array.isArray(local.spaces)) local = seed();
}
async function api(path, body) {
  if (!demo) {
    const res = await fetch(path, {
      method: body ? "POST" : "GET",
      headers: body ? { "Content-Type": "application/json", "X-Operis-Request": "1" } : {},
      body: body ? JSON.stringify(body) : undefined,
      credentials: "same-origin",
      cache: "no-store",
    });
    const result = await res.json();
    if (res.status === 401) {
      location.replace("/login");
      throw Error(L("Session expirée."));
    }
    if (!res.ok) {
      const e = new Error(L(result.error) || L("Requête impossible."));
      e.status = res.status;
      throw e;
    }
    return result;
  }
  if (!local) localInit();
  if (path === "/api/spaces" && !body)
    return { user: local.user, spaces: local.spaces.map(({ id, name, rev }) => ({ id, name, rev })) };
  if (path === "/api/spaces" || path === "/api/import") {
    if (!body.name?.trim()) throw Error(L("Nom obligatoire."));
    let s = { id: uid(), name: body.name, rev: 0, ...defaults() };
    if (path === "/api/import") {
      if (!validLocalBackup(body)) throw Error(L("Sauvegarde invalide."));
      s = { ...s, records: body.records, prefs: body.prefs, journal: body.journal };
    }
    local.spaces.push(s);
    localSave();
    return { id: s.id, name: s.name, rev: 0 };
  }
  const [, , , id] = path.split("/");
  let s = local.spaces.find((x) => x.id === id);
  if (!s) throw Error(L("Espace introuvable."));
  if (!body) return structuredClone(s);
  if (s.rev !== body.rev) throw Error(L("Cette version a changé. Recharge les données."));
  s = structuredClone(s);
  let label = "";
  if (body.action === "upsert") {
    let r = body.record,
      old = s.records.find((x) => x.id === r.id);
    if (!r.title?.trim()) throw Error(L("Titre obligatoire."));
    if (r.kind === "event" && (!r.date || r.start >= r.end || (r.all_day && r.end_date < r.date)))
      throw Error(L("Date et heures valides requises."));
    r = {
      ...r,
      id: old?.id || uid(),
      created: old?.created || new Date().toISOString(),
      updated: new Date().toISOString(),
      archived: false,
    };
    if (r.kind === "event" && r.task) {
      const parse = OperisPlanner.parseTime,
        m = r.margin || 0;
      if (
        s.records.some(
          (o) =>
            o.kind === "event" &&
            !o.archived &&
            o.id !== r.id &&
            o.date <= r.date && (o.end_date || o.date) >= r.date && o.busy !== false &&
            parse(r.end) > parse(o.start) - m &&
            parse(r.start) < (o.all_day ? 1440 : parse(o.end)) + m,
        )
      )
        throw Error(L("Créneau incompatible avec un rendez-vous ou sa marge."));
    }
    if (old && ["note", "decision"].includes(r.kind) && (old.title !== r.title || old.body !== r.body))
      r.history = [...(old.history || []), { at: old.updated, title: old.title, body: old.body }].slice(
        -10,
      );
    if (old) s.records[s.records.indexOf(old)] = r;
    else s.records.push(r);
    label = (old ? L("Modification") : L("Création")) + " · " + r.title;
  } else if (body.action === "archive" || body.action === "restore") {
    const r = s.records.find((x) => x.id === body.id);
    if (!r) throw Error(L("Objet inconnu."));
    r.archived = body.action === "archive";
    label = (r.archived ? L("Archivage") : L("Restauration")) + " · " + r.title;
  } else if (body.action === "review") {
    const r = s.records.find((x) => x.id === body.id && x.kind === "project" && !x.archived);
    if (!r) throw Error(L("Projet absent."));
    r.reviewed_at = new Date().toISOString();
    label = L("Reprise du dossier ·") + " " + r.title;
  } else if (body.action === "prefs") {
    if (body.prefs.start >= body.prefs.end) throw Error(L("La fin doit suivre le début."));
    s.prefs = body.prefs;
    label = L("Préférences modifiées");
  } else throw Error(L("Action inconnue."));
  for (const r of s.records.filter((x) => !x.archived)) {
    if (r.project && !s.records.some((p) => p.id === r.project && p.kind === "project" && !p.archived))
      throw Error(L("Projet associé absent ou archivé."));
    if (
      r.task &&
      !s.records.some((t) => t.id === r.task && t.kind === "task" && !t.archived && t.project === r.project)
    )
      throw Error(L("Tâche associée absente ou archivée."));
  }
  s.journal.push({ at: new Date().toISOString(), label });
  s.rev++;
  local.spaces[local.spaces.findIndex((x) => x.id === id)] = s;
  localSave();
  return structuredClone(s);
}
function notify(text) {
  $("#toast").textContent = text;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($("#toast").textContent = ""), 4500);
}
function err(e) {
  notify(e.message || L("Une erreur est survenue."));
  if (e.status === 409 && !e.message) notify(L("Conflit de version : recharge la page avant de recommencer."));
}
const rec = () => cur?.records.filter((x) => !x.archived) || [],
  by = (id) => rec().find((x) => x.id === id),
  tasks = () => rec().filter((x) => x.kind === "task"),
  projects = () => rec().filter((x) => x.kind === "project"),
  events = () =>
    rec()
      .filter((x) => x.kind === "event" && x.date <= selectedDay && (x.end_date || x.date) >= selectedDay)
      .sort((a, b) => a.start.localeCompare(b.start)),
  pname = (r) => by(r.project)?.title || "",
  sorted = (list) =>
    [...list].sort(
      (a, b) =>
        (a.priority || 2) - (b.priority || 2) ||
        (a.due || "9999").localeCompare(b.due || "9999") ||
        a.title.localeCompare(b.title, OperisLocale.locale),
    );
const contacts = () => rec().filter((x) => x.kind === "contact");
const finalTask = (x) => ["done", "cancelled", "not_applicable"].includes(x.status);
const activeProject = (x) => !x.project || by(x.project)?.status === "doing";
const actionable = (x) => ["todo", "doing"].includes(x.status) && activeProject(x);
const projectStatus = (p) => p.status === "information" ? L("Information seulement") : p.status === "done" ? L("Clos pour l’activité") : statusNames[p.status];
const followups = () =>
  sorted(tasks().filter((x) => x.status === "waiting" && x.followup_policy === "allowed" && activeProject(x) && by(x.project)?.followup_policy !== "forbidden" && x.followup && x.followup <= today));
// Read-only audit over historical and archived occurrences, not only open tasks.
function recurrenceAudit(records) {
  const all = records.filter(r=>r.kind==="task");
  const byId = new Map(all.map(r=>[r.id,r]));
  const edges = new Map(all.map(r=>[r.id,new Set()]));
  const roots = new Map(), visited = new Set(), groups = [];
  function connect(a,b) { edges.get(a).add(b); edges.get(b).add(a); }
  for(const r of all) {
    if(byId.has(r.series_next)) connect(r.id,r.series_next);
    if(r.series_id) { if(roots.has(r.series_id)) connect(r.id,roots.get(r.series_id)); else roots.set(r.series_id,r.id); }
  }
  for(const r of all) {
    if(visited.has(r.id)) continue;
    const pending=[r.id], members=[];
    while(pending.length) { const id=pending.pop(); if(visited.has(id)) continue; visited.add(id); members.push(byId.get(id)); pending.push(...edges.get(id)); }
    if(!members.some(x=>x.series_id||x.series_next||(x.repeat&&x.repeat!=="none"))) continue;
    const dates=members.map(x=>x.occurrence_date||x.due||""), parents=new Map();
    const identities=new Set(members.map(x=>x.series_id).filter(Boolean));
    const backwards=members.some(x=>x.series_next&&(!byId.has(x.series_next)||(byId.get(x.series_next).occurrence_date||byId.get(x.series_next).due||"")<=(x.occurrence_date||x.due||"")));
    for(const x of members) if(x.series_next) parents.set(x.series_next,(parents.get(x.series_next)||0)+1);
    const duplicate=dates.some(d=>!d)||new Set(dates).size!==dates.length;
    const broken=backwards||duplicate||identities.size>1||[...parents.values()].some(n=>n>1);
    const stopped=members.some(x=>x.series_stopped);
    if(broken) groups.push({r,members,stopped});
  }
  return groups;
}
function recurrenceCard(){
  const groups=recurrenceAudit(cur.records||[]);
  if(!groups.length) return "";
  return card(L("Séries à vérifier"),groups.map(g=>'<div class="record"><div class="record-main"><div class="record-title">'+esc(g.r.title)+'</div><div class="meta">'+esc(g.members.length+" "+L("occurrences conservées"))+" · "+esc(L(g.stopped?"Série arrêtée":"Dates ou liens incohérents"))+'</div></div>'+(!demo&&!g.stopped?button(L("Arrêter la série"),"stop-series",'data-id="'+esc(g.r.id)+'"',"secondary"):"")+'</div>').join(""));
}
const busySnapshot = () => cur.calendar_busy?.[selectedDay];
const busyIntervals = () => [
  ...events()
    .filter((e) => e.busy !== false && !(busySnapshot() && e.external?.provider === "calendar"))
    .map((e) => ({ start: OperisPlanner.parseTime(e.start), end: e.all_day ? 1440 : OperisPlanner.parseTime(e.end) })),
  ...(busySnapshot()?.ranges || []).map(([start, end]) => ({ start, end })),
];
const openTasks = () => tasks().filter((x) => !finalTask(x) && x.status !== "inbox"),
  dueTasks = () => sorted(openTasks().filter((x) => actionable(x) && x.due && x.due <= today)),
  overdue = () => openTasks().filter((x) => x.due && x.due < today),
  inbox = () => tasks().filter((x) => x.status === "inbox");
function button(text, action, attrs = "", cl = "secondary") {
  return (
    '<button type="button" class="' +
    cl +
    '" data-action="' +
    action +
    '" ' +
    attrs +
    ">" +
    text +
    "</button>"
  );
}
function titlePage(title, sub = "", action = "") {
  return (
    '<header class="page-head"><div><p class="eyebrow">' +
    esc(niceDate(today, { weekday: "long", day: "numeric", month: "long", year: "numeric" })) +
    '</p><h1 tabindex="-1">' +
    esc(title) +
    "</h1>" +
    (sub ? '<p class="muted">' + esc(sub) + "</p>" : "") +
    "</div>" +
    action +
    "</header>"
  );
}
function card(title, content, act = "", extra = "") {
  return (
    '<section class="card ' +
    extra +
    '"><div class="card-head"><h2>' +
    esc(title) +
    "</h2>" +
    act +
    "</div>" +
    content +
    "</section>"
  );
}
function row(r) {
  const isTask = r.kind === "task",
    done = isTask && r.status === "done",
    label = isTask
      ? (r.priority === 1 ? ' <span class="badge urgent">' + L("Prioritaire") + "</span>" : "") +
        ' <span class="badge ' +
        (r.status === "waiting" ? "wait" : done ? "green" : "") +
        '">' +
        esc(statusNames[r.status]) +
        "</span>"
      : r.kind === "document"
        ? '<span class="badge ' +
          (r.check === "verified" ? "green" : "wait") +
          '">' +
          (r.check === "verified"
            ? L("Vérifié")
            : r.check === "expected"
              ? L("Attendu")
              : L("À vérifier")) +
          "</span>"
        : '<span class="badge">' + kindNames[r.kind] + "</span>";
  return (
    '<div class="record ' +
    (done ? "completed" : "") +
    '">' +
    (isTask && !["cancelled","not_applicable","suspended"].includes(r.status)
      ? '<input class="check" type="checkbox" data-toggle="' +
        r.id +
        ('" aria-label="' + L("Terminer :") + " ") +
        esc(r.title) +
        '" ' +
        (done ? "checked" : "") +
        "/>"
      : '<span class="icon">' +
        icon(
          r.kind === "document"
            ? "file"
            : r.kind === "event"
              ? "calendar"
              : r.kind === "project"
                ? "folder"
                : "note",
        ) +
        "</span>") +
    '<button class="record-main" data-action="edit" data-id="' +
    r.id +
    '"><div class="record-title">' +
    esc(r.title) +
    '</div><div class="meta">' +
    label +
    (isTask && !finalTask(r) && tasks().some(t => t.id !== r.id && !finalTask(t) && t.title.trim().toLocaleLowerCase() === r.title.trim().toLocaleLowerCase() && (t.project || "") === (r.project || "") && (t.due || "") === (r.due || "")) ? '<span class="badge urgent">' + L("Doublon possible") + '</span>' : "") +
    (r.occurrence_date && r.occurrence_date !== r.due ? "<span>"+L("Date théorique :")+" "+esc(niceDate(r.occurrence_date))+"</span>" : "") +
    (r.series_stopped ? "<span>"+L("Série arrêtée")+"</span>" : "") +
    (r.last_followup_at ? "<span>"+L("Dernière relance déclarée :")+" "+esc(new Date(r.last_followup_at).toLocaleDateString(OperisLocale.locale))+"</span>" : "") +
    (r.reference ? "<span>" + esc(r.reference) + "</span>" : "") +
    (r.resume_condition ? "<span>" + L("Reprise :") + " " + esc(r.resume_condition) + "</span>" : "") +
    (pname(r) ? "<span>" + esc(pname(r)) + "</span>" : "") +
    (r.followup && r.followup_policy === "allowed" && activeProject(r) && by(r.project)?.followup_policy !== "forbidden" ? "<span>" + L("Relance :") + " " + esc(niceDate(r.followup)) + "</span>" : "") +
    (r.steps?.length
      ? "<span>" +
        L("Étapes :") +
        " " +
        r.steps.filter((x) => x.done).length +
        "/" +
        r.steps.length +
        "</span>"
      : "") +
    (r.contact && by(r.contact) ? "<span>" + esc(by(r.contact).title) + "</span>" : "") +
    (r.due
      ? '<span class="' + (r.due < today && !done ? "error" : "") + '">' + esc(niceDate(r.due)) + "</span>"
      : "") +
    (r.kind === "event"
      ? "<span>" + esc(niceDate(r.date)) + " · " + (r.all_day ? L("Journée entière") + (r.end_date !== r.date ? " – " + esc(niceDate(r.end_date)) : "") : esc(r.start) + "–" + esc(r.end)) + "</span>"
      : "") +
    "</div></button>" +
    (!demo && isTask && r.status==="waiting" && r.followup && r.followup_policy==="allowed" && activeProject(r) && by(r.project)?.followup_policy!=="forbidden"
       ? button(L("Relance effectuée"),"followup-done",'data-id="'+esc(r.id)+'"',"quiet") : "") +
    (!demo && isTask && !r.series_stopped && !finalTask(r) && r.repeat && r.repeat!=="none"
       ? button(L("Arrêter la série"),"stop-series",'data-id="'+esc(r.id)+'"',"quiet") : "") +
    "</div>"
  );
}
const rows = (list, empty = L("Rien à afficher.")) =>
  list.length ? list.map(row).join("") : '<p class="empty">' + esc(empty) + "</p>";
const quick = () =>
  '<form class="quick" id="quick"><input name="title" aria-label="' +
  L("Nouvelle tâche") +
  '" placeholder="' +
  L("Saisir une tâche ou une idée…") +
  '" required maxlength="180"><button class="primary" type="submit">' +
  L("Ajouter") +
  "</button></form>";
function agendaList() {
  const e = events();
  return e.length
    ? e
        .map(
          (r, i) =>
            '<div class="agenda-line"><div class="time">' +
            (r.all_day ? L("Journée entière") : esc(r.start)) +
            '<br><span class="muted">' +
            (r.all_day ? "" : esc(r.end)) +
            '</span></div><div class="event"><button data-action="edit" data-id="' +
            r.id +
            '">' +
            esc(r.title) +
            '</button><p class="muted">' +
            (r.task ? L("Travail planifié") + (by(r.task) ? " · " + esc(by(r.task).title) + (by(r.task).status === "done" ? " · " + L("Terminé") : "") : "") : esc(pname(r) || L("Créneau occupé"))) +
            "</p>" +
            (r.busy !== false && e.some((o, j) => j !== i && o.busy !== false && o.start < r.end && o.end > r.start)
              ? '<span class="badge urgent">' + L("Chevauchement") + "</span>"
              : "") +
            "</div></div>",
        )
        .join("")
    : '<p class="muted">' + L("Aucun rendez-vous pour cette journée.") + "</p>";
}
function occupancy() {
  const snap = busySnapshot();
  if (!snap)
    return (
      '<p class="muted">' +
      L("Agenda local seulement : les disponibilités Google ne sont pas chargées.") +
      "</p>"
    );
  const age = (Date.now() - new Date(snap.fetched_at).getTime()) / 60000;
  return (
    '<p class="muted">' +
    L("Disponibilités Google chargées :") +
    " " +
    esc(new Date(snap.fetched_at).toLocaleString(OperisLocale.locale)) +
    (age > 15 ? " " + L("· Instantané ancien, actualiser avant engagement.") : "") +
    (snap.warnings ? " " + L("· Journée bloquée par prudence si horaire ambigu.") : "") +
    "</p>" +
    (snap.ranges.length
      ? '<div class="slot-list">' +
        snap.ranges
          .map(
            ([a, b]) =>
              '<span class="badge wait">Google · ' +
              OperisPlanner.formatTime(a) +
              "–" +
              OperisPlanner.formatTime(b) +
              "</span>",
          )
          .join("") +
        "</div>"
      : '<p class="muted">' + L("Aucune occupation dans le calendrier principal chargé.") + "</p>")
  );
}
function planner() {
  const p = cur.prefs;
  return card(
    L("Trouver un créneau"),
    '<div class="card-body"><form id="planner-form" class="planner-form"><label class="field">' +
      L("Tâche à planifier") +
      '<select name="task"><option value="">' +
      L("Choisir une tâche") +
      "</option>" +
      sorted(openTasks().filter(actionable))
        .map(
          (t) =>
            '<option value="' +
            t.id +
            '" ' +
            (t.id === planTask ? "selected" : "") +
            ">" +
            esc(t.title) +
            " · " +
            (t.duration == null ? L("Non estimée") : t.duration + " min") +
            "</option>",
        )
        .join("") +
      ('</select></label><div class="fields"><label class="field">' +
        L("Début") +
        '<input type="time" required name="start" value="') +
      p.start +
      ('"></label><label class="field">' + L("Fin") + '<input type="time" required name="end" value="') +
      p.end +
      ('"></label><label class="field">' +
        L("Durée (min)") +
        '<input type="number" required min="1" max="1440" name="duration" value="') +
      (by(planTask)?.duration ?? "") +
      ('"></label><label class="field">' +
        L("Marge (min)") +
        '<input type="number" required min="0" max="240" name="margin" value="') +
      p.margin +
      ('"></label></div><button class="primary" type="submit">' +
        L("Calculer les créneaux") +
        '</button></form><div id="planner-result" class="planner-result" aria-live="polite"></div>') +
      occupancy() +
      (!demo ? button(L("Actualiser les disponibilités Google"), "calendar-sync") : "") +
      "</div>",
  );
}
function metric(label, num, small, action) {
  return (
    '<button class="metric" data-action="' +
    action +
    '"><span class="label">' +
    label +
    "</span><strong>" +
    num +
    '</strong><span class="small">' +
    small +
    "</span></button>"
  );
}
function capacityCard() {
  const projection = OperisPlanner.workload(cur,today,"day",today);
  const free = projection.free;
  const due = [...projection.due,...projection.backlog];
  const remaining = due.reduce((n,r)=>n+(r.remaining??0),0);
  const unknown = due.filter(r=>r.estimate===null).length;
  return card(
    L("Charge de la journée"),
    '<div class="card-body"><div class="summary"><div><strong>' +
      free +
      (' min</strong><p class="muted">' + L("Disponibles après marges") + "</p></div><div><strong>") +
      remaining +
      (' min</strong><p class="muted">' +
        L("Temps estimé non planifié (actions échues)") +
        '</p></div></div><p class="') +
      (remaining > free ? "error" : "muted") +
      '">' +
      (remaining > free
        ? L("Surcharge apparente :") +
          " " +
          (remaining - free) +
          (" " + L("min. Reprioriser, sans modifier les échéances."))
        : unknown ? L("Charge incomplète : certaines actions ne sont pas estimées.") : L("Charge estimée compatible avec le temps disponible.")) +
      "</p>" +
      (unknown ? "<p class=muted>"+unknown+" "+L("action(s) sans estimation, non comptabilisées.")+"</p>" : "") +
      occupancy() +
      "</div>",
  );
}
function guidedCard() {
  const due = sorted(openTasks().filter((x) => actionable(x) && x.due && x.due <= today)),
    others = sorted(openTasks().filter((x) => actionable(x) && (!x.due || x.due > today))),
    t = due[0] || others[0];
  return (
    card(
      L("Par quoi commencer ?"),
      '<div class="card-body guided-focus">' +
        (t
          ? '<p class="muted">' +
            L("Suggestion : échéances d’abord, puis priorité.") +
            "</p><h3>" +
            esc(t.title) +
            "</h3>" +
            (t.due
              ? "<p>" +
                L("À faire pour le") +
                " " +
                esc(niceDate(t.due, { day: "numeric", month: "long", year: "numeric" })) +
                "</p>"
              : "") +
            (t.steps?.length
              ? '<div class="step-list">' +
                t.steps
                  .map(
                    (x, i) =>
                      '<label><input type="checkbox" data-step="' +
                      i +
                      '" data-id="' +
                      t.id +
                      '" ' +
                      (x.done ? "checked" : "") +
                      "> <span>" +
                      esc(x.title) +
                      "</span></label>",
                  )
                  .join("") +
                "</div>"
              : "<p>" + L("Ouvrir cette tâche pour la décomposer en étapes si nécessaire.") + "</p>") +
            button(L("Ouvrir la tâche"), "edit", 'data-id="' + t.id + '"', "primary") +
            " " +
            button(L("Choisir une autre tâche"), "nav", 'data-view="tasks"')
          : "<p>" +
            L(
              "Aucune action disponible. Tu peux consulter les tâches en attente ou noter une nouvelle idée.",
            ) +
            "</p>") +
        "</div>",
    ) +
    card(L("Noter quelque chose"), quick()) +
    card(
      L("Rendez-vous du jour"),
      '<div class="card-body">' + agendaList() + "</div>",
      button(L("Tout l’agenda"), "nav", 'data-view="agenda"', "quiet"),
    )
  );
}
function standardToday() {
  return (
    titlePage(
      L("Aujourd’hui"),
      cur.name,
      button(
        cur.prefs.concentration ? L("Quitter la concentration") : L("Mode concentration"),
        "concentrate",
        "",
        "secondary",
      ) + button(L("Mode guidé"), "guided-toggle"),
    ) +
    '<div class="summary">' +
    metric(
      L("Échéances du jour"),
      dueTasks().filter((x) => x.due === today).length,
      L("Tâches à traiter"),
      "today-due",
    ) +
    metric(L("En retard"), overdue().length, L("Échéances dépassées"), "overdue") +
    metric(
      L("En attente"),
      openTasks().filter((x) => x.status === "waiting").length,
      L("Relances à suivre"),
      "waiting",
    ) +
    '</div><div class="grid"><div class="stack">' +
    card(
      L("À traiter"),
      quick() + rows(dueTasks().slice(0, 3), L("Aucune échéance urgente.")),
      button(L("Toutes les tâches"), "nav", 'data-view="tasks"', "quiet"),
    ) +
    card(L("Relances à effectuer"), rows(followups(), L("Aucune relance datée à effectuer."))) +
    card(
      L("À reprendre"),
      rows(
        sorted(openTasks().filter((x) => actionable(x) && (!x.due || x.due > today))).slice(0, Math.max(0, 3 - dueTasks().length)),
        L("Aucune autre tâche ouverte."),
      ),
      button(L("Voir les tâches"), "nav", 'data-view="tasks"', "quiet"),
    ) +
    card(
      L("Réception"),
      rows(inbox().slice(0, 4), L("Aucune idée à qualifier.")),
      button(L("Ouvrir"), "nav", 'data-view="inbox"', "quiet"),
      "secondary-content",
    ) +
    '</div><div class="stack">' +
    card(
      L("Agenda du jour"),
      '<div class="card-body">' + agendaList() + "</div>",
      button(L("Agenda"), "nav", 'data-view="agenda"', "quiet"),
    ) +
    capacityCard() +
    planner() +
    "</div></div>"
  );
}
function todayPage() {
  if (!cur.prefs.guided) return standardToday();
  return (
    titlePage(
      L("Aujourd’hui"),
      cur.name,
      button(L("Quitter le mode guidé"), "guided-toggle") +
        button(cur.prefs.concentration ? L("Quitter la concentration") : L("Concentration"), "concentrate"),
    ) +
    '<div class="stack">' +
    guidedCard() +
    ('<details class="card guided-more"><summary>' +
      L("Afficher toutes les informations du jour") +
      "</summary>") +
    standardToday()
      .replace(/<header class="page-head">[\s\S]*?<\/header>/, "")
      .replace(quick(), "") +
    "</details></div>"
  );
}
function tasksPage() {
  const isInbox = view === "inbox";
  let list = isInbox ? inbox() : tasks().filter((r) => r.status !== "inbox");
  if (!isInbox)
    list = list.filter(
      (r) =>
        ({
          open: !finalTask(r),
          all: true,
          done: finalTask(r),
          waiting: r.status === "waiting",
          overdue: !finalTask(r) && r.due && r.due < today,
          today: actionable(r) && r.due === today,
        })[filter] ?? true,
    );
  return (
    titlePage(
      isInbox ? L("Réception") : L("Tâches"),
      isInbox ? L("Saisir d’abord, qualifier ensuite.") : L("Suivre les actions de cet espace."),
      button(L("+ Nouvelle tâche"), "new", 'data-kind="task"', "primary"),
    ) +
    (!isInbox
      ? '<div class="filterbar">' +
        [
          ["open", L("Ouvertes")],
          ["today", L("Aujourd’hui")],
          ["overdue", L("En retard")],
          ["waiting", L("En attente")],
          ["done", L("Clôturées")],
          ["all", L("Toutes")],
        ]
          .map(([v, l]) =>
            button(l, "filter", 'data-filter="' + v + '"', filter === v ? "secondary active" : "secondary"),
          )
          .join("") +
        "</div>"
      : "") +
    (!isInbox ? recurrenceCard() : "") +
    card(
      isInbox ? L("À qualifier") : L("Liste des tâches"),
      (isInbox ? quick() : "") + rows(sorted(list), L("Aucune tâche dans cette vue.")),
    )
  );
}
function projectsPage() {
  if (projectId) {
    const p = by(projectId);
    if (!p) {
      projectId = "";
      return projectsPage();
    }
    const linked = rec().filter((r) => r.project === p.id),
      active = linked.filter((r) => r.kind === "task" && !finalTask(r)),
      due = sorted(active.filter((r) => r.due && r.due <= today)),
      waiting = sorted(active.filter((r) => r.status === "waiting")),
      docs = linked.filter((r) => r.kind === "document"),
      changes = linked.filter((r) => !p.reviewed_at || Date.parse(r.updated) > Date.parse(p.reviewed_at)),
      journal = (cur.journal || [])
        .filter((j) => j.project === p.id)
        .slice(-8)
        .reverse();
    const head =
      button(L("← Projets"), "project-back", "", "quiet") +
      titlePage(
        p.title,
        [p.reference, projectStatus(p), p.body, p.resume_condition].filter(Boolean).join(" · "),
        button(L("Modifier"), "edit", 'data-id="' + p.id + '"') +
          (!demo
            ? '<a class="secondary" href="/api/spaces/' +
              cur.id +
              "/export/" +
              p.id +
              '.docx" download>Word</a>'
            : ""),
      ) +
      '<div class="summary">' +
      metric(L("Actions ouvertes"), active.length, L("Dans ce dossier"), "project-actions") +
      metric(L("Relances"), waiting.length, L("En attente"), "project-actions") +
      metric(
        L("Pièces à vérifier"),
        docs.filter((x) => x.check !== "verified").length,
        L("Documents attendus ou non vérifiés"),
        "project-docs",
      ) +
      "</div>";
    return (
      head +
      '<div class="grid"><div class="stack">' +
      card(
        L("Reprendre le dossier"),
        '<div class="card-body"><p class="muted">' +
          (p.reviewed_at
            ? L("Dernière revue :") + " " + esc(new Date(p.reviewed_at).toLocaleString(OperisLocale.locale))
            : L("Aucune revue enregistrée.")) +
          " · " +
          changes.length +
          (" " + L("élément(s) créé(s) ou modifié(s) depuis.") + "</p>") +
          (p.due ? "<p>" + L("Échéance du dossier :") + " " + esc(niceDate(p.due)) + "</p>" : "") +
          (p.next_review
            ? "<p>" + L("Prochaine revue :") + " " + esc(niceDate(p.next_review)) + "</p>"
            : "") +
          "</div>" +
          rows(
            changes.sort((a, b) => Date.parse(b.updated) - Date.parse(a.updated)).slice(0, 8),
            L("Aucun changement."),
          ),
        button(L("Marquer la revue"), "review-project", 'data-id="' + p.id + '"', "primary"),
      ) +
      '<div id="project-actions">' +
      (!demo
        ? card(
            L("Procédure"),
            '<div class="card-body"><form id="template-form"><div class="fields">' +
              selectField(
                "template",
                L("Modèle"),
                [
                  ["instruction", L("Instruction de dossier")],
                  ["meeting", L("Réunion")],
                  ["works", L("Travaux")],
                ],
                "instruction",
              ) +
              inputField("date", L("Date de départ"), today, "date", "required") +
              ('</div><button class="primary">' + L("Prévisualiser") + "</button></form></div>"),
          )
        : "") +
      card(
        L("Actions prioritaires"),
        rows(due, L("Aucune échéance dépassée ou du jour.")),
        button(L("+ Ajouter"), "new", 'data-kind="task" data-project="' + p.id + '"', "quiet"),
      ) +
      card(L("En attente / relances"), rows(waiting, L("Aucune attente."))) +
      card(
        L("Toutes les tâches"),
        rows(sorted(linked.filter((x) => x.kind === "task"))),
        button(L("+ Ajouter"), "new", 'data-kind="task" data-project="' + p.id + '"', "quiet"),
      ) +
      "</div>" +
      card(
        L("Dernières décisions"),
        rows(
          linked
            .filter((x) => x.kind === "decision")
            .sort((a, b) => Date.parse(b.updated) - Date.parse(a.updated))
            .slice(0, 8),
        ),
        button(L("+ Décision"), "new", 'data-kind="decision" data-project="' + p.id + '"', "quiet"),
      ) +
      card(
        "Notes",
        rows(linked.filter((x) => x.kind === "note")),
        button("+ Note", "new", 'data-kind="note" data-project="' + p.id + '"', "quiet"),
      ) +
      '</div><div class="stack"><div id="project-docs">' +
      card(
        L("Pièces attendues / à vérifier"),
        rows(
          docs.filter((x) => x.check !== "verified"),
          L("Aucune pièce à vérifier."),
        ),
        button(L("+ Pièce"), "new", 'data-kind="document" data-project="' + p.id + '"', "quiet"),
      ) +
      card(
        L("Tous les documents"),
        rows(docs),
        button(L("+ Référencer"), "new", 'data-kind="document" data-project="' + p.id + '"', "quiet"),
      ) +
      "</div>" +
      card(
        L("Prochaines réunions"),
        rows(
          linked
            .filter((x) => x.kind === "event" && (x.end_date || x.date) >= today)
            .sort((a, b) => a.date.localeCompare(b.date)),
        ),
        button(L("+ Ajouter"), "new", 'data-kind="event" data-project="' + p.id + '"', "quiet"),
      ) +
      card(
        L("Journal du dossier"),
        journal
          .map(
            (j) =>
              '<div class="journal-row"><span>' +
              esc(OperisLocale.journal(j.label)) +
              "</span><time>" +
              esc(new Date(j.at).toLocaleString(OperisLocale.locale)) +
              "</time></div>",
          )
          .join("") || '<p class="empty">' + L("Aucune activité rattachée.") + "</p>",
      ) +
      "</div></div>"
    );
  }
  const groups = [...new Set(projects().map((p) => p.activity || L("Activités")))].sort((a, b) =>
    a.localeCompare(b, OperisLocale.locale),
  );
  return (
    titlePage(
      L("Projets"),
      L("Activité → Projet → Pièces"),
      button(L("+ Nouveau projet"), "new", 'data-kind="project"', "primary"),
    ) +
    (groups.length
      ? groups
          .map((group) =>
            card(
              group,
              '<div class="projects card-body">' +
                projects()
                  .filter((p) => (p.activity || L("Activités")) === group)
                  .sort(
                    (a, b) =>
                      Number(!!b.favorite) - Number(!!a.favorite) ||
                      a.title.localeCompare(b.title, OperisLocale.locale),
                  )
                  .map((p) => {
                    const t = tasks().filter((x) => x.project === p.id),
                      d = t.filter((x) => x.status === "done").length;
                    return (
                      '<button class="project" data-action="project" data-id="' +
                      p.id +
                      '"><span class="badge ' +
                      (p.status === "done" ? "green" : "") +
                      '">' +
                      esc((p.favorite ? "★ " : "") + projectStatus(p)) +
                      "</span><strong>" +
                      esc([p.reference, p.title].filter(Boolean).join(" · ")) +
                      '</strong><span class="muted">' +
                      esc(p.body.slice(0, 100)) +
                      ('</span><progress aria-label="' + L("Progression") + '" value="') +
                      d +
                      '" max="' +
                      Math.max(t.length, 1) +
                      '"></progress><span class="meta"><span>' +
                      d +
                      " / " +
                      t.length +
                      (" " +
                        L("tâches terminées") +
                        "</span><span>" +
                        L("Ouvrir →") +
                        "</span></span></button>")
                    );
                  })
                  .join("") +
                "</div>",
            ),
          )
          .join("")
      : card(
          L("Projets"),
          '<p class="empty">' +
            L("Créer un premier projet pour réunir tâches, documents et décisions.") +
            "</p>",
        ))
  );
}
function contactsPage() {
  return (
    titlePage(
      "Contacts",
      L("Annuaire de cet espace."),
      button("+ Contact", "new", 'data-kind="contact"', "primary"),
    ) +
    card(
      L("Annuaire"),
      rows(
        contacts().sort((a, b) => a.title.localeCompare(b.title, OperisLocale.locale)),
        L("Aucun contact."),
      ),
    )
  );
}
function workloadPage() {
  const w = OperisPlanner.workload(cur,workloadDay,workloadMode,today);
  const fmt = n => Math.floor(n/60)+" h "+String(n%60).padStart(2,"0");
  const list = (items) => items.length ? '<div class="card-body workload-list">'+items.slice(0,100).map(r=>{
    const t=by(r.id);
    return '<div class="record"><button class="record-main" data-action="edit" data-id="'+esc(t.id)+'"><div class="record-title">'+esc(t.title)+'</div><div class="meta">'+esc([t.reference,pname(t),niceDate(t.due),r.actual===null?L("Temps réalisé non renseigné"):L("Temps réalisé cumulé")+" : "+fmt(r.actual)].filter(Boolean).join(" · "))+'</div></button><span class="badge">'+(r.remaining===null?L("Non estimée"):fmt(r.remaining))+'</span></div>';
  }).join("")+(items.length>100?'<p>'+L("Voir toutes les tâches pour la liste complète.")+'</p>':"")+'</div>':'<p class="card-body muted">'+L("Aucune action.")+'</p>';
  const metric = (label,value,detail) => '<div class="metric"><span class="label">'+label+'</span><strong>'+value+'</strong><span class="small">'+detail+'</span></div>';
  const entries = new Map();
  for(const r of w.rows.filter(r=>r.planned||r.bucket==="due")){
    const a=entries.get(r.project)||{booked:0,remaining:0,unknown:0};
    a.booked+=r.planned; if(r.bucket==="due"){a.remaining+=r.remaining??0;a.unknown+=Number(r.estimate===null);}
    entries.set(r.project,a);
  }
  const projectsTable=[...entries].map(([id,a])=>'<tr><td>'+(id?button(esc(by(id)?.title||L("Sans projet")),"project", 'data-id="'+esc(id)+'"',"quiet"):L("Sans projet"))+'</td><td>'+fmt(a.booked)+'</td><td>'+fmt(a.remaining)+(a.unknown?" + "+a.unknown+" "+L("non estimée(s)"):"")+'</td></tr>').join("");
  const buckets=new Map();
  for(const d of w.days){
    const key=workloadMode==="year"?d.date.slice(0,7):d.date;
    const a=buckets.get(key)||{nominal:0,available:0,booked:0};
    a.nominal+=d.nominal;a.available+=d.available;a.booked+=d.booked;buckets.set(key,a);
  }
  const timeRows=[...buckets].map(([key,d])=>'<div class="record"><span class="record-main">'+esc(workloadMode==="year"?niceDate(key+"-01",{month:"long",year:"numeric"}):niceDate(key,{weekday:"short",day:"numeric",month:"short"}))+' · '+fmt(d.nominal)+'</span><span class="badge">'+fmt(d.available)+' '+L("libre")+'</span><span class="badge">'+fmt(d.booked)+' '+L("réservé")+'</span></div>').join("");
  return titlePage(L("Plan de charge"),L("Calculé à partir des tâches et de l’agenda, sans nouvelle saisie."))+
    '<div class="filterbar">'+[["day","Jour"],["week","Semaine"],["month","Mois"],["year","Année"]].map(([v,l])=>button(L(l),"workload-mode",'data-mode="'+v+'" aria-pressed="'+(workloadMode===v)+'"',workloadMode===v?"primary":"secondary")).join("")+'</div>'+
    '<div class="date-nav"><input type="date" min="1900-01-01" max="2100-12-31" id="workload-date" aria-label="'+L("Date de référence")+'" value="'+esc(workloadDay)+'">'+button(L("Aujourd’hui"),"workload-today")+'</div>'+
    '<h2>'+esc(niceDate(w.start,{day:"numeric",month:"long",year:"numeric"}))+' – '+esc(niceDate(w.end,{day:"numeric",month:"long",year:"numeric"}))+'</h2>'+
    '<div class="summary">'+metric(L("Capacité théorique"),fmt(w.capacity),L("Lundi à vendredi, selon les horaires réglés"))+metric(L("Libre dans les agendas connus"),fmt(w.free),L("Après rendez-vous et marges"))+metric(L("Créneaux de travail réservés"),fmt(w.reserved),L("Ne constitue pas du temps réalisé"))+metric(L("Reste estimé à réserver"),fmt(w.remaining),w.unknown+" "+L("action(s) sans estimation, non comptabilisées."))+'</div>'+
    '<p class="muted">'+L("Google : instantanés disponibles pour")+" "+w.googleDays+"/"+w.days.length+" "+L("jours. Les disponibilités manquantes ou anciennes restent incertaines. Aucun calcul de congés hors agenda.")+'</p>'+
    '<p class="muted">'+L("Reste estimé = estimation moins temps réalisé déclaré et créneaux réservés à partir d’aujourd’hui. Le calcul ne déduit pas de temps réalisé non renseigné.")+'</p>'+
    card(L("Par dossier"),projectsTable?'<div class="card-body" style="overflow:auto"><table><thead><tr><th>'+L("Projet")+'</th><th>'+L("Réservé sur la période")+'</th><th>'+L("Reste des échéances")+'</th></tr></thead><tbody>'+projectsTable+'</tbody></table></div>':'<p class="card-body muted">'+L("Aucune action.")+'</p>')+
    '<div class="grid"><div class="stack">'+card(L("Échéances de la période")+" · "+w.due.length,list(w.due))+card(L("Échéances antérieures")+" · "+w.backlog.length,list(w.backlog))+'</div><div class="stack">'+card(L("Sans échéance")+" · "+w.undated.length,list(w.undated))+card(L(workloadMode==="year"?"Charge par mois":"Charge par journée"),'<div class="card-body workload-list">'+timeRows+'</div>')+'</div></div>';
}
function agendaPage() {
  const modes =
    '<div class="filterbar">' +
    [
      ["day", L("Jour")],
      ["week", L("Semaine")],
      ["month", L("Mois")],
    ]
      .map(([v, l]) =>
        button(l, "agenda-mode", 'data-mode="' + v + '" aria-pressed="' + (agendaMode === v) + '"'),
      )
      .join("") +
    "</div>";
  if (agendaMode !== "day") {
    const d = new Date(selectedDay + "T12:00:00"),
      start =
        agendaMode === "week"
          ? dayPlus(selectedDay, -((d.getDay() + 6) % 7))
          : selectedDay.slice(0, 7) + "-01",
      end = agendaMode === "week" ? dayPlus(start, 6) : iso(new Date(d.getFullYear(), d.getMonth() + 1, 0));
    const list = rec()
      .filter((r) => r.kind === "event" && (r.end_date || r.date) >= start && r.date <= end)
      .sort((a, b) => (a.date + a.start).localeCompare(b.date + b.start));
    return (
      titlePage(
        L("Agenda"),
        L("Rendez-vous locaux et références importées"),
        button(L("+ Rendez-vous"), "new", 'data-kind="event"', "primary"),
      ) +
      modes +
      '<div class="date-nav">' +
      button("←", "period-prev", 'aria-label="' + L("Période précédente") + '"') +
      ('<input id="day" type="date" aria-label="' + L("Date de référence") + '" value="') +
      selectedDay +
      '">' +
      button("→", "period-next", 'aria-label="' + L("Période suivante") + '"') +
      "</div>" +
      card(niceDate(start) + " – " + niceDate(end), rows(list, L("Aucun rendez-vous.")))
    );
  }
  return (
    titlePage(
      L("Agenda"),
      L("Planifier une journée sans modifier les échéances des tâches."),
      button(L("+ Rendez-vous"), "new", 'data-kind="event"', "primary") +
        button("Google Calendar", "integrations"),
    ) +
    modes +
    '<div class="date-nav">' +
    button("←", "day-prev", 'aria-label="' + L("Jour précédent") + '"') +
    ('<input id="day" type="date" aria-label="' + L("Jour affiché") + '" value="') +
    selectedDay +
    '">' +
    button("→", "day-next", 'aria-label="' + L("Jour suivant") + '"') +
    button(L("Aujourd’hui"), "day-today") +
    '</div><div class="grid"><div class="stack">' +
    card(
      niceDate(selectedDay, { weekday: "long", day: "numeric", month: "long" }),
      '<div class="card-body">' + agendaList() + "</div>",
    ) +
    '</div><div class="stack">' +
    planner() +
    "</div></div>"
  );
}
function docsPage() {
  const all = rec().filter((r) => r.kind === "document"),
    scopes = [
      ["all", L("Tous"), all],
      ["review", L("À vérifier"), all.filter((r) => r.check === "unverified")],
      ["expected", L("Attendues"), all.filter((r) => r.check === "expected")],
      ["classify", L("À classer"), all.filter((r) => !r.category || r.category === "À classer")],
      ["unassigned", L("Sans projet"), all.filter((r) => !r.project)],
    ];
  let docs = (scopes.find((x) => x[0] === docScope) || scopes[0])[2].filter(
    (r) => !docProject || r.project === docProject,
  );
  if (docResults !== null) {
    const ids = new Set(docResults.map((x) => x.id));
    docs = docs.filter((r) => ids.has(r.id));
  }
  const groups = [...new Set(docs.map((r) => r.category || "À classer"))].sort();
  const actions =
    button("+ Document", "new", 'data-kind="document"', "primary") +
    button(L("Sources externes"), "integrations") +
    (!demo
      ? button(L("Importer plusieurs fichiers"), "doc-batch") +
        button(L("Automatisation"), "doc-automation") +
        button(L("Stockage"), "doc-usage")
      : "");
  const search = !demo
    ? '<form id="doc-search" class="quick"><input name="query" aria-label="' +
      L("Titre, mot-clé ou contenu à chercher") +
      '" placeholder="' +
      L("Rechercher dans les documents") +
      '" required value="' +
      esc(docQuery) +
      ('"><button class="primary">' + L("Rechercher") + "</button>") +
      button(L("Effacer"), "doc-clear") +
      "</form>"
    : "";
  const controls =
    '<div class="scopebar">' +
    scopes
      .map(([k, label, data]) =>
        button(
          esc(label) + ' <span class="scope-count">' + data.length + "</span>",
          "doc-scope",
          'data-scope="' + k + '" aria-pressed="' + (k === docScope) + '"',
          k === docScope ? "primary" : "secondary",
        ),
      )
      .join("") +
    '</div><div class="library-tools">' +
    selectField(
      "doc-project-filter",
      L("Projet"),
      [["", L("Tous les projets")], ...projects().map((p) => [p.id, p.title])],
      docProject,
    ) +
    '<div class="layout-switch">' +
    button(L("Liste"), "doc-layout", 'data-layout="list" aria-pressed="' + (docLayout === "list") + '"') +
    button(L("Cartes"), "doc-layout", 'data-layout="grid" aria-pressed="' + (docLayout === "grid") + '"') +
    '</div><p class="muted" role="status">' +
    docs.length +
    " document(s)</p></div>";
  const renderDocs = (items) =>
    docLayout === "list"
      ? rows(items)
      : '<div class="document-grid">' +
        items
          .map(
            (r) =>
              '<button class="document-tile" data-action="edit" data-id="' +
              r.id +
              '"><span class="doc-glyph">' +
              icon("file") +
              "</span><strong>" +
              esc(r.title) +
              '</strong><span class="muted">' +
              esc(by(r.project)?.title || L("Sans projet")) +
              '</span><span class="badge">' +
              esc(
                r.check === "expected"
                  ? L("Attendue")
                  : r.check === "verified"
                    ? L("Vérifiée")
                    : L("À vérifier"),
              ) +
              "</span></button>",
          )
          .join("") +
        "</div>";
  return (
    titlePage("Documents", "", actions) +
    card(L("Bibliothèque documentaire"), controls + search) +
    (batchPanel && !demo ? batchImportPanel() : "") +
    (automationState ? automationPanel() : "") +
    (groups.length
      ? groups
          .map((g) =>
            card(
              g === "À classer" ||
                docs.some((r) => r.category === g && r.classification?.startsWith("automatique"))
                ? L(g)
                : g,
              renderDocs(docs.filter((r) => (r.category || "À classer") === g)),
            ),
          )
          .join("")
      : card("Documents", rows([], L("Aucune pièce correspondant aux filtres."))))
  );
}
function batchImportPanel() {
  const report = batchReport?.space === cur.id ? batchReport : null;
  const summary = report
    ? report.items
        .map((x) => "<li><strong>" + esc(x.name) + "</strong> — " + esc(x.status) + "</li>")
        .join("")
    : "";
  return card(
    L("Importer plusieurs fichiers"),
    '<div class="card-body stack"><p>' +
      L(
        "Choisissez jusqu’à 30 fichiers de 8 Mio chacun. Le classement et l’indexation sont locaux. Les originaux ne sont pas modifiés.",
      ) +
      '</p><form id="doc-batch-form" class="stack"><label class="field">' +
      L("Fichiers à déposer") +
      '<input name="files" type="file" multiple required></label>' +
      selectField(
        "project",
        L("Projet"),
        [["", L("Détecter automatiquement")], ...projects().map((p) => [p.id, p.title])],
        docProject,
      ) +
      ('<label class="switch"><input type="checkbox" name="index" checked> ' +
        L("Indexer le contenu") +
        '</label><label class="switch"><input type="checkbox" name="dedup" checked> ' +
        L("Éviter les doublons stricts dans le même projet (même nom et contenu)") +
        '</label><div class="top-actions"><button class="primary" type="submit">' +
        L("Démarrer le dépôt") +
        "</button>") +
      button(L("Arrêter après le fichier en cours"), "batch-stop", "disabled") +
      button(L("Fermer"), "batch-close") +
      '</div></form><p id="batch-progress" role="status" aria-live="polite">' +
      esc(report?.summary || "") +
      '</p><ul id="batch-items" class="batch-items">' +
      summary +
      "</ul></div>",
  );
}
async function runBatch(form) {
  if (busy) return;
  const files = Array.from(form.elements.files.files || []);
  if (!files.length || files.length > 30) {
    notify(L("Choisir de 1 à 30 fichiers."));
    return;
  }
  const space = cur.id,
    project = form.elements.project.value,
    index = form.elements.index.checked,
    dedup = form.elements.dedup.checked;
  if (!confirm(L("Déposer") + " " + files.length + (" " + L("fichier(s) dans cet espace ?")))) return;
  busy = true;
  batchStop = false;
  const report = { space, items: [], summary: "" };
  batchReport = report;
  for (const el of form.elements) el.disabled = true;
  const stop = form.querySelector('[data-action="batch-stop"]');
  if (stop) stop.disabled = false;
  const update = () => {
    if (cur.id !== space || view !== "docs") return;
    const progress = $("#batch-progress"),
      list = $("#batch-items");
    if (progress) progress.textContent = report.summary;
    if (list)
      list.innerHTML = report.items
        .map((x) => "<li><strong>" + esc(x.name) + "</strong> — " + esc(x.status) + "</li>")
        .join("");
  };
  let success = 0,
    duplicates = 0,
    errors = 0;
  try {
    for (const file of files) {
      if (batchStop || cur.id !== space || view !== "docs") break;
      report.summary = L("Traitement") + " " + (report.items.length + 1) + " / " + files.length;
      update();
      if (!file.size || file.size > 8 * 1024 * 1024) {
        report.items.push({ name: file.name, status: L("Non déposé : fichier vide ou supérieur à 8 Mio") });
        errors++;
        update();
        continue;
      }
      try {
        const payload = await filePayload(file);
        if (batchStop || cur.id !== space || view !== "docs") break;
        const title = file.name.replace(/\.[^.]+$/, "").slice(0, 180) || file.name.slice(0, 180);
        const state = await api("/api/spaces/" + space + "/upload", {
          new: { title, project },
          ...payload,
          index,
          classify: true,
          auto_project: !project,
          deduplicate: dedup,
          confirm: true,
          rev: cur.rev,
        });
        if (cur.id === space) cur = state;
        report.items.push({
          name: file.name,
          status: state.duplicate ? L("Déjà présent (doublon strict)") : L("Déposé"),
        });
        if (state.duplicate) duplicates++;
        else success++;
        update();
      } catch (e) {
        report.items.push({
          name: file.name,
          status:
            e.status === 400
              ? L("Non déposé :") + " " + e.message
              : e.status === 409 || e.status === 429
                ? L("Suspendu :") + " " + e.message
                : L("Résultat incertain : vérifier la bibliothèque avant de réessayer"),
        });
        errors++;
        update();
        if (e.status !== 400) break;
      }
    }
  } finally {
    busy = false;
    batchStop = false;
    report.summary =
      success +
      (" " + L("déposé(s),") + " ") +
      duplicates +
      (" " + L("déjà présent(s),") + " ") +
      errors +
      (" " + L("à vérifier,") + " ") +
      (files.length - report.items.length) +
      (" " + L("non traité(s)."));
    if (cur.id === space && view === "docs") {
      docResults = null;
      docQuery = "";
      docScope = "all";
      render();
      notify(report.summary);
    }
  }
}
function automationPanel() {
  const a = automationState,
    last = a.last || {},
    rules = Object.entries(a.rules || {})
      .map(([k, v]) => k + " = " + v.join("; "))
      .join("\n");
  return card(
    L("Automatisation documentaire"),
    '<div class="card-body stack"><p>' +
      (a.inbox ? L("Dossier d’arrivée autorisé.") + " " : L("Dossier d’arrivée non configuré.") + " ") +
      (a.export ? L("Export NAS autorisé.") : L("Export NAS non configuré.")) +
      ('</p><p class="muted">' +
        L(
          "Les originaux restent intacts. Classement et indexation locaux, sans IA ; copies de consultation en clair uniquement si autorisées.",
        ) +
        '</p><form id="automation-form" class="stack"><label class="switch"><input type="checkbox" name="enabled" ') +
      (a.enabled ? "checked" : "") +
      " " +
      (!a.inbox && !a.export ? "disabled" : "") +
      ("> " +
        L("Automatisation active") +
        '</label><label class="field">' +
        L("Règles de classement personnalisées (catégorie = mots-clés séparés par des points-virgules)") +
        '<textarea name="rules" rows="4" placeholder="' +
        L("Concertation = atelier ; questionnaire") +
        '">') +
      esc(rules) +
      ('</textarea></label><div class="top-actions"><button class="primary" type="submit">' +
        L("Enregistrer") +
        "</button>") +
      button(L("Actualiser"), "doc-automation") +
      button(L("Fermer"), "doc-automation-close") +
      ('</div></form><p class="muted">' + L("Fichiers suivis :") + " ") +
      a.tracked +
      (" " + L("· Dernier passage :") + " ") +
      esc(last.at ? new Date(last.at).toLocaleString(OperisLocale.locale) : L("aucun")) +
      ("</p><p>" + L("Dernière copie :") + " ") +
      esc(last.export || L("aucune")) +
      "</p>" +
      (last.issues || []).map((x) => '<p class="error">' + esc(OperisLocale.issue(x)) + "</p>").join("") +
      "</div>",
  );
}
function adminPage() {
  const data = adminState;
  if (!data)
    return (
      titlePage("Administration", "") +
      card(L("Comptes et configurations"), '<p class="card-body">' + L("Chargement…") + "</p>")
    );
  return (
    titlePage(
      "Administration",
      L("Comptes et autorisations, sans accès direct aux documents des autres espaces."),
      button(L("Actualiser"), "admin-refresh"),
    ) +
    card("Google OAuth",
      '<div class="card-body stack"><p>' + (data.google?.configured ? L("Client OAuth configuré") : L("Client OAuth à configurer")) + '</p>' +
      '<p class="muted">' + L("URI de redirection à enregistrer dans Google Cloud") + '</p><code>' + esc(data.google?.redirect || "") + '</code>' +
      (data.google?.file_managed ? '<p>' + L("Configuration gérée par fichier.") + '</p>' :
      '<form id="admin-google" class="stack">' +
      inputField("client_id", "Client ID", "", "text", "required autocomplete=off") +
      inputField("client_secret", "Client secret", "", "password", "required autocomplete=new-password") +
      '<p class="muted">' + L("Déconnecter les services Google avant de remplacer le client.") + '</p>' +
      '<button class="primary" type="submit">' + L("Enregistrer") + '</button></form>') + '</div>') +
    card(
      L("Comptes"),
      '<div class="card-body stack">' +
        data.accounts
          .map(
            (a) =>
              '<div class="admin-account"><strong>' +
              esc(a.name) +
              '</strong><span class="badge">' +
              esc(a.role === "admin" ? L("Administrateur") : L("Utilisateur")) +
              "</span><span>" +
              (a.active ? L("Actif") : L("Désactivé")) +
              "</span>" +
              (a.name !== user
                ? button(
                    a.active ? L("Désactiver") : L("Réactiver"),
                    "admin-active",
                    'data-name="' + esc(a.name) + '" data-active="' + String(!a.active) + '"',
                  ) +
                  button(
                    L("Réinitialiser le mot de passe"),
                    "admin-reset",
                    'data-name="' + esc(a.name) + '"',
                  )
                : "") +
              "</div>",
          )
          .join("") +
        ('<form id="admin-create" class="stack"><h3>' + L("Nouveau compte") + "</h3>") +
        inputField("name", L("Identifiant"), "", "text", 'required pattern="[a-zA-Z0-9_.-]{1,48}"') +
        inputField(
          "password",
          L("Mot de passe initial"),
          "",
          "password",
          'required minlength="14" maxlength="256" autocomplete="new-password"',
        ) +
        selectField(
          "role",
          L("Rôle"),
          [
            ["user", L("Utilisateur")],
            ["admin", L("Administrateur")],
          ],
          "user",
        ) +
        ('<button type="submit" class="primary">' + L("Créer le compte") + "</button></form></div>"),
    ) +
    card(
      L("Autorisations des dossiers"),
      '<div class="card-body stack"><p class="muted">' +
        L(
          "Les dossiers doivent être préalablement créés et montés sur le NAS. Autorisations individuelles ; export en clair.",
        ) +
        "</p>" +
        data.spaces
          .map(
            (s) =>
              '<form class="admin-grant stack" data-owner="' +
              esc(s.owner) +
              '" data-space="' +
              s.id +
              '"><h3>' +
              esc(s.owner + " · " + s.name) +
              '</h3><div class="fields">' +
              inputField("inbox", L("Sous-dossier entrant"), s.inbox || "") +
              inputField("export", L("Sous-dossier de consultation"), s.export || "") +
              ('</div><label class="switch"><input type="checkbox" name="plaintext"> ' +
                L("J’autorise les copies en clair dans ce dossier") +
                '</label><div class="top-actions"><button type="submit" class="secondary">' +
                L("Autoriser et laisser en pause") +
                "</button>") +
              button(L("Mettre en pause"), "admin-pause", 'data-space="' + s.id + '"') +
              ('</div></form><details class="admin-grant"><summary>' + L("Accès NAS et IA ·") + " ") +
              esc(s.owner + " / " + s.name) +
              '</summary><form class="admin-nas stack" data-owner="' +
              esc(s.owner) +
              '" data-space="' +
              s.id +
              '">' +
              inputField("relative", L("Sous-dossier NAS (racine montée dédiée)"), "") +
              inputField("source", L("Identifiant stable de la source"), "", "text", "required") +
              selectField(
                "brand",
                L("Fabricant"),
                [
                  ["generic", L("Générique")],
                  ["synology", "Synology"],
                  ["qnap", "QNAP"],
                  ["ugreen", "UGREEN"],
                ],
                "generic",
              ) +
              selectField(
                "transport",
                L("Montage"),
                [
                  ["local", "Local"],
                  ["smb", "SMB"],
                  ["nfs", "NFS"],
                ],
                "local",
              ) +
              ('<button type="submit" class="secondary">' +
                L("Autoriser NAS en lecture seule") +
                "</button>") +
              button(
                L("Retirer NAS"),
                "admin-nas-revoke",
                'data-name="' + esc(s.owner) + '" data-space="' + s.id + '"',
              ) +
              '</form><form class="admin-ai stack" data-owner="' +
              esc(s.owner) +
              '" data-space="' +
              s.id +
              '">' +
              selectField(
                "provider",
                L("Fournisseur IA"),
                [
                  ["openai", "OpenAI"],
                  ["gemini", "Gemini"],
                  ["claude", "Claude"],
                  ["mistral", "Mistral"],
                ],
                "openai",
              ) +
              inputField("model", L("Modèle exact"), "", "text", "required") +
              inputField("calls", L("Appels maximum / jour"), "5", "number", 'min="1" max="20" required') +
              ('<button type="submit" class="secondary">' +
                L("Autoriser le fournisseur") +
                '</button><button type="button" class="secondary" data-action="admin-ai-revoke">' +
                L("Retirer le fournisseur sélectionné") +
                "</button></form></details>"),
          )
          .join("") +
        "</div>",
    ) +
    card(
      L("Journal d’administration"),
      '<div class="card-body">' +
        (data.audit || [])
          .map(
            (x) =>
              "<p>" +
              esc(x.at.slice(0, 19) + " · " + x.actor + " · " + x.action + " · " + x.target) +
              "</p>",
          )
          .join("") +
        "</div>",
    )
  );
}
function notesPage() {
  return (
    titlePage(
      L("Notes & décisions"),
      L("Conserver les informations utiles au travail."),
      button(L("+ Nouvelle note"), "new", 'data-kind="note"', "primary") +
        button(L("+ Décision"), "new", 'data-kind="decision"'),
    ) +
    card(
      L("Notes et décisions"),
      rows(
        rec().filter((r) => ["note", "decision"].includes(r.kind)),
        L("Aucune note ou décision."),
      ),
    )
  );
}
function journalPage() {
  return (
    titlePage(
      L("Journal"),
      L("Historique des actions enregistrées.") + (demo ? " " + L("Démonstration.") : ""),
    ) +
    card(
      L("Dernières activités"),
      cur.journal.length
        ? [...cur.journal]
            .reverse()
            .map(
              (j) =>
                '<div class="journal-row"><span>' +
                esc(OperisLocale.journal(j.label)) +
                "</span><time>" +
                esc(new Date(j.at).toLocaleString(OperisLocale.locale)) +
                "</time></div>",
            )
            .join("")
        : '<p class="empty">' + L("Aucune activité enregistrée.") + "</p>",
    )
  );
}
function languageCard() {
  return card(
    L("Langue de l’application"),
    '<form id="language-form" class="card-body stack">' +
      selectField(
        "language",
        L("Choisir la langue"),
        [
          ["fr", "Français"],
          ["en", "English"],
        ],
        OperisLocale.language,
      ) +
      '<p class="muted">' +
      (demo
        ? L("Démonstration locale. Choix enregistré sur cet appareil.")
        : L("Pour tous mes espaces sur tous mes appareils.")) +
      "</p>" +
      '<button class="primary" type="submit">' +
      L("Utiliser cette langue") +
      "</button></form>",
  );
}
function settingsPage() {
  const p = cur.prefs;
  return (
    titlePage(L("Paramètres"), L("Préférences de l’espace et sauvegardes.")) +
    '<div class="grid"><div class="stack">' +
    languageCard() +
    card(
      L("Rythme de travail"),
      '<div class="card-body"><form id="prefs"><div class="fields"><label class="field">' +
        L("Début") +
        '<input name="start" type="time" value="' +
        p.start +
        ('" required></label><label class="field">' + L("Fin") + '<input name="end" type="time" value="') +
        p.end +
        ('" required></label><label class="field">' +
          L("Marge autour des réunions (min)") +
          '<input name="margin" type="number" min="0" max="240" value="') +
        p.margin +
        '" required></label><label class="switch"><input type="checkbox" name="concentration" ' +
        (p.concentration ? "checked" : "") +
        ("> " + L("Mode concentration") + "</label>") +
        selectField(
          "theme",
          L("Apparence"),
          [
            ["standard", L("Couleurs Operis")],
            ["bleu", L("Bleu")],
            ["contrast", L("Contraste renforcé")],
          ],
          p.theme || "standard",
        ) +
        '<label class="switch"><input type="checkbox" name="large_text" ' +
        (p.large_text ? "checked" : "") +
        ("> " +
          L("Texte agrandi") +
          '</label><label class="switch"><input type="checkbox" name="guided" ') +
        (p.guided ? "checked" : "") +
        ("> " +
          L("Mode guidé (une action à la fois)") +
          '</label></div><p class="muted section-title">' +
          L("Ces préférences n’exigent aucune information médicale.") +
          '</p><button class="primary">' +
          L("Enregistrer") +
          "</button></form></div>"),
    ) +
    card(
      L("Espaces privés"),
      '<div class="card-body"><p>' +
        L(
          "Les espaces de ce compte sont indépendants. Les documents et tâches ne sont pas consolidés automatiquement.",
        ) +
        '</p><p class="section-title">' +
        button(L("+ Nouvel espace"), "space-new") +
        "</p></div>",
    ) +
    '</div><div class="stack">' +
    card(
      L("Sauvegardes"),
      '<div class="card-body"><p>' +
        L(
          "Exporter les métadonnées JSON (sans fichiers déposés ni secrets). Les fichiers et leurs versions nécessitent une sauvegarde SQLite et une clé séparée, avec vérification en lecture seule. Restaurer crée un nouvel espace.",
        ) +
        '</p><p class="section-title">' +
        button(L("Exporter cet espace"), "export") +
        button(L("Tâches CSV"), "export-csv") +
        (!demo
          ? '<a class="secondary" href="/api/spaces/' + cur.id + '/export/tasks.xlsx" download>Excel</a>'
          : "") +
        ('</p><label class="field">' +
          L("Restaurer un fichier JSON") +
          '<input id="import" type="file" accept=".json,application/json"></label>') +
        (!demo
          ? '<label class="field">' +
            L("Importer des tâches CSV (modèle exporté)") +
            '<input id="import-csv" type="file" accept=".csv,text/csv"></label>'
          : "") +
        "</div>",
    ) +
    (!demo
      ? card(
          L("Échanges portables"),
          '<div class="card-body"><p><a class="secondary" href="/api/spaces/' +
            cur.id +
            '/export/contacts.csv" download>Contacts CSV</a> <a class="secondary" href="/api/spaces/' +
            cur.id +
            ('/export/agenda.ics" download>' +
              L("Agenda ICS") +
              '</a></p><label class="field">' +
              L("Importer contacts CSV (Nom;Organisme;Courriel;Téléphone)") +
              '<input type="file" id="portable-contacts" accept=".csv"></label><label class="field">' +
              L("Importer agenda ICS simple (journée unique, sans récurrence)") +
              '<input type="file" id="portable-ics" accept=".ics"></label></div>'),
        )
      : "") +
    card(
      L("Archives"),
      cur.records.filter((r) => r.archived && !r.trash_group).length
        ? cur.records
            .filter((r) => r.archived && !r.trash_group)
            .map(
              (r) =>
                '<div class="record"><span class="record-main">' +
                esc(r.title) +
                "</span>" +
                button(L("Restaurer"), "restore", 'data-id="' + r.id + '"') +
                "</div>",
            )
            .join("")
        : '<p class="empty">' + L("Aucun élément archivé.") + "</p>",
    ) +
    (!demo ? card(L("Corbeille"),
      cur.records.some(r => r.trash_group)
        ? [...new Set(cur.records.filter(r => r.trash_group).map(r => r.trash_group))].map(group => {
            const items = cur.records.filter(r => r.trash_group === group);
            const first = items.find(r => r.kind === "project") || items.find(r => r.kind === "task" && !items.some(x => x.id === r.parent)) || items[0];
            return '<div class="record"><span class="record-main">' + esc(first.title) + ' · ' + items.length + ' ' + L("élément(s)") + '</span>' +
              button(L("Restaurer"), "untrash", 'data-id="' + first.id + '"') + '</div>';
          }).join("")
        : '<p class="empty">' + L("Corbeille vide.") + '</p>') : "") +
    card(
      L("Intégrations"),
      '<div class="card-body"><p>' +
        L("Sources externes et assistance IA, désactivées par défaut.") +
        "</p>" +
        button(L("Configurer / ouvrir"), "integrations") +
        "</div>",
    ) +
    (!demo ? card(L("Référentiel métier"),'<div class="card-body"><p>'+L("Importer des dossiers DOS et actions ACT par référence. Les références existantes sont conservées sans mise à jour automatique.")+'</p><label class="field">'+L("Importer un référentiel JSON")+'<input id="reference-import" type="file" accept=".json,application/json"></label></div>'):"")+
    card("Version", '<div class="card-body"><p>Operis ' + esc(version) + "</p></div>") +
    "</div></div>"
  );
}
function searchPage() {
  let q = query.toLocaleLowerCase(OperisLocale.locale),
    list = rec().filter((r) =>
      [r.title, r.body, r.location, r.organisation, r.email, r.phone, r.category, r.tags, r.reference, r.source_ref, r.resume_condition, pname(r)].some(
        (s) => s?.toLocaleLowerCase(OperisLocale.locale).includes(q),
      ),
    );
  return (
    titlePage(
      L("Recherche"),
      list.length + (" " + L("résultat(s) dans") + " ") + cur.name,
      button(L("Effacer"), "search-clear"),
    ) + card(L("Résultats"), rows(list, L("Aucun résultat.")))
  );
}
function render() {
  if (!cur) return;
  document.documentElement.dataset.theme = cur.prefs.theme || "standard";
  document.documentElement.dataset.page = query ? "search" : view;
  document.documentElement.dataset.focus = cur.prefs.concentration && view === "today" ? "on" : "off";
  document.documentElement.classList.toggle("large-text", !!cur.prefs.large_text);
  if (view === "today") selectedDay = today;
  planResult = null;
  const mode = cur.prefs.concentration && view === "today";
  let content = query
    ? searchPage()
    : (
        {
          today: todayPage,
          inbox: tasksPage,
          tasks: tasksPage,
          projects: projectsPage,
          agenda: agendaPage,
          workload: workloadPage,
          docs: docsPage,
          notes: notesPage,
          journal: journalPage,
          settings: settingsPage,
          integrations: integrationsPage,
          contacts: contactsPage,
          admin: adminPage,
        }[view] || todayPage
      )();
  root.innerHTML =
    '<div class="shell"><aside class="sidebar"><div class="brand"><span class="brandmark" aria-hidden="true">O</span>Operis</div><div class="space-label">' +
    L("Espace individuel") +
    '</div><div class="space-switch"><select id="space-select" aria-label="' +
    L("Espace actif") +
    '">' +
    allSpaces
      .map(
        (s) =>
          '<option value="' +
          s.id +
          '" ' +
          (s.id === cur.id ? "selected" : "") +
          ">" +
          esc(s.name) +
          "</option>",
      )
      .join("") +
    "</select>" +
    button("+", "space-new", 'aria-label="' + L("Nouvel espace") + '"', "secondary icon-only") +
    ('</div><nav class="nav" aria-label="' + L("Navigation principale") + '">') +
    [...nav, ...(!demo && role === "admin" ? [["admin", "Administration", "settings"]] : [])]
      .map(
        ([v, l, i]) =>
          '<button data-action="nav" data-view="' +
          v +
          '" ' +
          (view === v && !query ? 'class="active" aria-current="page"' : "") +
          ">" +
          icon(i) +
          "<span>" +
          l +
          "</span>" +
          (v === "inbox" && inbox().length ? '<span class="count">' + inbox().length + "</span>" : "") +
          "</button>",
      )
      .join("") +
    '</nav><div class="sidefoot">' +
    esc(user) +
    (role === "admin" ? " " + L("· Administrateur") : "") +
    ("<br>" + "Version " + esc(version) + " · " + L("privé")) +
    (!demo
      ? '<div class="account-actions">' +
        button(L("Mot de passe"), "account-password") +
        button(L("Déconnexion"), "logout") +
        "</div>"
      : "") +
    '</div></aside><main id="main" tabindex="-1" class="main ' +
    (mode ? "concentrate" : "") +
    '"><div class="topbar"><form id="search" class="search"><span class="icon">' +
    icon("search") +
    ('</span><input aria-label="' +
      L("Rechercher dans cet espace") +
      '" name="query" placeholder="' +
      L("Rechercher dans cet espace…") +
      '" value="') +
    esc(query) +
    ('"><button class="quiet" type="submit" aria-label="' +
      L("Lancer la recherche") +
      '">↵</button></form><div class="top-actions">') +
    button(
      icon("plus") + ('<span class="button-text">' + L("Ajouter") + "</span>"),
      "new",
      'data-kind="task" aria-label="' + L("Ajouter une tâche") + '"',
      "primary",
    ) +
    (!demo ? button(L("Actualiser"), "refresh-data", 'aria-label="' + L("Actualiser les données") + '"') : "") +
    "</div></div>" +
    (demo
      ? '<div class="demo">' +
        L(
          "Démonstration locale — données fictives. Les saisies sont liées à ce navigateur ; ne pas y saisir de données professionnelles. Dépôt chiffré, modèles, imports et récurrence automatique nécessitent le serveur.",
        ) +
        "</div>"
      : "") +
    content +
    "</main></div>";
}
async function refresh(id) {
  const data = await api("/api/spaces");
  if (!demo) {
    applyLanguage(data.language);
    version = data.version || version;
  }
  allSpaces = data.spaces;
  user = data.user;
  role = data.role || "user";
  automationState = null;
  docResults = null;
  docProject = "";
  docScope = "all";
  let next = allSpaces.find((x) => x.id === id) || allSpaces[0];
  if (!next) {
    next = await api("/api/spaces", { name: L("Mon espace") });
    allSpaces = [next];
  }
  cur = await api("/api/spaces/" + next.id);
  render();
}
let checkingRevision = false;
async function refreshRevision({force = false, quiet = true} = {}) {
  if (demo || !cur || busy || integrating || batchPanel || dialog.open || checkingRevision ||
      document.hidden || (!force && (["admin", "integrations", "settings"].includes(view) ||
        automationState || ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName)))) return false;
  const id = cur.id, initialView = view;
  checkingRevision = true;
  try {
    const meta = await api("/api/spaces");
    const revision = meta.spaces.find(x => x.id === id)?.rev;
    if (cur.id !== id || view !== initialView || busy || integrating || dialog.open || revision <= cur.rev) return false;
    const next = await api("/api/spaces/" + id);
    if (cur.id !== id || view !== initialView || busy || integrating || dialog.open || next.rev <= cur.rev ||
        (!force && ["INPUT","TEXTAREA","SELECT"].includes(document.activeElement?.tagName))) return false;
    cur = next;
    allSpaces = meta.spaces;
    docResults = null;
    if (projectId && !projects().some(p => p.id === projectId)) projectId = "";
    render();
    if (!quiet) notify(L("Données actualisées."));
    return true;
  } catch (e) {
    if (!quiet) err(e);
    return false;
  } finally { checkingRevision = false; }
}
async function filePayload(file) {
  if (!file || file.size < 1 || file.size > 8 * 1024 * 1024)
    throw Error(L("Choisir un fichier de 8 Mio maximum."));
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = "";
  for (let i = 0; i < bytes.length; i += 16384)
    binary += String.fromCharCode(...bytes.subarray(i, i + 16384));
  return { name: file.name, data: btoa(binary) };
}
async function mutate(body) {
  if (busy) throw Error(L("Une opération est déjà en cours."));
  busy = true;
  try {
    const id = cur.id;
    let result = await api("/api/spaces/" + id + "/mutate", { rev: cur.rev, ...body });
    if (cur.id === id) {
      cur = result;
      render();
    }
    notify(L("Enregistré."));
    return result;
  } finally {
    busy = false;
  }
}
function selectField(name, label, options, value) {
  return (
    '<label class="field">' +
    label +
    '<select name="' +
    name +
    '">' +
    options
      .map(
        ([v, l]) =>
          '<option value="' + esc(v) + '" ' + (v === value ? "selected" : "") + ">" + esc(l) + "</option>",
      )
      .join("") +
    "</select></label>"
  );
}
function inputField(name, label, value = "", type = "text", extra = "") {
  return (
    '<label class="field">' +
    label +
    '<input name="' +
    name +
    '" type="' +
    type +
    '" value="' +
    esc(value) +
    '" ' +
    extra +
    "></label>"
  );
}
function showEditor(kind, r = null, project = "") {
  editing = { kind, r, project };
  $("#editor-title").textContent = r
    ? L("Modifier ·") + " " + kindNames[kind]
    : L("Nouvel élément ·") + " " + kindNames[kind];
  $("#editor-error").textContent = "";
  const a = r || {
    project,
    status: view === "inbox" ? "inbox" : "todo",
    priority: 2,
    duration: null,
    date: selectedDay,
    start: "09:00",
    end: "10:00",
    check: "unverified",
  };
  let html =
    '<div class="fields"><label class="field full">' +
    L("Titre") +
    '<input name="title" required maxlength="180" value="' +
    esc(a.title || "") +
    '"></label>';
  if (kind !== "project")
    html += selectField(
      "project",
      L("Projet"),
      [["", L("Sans projet")], ...projects().map((p) => [p.id, p.title])],
      a.project || "",
    );
  if (kind === "task" || kind === "project")
    html += inputField("reference", kind === "project" ? L("Référence DOS") : L("Référence ACT"), a.reference || "", "text", a.reference ? 'readonly' : 'maxlength="10"') +
      inputField("source_ref", L("Référence de la source"), a.source_ref || "", "text", 'maxlength="1000"') +
      inputField("resume_condition", L("Condition de reprise"), a.resume_condition || "", "text", 'maxlength="1000"') +
      inputField("institutional_due", L("Échéance institutionnelle"), a.institutional_due || "", "date") +
      selectField("followup_policy", L("Consigne de relance"), [["unspecified", L("Non renseignée")], ["allowed", L("Autorisée")], ["forbidden", L("Interdite")]], a.followup_policy || "unspecified");
  if (kind === "task")
    html +=
      selectField("status", L("État"), Object.entries(statusNames), a.status) +
      selectField(
        "priority",
        L("Priorité"),
        [
          [1, L("1 — Haute")],
          [2, L("2 — Normale")],
          [3, L("3 — Basse")],
        ].map(([v, l]) => [String(v), l]),
        String(a.priority),
      ) +
      inputField("due", L("Échéance"), a.due, "date") +
      inputField("duration", L("Durée estimée (min)"), a.duration, "number", 'min="1" max="1440"') +
      inputField("actual_minutes", L("Temps réalisé (min, facultatif)"), a.actual_minutes ?? "", "number", 'min="0" max="1000000"');
  if (kind === "task")
    html += selectField(
      "repeat",
      L("Répétition à la clôture"),
      [
        ["none", L("Aucune")],
        ["daily", L("Chaque jour")],
        ["weekdays", L("Jours ouvrés (lundi à vendredi)")],
        ["weekly", L("Chaque semaine")],
        ["monthly", L("Chaque mois")],
        ["yearly", L("Chaque année")],
      ],
      a.repeat || "none",
    ) + (a.occurrence_date ? inputField("scheduled_readonly", L("Date théorique de l’occurrence"), a.occurrence_date, "date", "disabled") : "") + inputField("repeat_interval", L("Intervalle de répétition"), a.repeat_interval || 1, "number", 'min="1" max="52" required') +
      inputField("repeat_until", L("Fin de répétition (facultative)"), a.repeat_until || "", "date");
  if (kind === "task")
    html +=
      inputField("followup", L("Relance prévue"), a.followup, "date") +
      selectField(
        "contact",
        L("Interlocuteur"),
        [["", L("Aucun")], ...contacts().map((c) => [c.id, c.title])],
        a.contact || "",
      ) +
      selectField(
        "parent",
        L("Sous-tâche de"),
        [
          ["", L("Aucune")],
          ...tasks()
            .filter((t) => t.id !== r?.id && t.project === (a.project || ""))
            .map((t) => [t.id, t.title]),
        ],
        a.parent || "",
      );
  if (kind === "task")
    html +=
      '<section class="field full"><h3>' +
      L("Étapes de la tâche") +
      '</h3><p class="muted">' +
      L("Une action courte par ligne, 12 maximum. Les étapes existantes peuvent être cochées.") +
      "</p><label>" +
      L("Liste des étapes") +
      '<textarea name="step_text" rows="4">' +
      esc((a.steps || []).map((x) => x.title).join("\n")) +
      '</textarea></label><div class="step-list">' +
      (a.steps || [])
        .map(
          (x, i) =>
            '<label><input type="checkbox" name="step_done_' +
            i +
            '" ' +
            (x.done ? "checked" : "") +
            "> " +
            esc(x.title) +
            "</label>",
        )
        .join("") +
      "</div></section>";
  if (kind === "project")
    html +=
      inputField("activity", L("Activité ou domaine"), a.activity) +
      inputField(
        "document_aliases",
        L("Mots-clés d’affectation (séparés par ;)"),
        a.document_aliases || "",
        "text",
        'maxlength="500"',
      ) +
      inputField("due", L("Échéance du dossier"), a.due, "date") +
      inputField("next_review", L("Prochaine revue"), a.next_review, "date") +
      '<label class="field"><span><input type="checkbox" name="favorite" ' +
      (a.favorite ? "checked" : "") +
      ("> " + L("Favori") + "</span></label>") +
      selectField(
        "status",
        L("État"),
        [
          ["doing", L("En cours")],
          ["waiting", L("En attente")],
          ["done", L("Clos pour l’activité")],
          ["suspended", L("Suspendu")],
          ["information", L("Information seulement")],
        ],
        r?.status || "doing",
      );
  if (kind === "event")
    html +=
      inputField("date", "Date", a.date, "date", "required") +
      '<label class="field"><span><input type="checkbox" name="all_day" ' + (a.all_day ? "checked" : "") + '> ' + L("Journée entière") + '</span></label>' +
      inputField("end_date", L("Date de fin incluse"), a.end_date || a.date, "date") +
      inputField("start", L("Début"), a.all_day ? "09:00" : a.start, "time") +
      inputField("end", L("Fin"), a.all_day ? "10:00" : a.end, "time") +
      inputField("category", L("Catégorie"), a.category || "") +
      '<label class="field"><span><input type="checkbox" name="busy" ' + (a.busy !== false ? "checked" : "") + '> ' + L("Bloquer les disponibilités") + '</span></label>' +
      (!demo && !r?.external ? '<label class="field"><span><input type="checkbox" name="google_sync" ' + (a.google_sync ? "checked" : "") + '> ' + L("Partager le titre et les dates avec Google Calendar") + '</span></label>' : "");
  if (kind === "contact")
    html +=
      inputField("organisation", L("Organisme"), a.organisation) +
      inputField("email", L("Courriel"), a.email, "email") +
      inputField("phone", L("Téléphone"), a.phone);
  if (kind === "document")
    html +=
      '<label class="field full">' +
      L("Emplacement ou URL (facultatif si pièce attendue)") +
      '<input name="location" maxlength="2000" value="' +
      esc(a.location || "") +
      '"></label>' +
      selectField(
        "check",
        L("Vérification"),
        [
          ["expected", L("Pièce attendue")],
          ["unverified", L("À vérifier")],
          ["verified", L("Vérifié manuellement")],
        ],
        a.check,
      );
  if (kind === "document")
    html +=
      inputField("category", L("Catégorie (vide = classement automatique au dépôt)"), a.category) +
      inputField("tags", L("Mots-clés"), a.tags) +
      (a.classification
        ? '<p class="muted field full">' + L("Classement :") + " " + esc(L(a.classification)) + "</p>"
        : "");
  if (kind === "document" && !r && !demo)
    html +=
      '<section class="field full"><h3>' +
      L("Déposer directement un fichier") +
      '</h3><p class="muted">' +
      L("8 Mio maximum. Facultatif : sans fichier, enregistrer une référence ou une pièce attendue.") +
      "</p><label>" +
      L("Fichier") +
      '<input type="file" id="new-managed-file"></label><label><input type="checkbox" id="new-managed-index" checked> ' +
      L("Indexer automatiquement (sans IA)") +
      '</label><label><input type="checkbox" id="new-managed-classify" checked> ' +
      L("Classer automatiquement si aucune catégorie choisie") +
      '</label><label><input type="checkbox" id="new-managed-project" checked> ' +
      L("Identifier le projet si aucun n’est choisi") +
      "</label></section>";
  if (
    kind === "document" &&
    r &&
    !r.external &&
    !demo &&
    (r.check === "expected" || r.location === "operis:local")
  )
    html +=
      '<section class="field full"><h3>' +
      L("Fichiers et versions") +
      '</h3><p class="muted">' +
      L("Dépôt explicite, 8 Mio maximum. Les versions sont chiffrées sur le serveur.") +
      "</p><label>" +
      L("Fichier") +
      '<input type="file" id="managed-file"></label><label><input type="checkbox" id="managed-index" checked> ' +
      L("Indexer automatiquement (sans IA)") +
      '</label><label><input type="checkbox" id="managed-classify" checked> ' +
      L("Classer si aucune catégorie choisie") +
      "</label>" +
      button(L("Déposer la version"), "doc-upload", 'data-id="' + r.id + '"', "primary") +
      button(L("Afficher les versions"), "doc-versions", 'data-id="' + r.id + '"') +
      (r.location === "operis:local"
        ? button(L("Réindexer la version actuelle"), "doc-reindex", 'data-id="' + r.id + '"', "secondary")
        : "") +
      '<div id="managed-versions" aria-live="polite"></div></section>';
  if (kind === "document" && r?.external?.provider === "nas" && !demo)
    html +=
      '<div class="field full"><a href="/api/spaces/' +
      cur.id +
      "/nas/" +
      r.id +
      ('" download> ' + L("Télécharger depuis le NAS (lecture seule)") + "</a></div>");
  if (kind === "document" && r?.location && /^https?:\/\//i.test(r.location))
    html +=
      '<div class="field full"><a class="document-link" target="_blank" rel="noopener noreferrer" href="' +
      esc(r.location) +
      ('">' + L("Ouvrir le lien externe") + "</a></div>");
  html +=
    '<label class="field full">' +
    (kind === "decision" ? L("Décision écrite") : "Notes") +
    '<textarea name="body" maxlength="16000">' +
    esc(a.body || "") +
    "</textarea></label></div>";
  if (r?.history?.length)
    html +=
      "<details><summary>" +
      L("Versions précédentes (") +
      r.history.length +
      ")</summary>" +
      r.history
        .slice()
        .reverse()
        .map(
          (v) =>
            '<div class="card-body"><strong>' +
            esc(v.title) +
            '</strong><p class="muted">' +
            esc(new Date(v.at).toLocaleString(OperisLocale.locale)) +
            '</p><pre class="history-body">' +
            esc(v.body) +
            "</pre></div>",
        )
        .join("") +
      "</details>";
  if (r)
    html +=
      '<p class="section-title">' +
      button(L("Archiver cet élément"), "archive", 'data-id="' + r.id + '"', "secondary") +
      (!demo && ["project","task","event"].includes(r.kind)
        ? button(L("Supprimer"), "trash", 'data-id="' + r.id + '"', "danger") : "") +
      "</p>";
  fields.innerHTML = html;
  if (r?.location === "operis:local") fields.querySelector("[name=location]").readOnly = true;
  if (r?.external) {
    if (kind === "event") for (const k of ["all_day", "busy", "end_date"]) {
      const field = fields.querySelector('[name="' + k + '"]');
      if (field) field.disabled = true;
    }
    for (const k of kind === "event" ? ["title", "date", "start", "end"] : ["location"]) {
      const f = fields.querySelector('[name="' + k + '"]');
      if (f) f.readOnly = true;
    }
    fields.insertAdjacentHTML(
      "afterbegin",
      '<p class="muted">' + L("Référence externe protégée ·") + " " + esc(r.external.provider) + "</p>",
    );
  }
  dialog.showModal();
  fields.querySelector("input").focus();
}
function spaceEditor() {
  editing = { kind: "space" };
  $("#editor-title").textContent = L("Nouvel espace individuel");
  $("#editor-error").textContent = "";
  fields.innerHTML = inputField("name", L("Nom de l’espace"), "", "text", 'required maxlength="100"');
  dialog.showModal();
  fields.querySelector("input").focus();
}
function closeEditor() {
  if (!busy) dialog.close();
}
$("#close-editor").addEventListener("click", closeEditor);
$("#cancel-editor").addEventListener("click", closeEditor);
form.addEventListener("submit", async (e) => {
  e.preventDefault();
  if (busy) {
    $("#editor-error").textContent = L("Opération en cours. Réessayer dans un instant.");
    return;
  }
  const data = Object.fromEntries(new FormData(form));
  $("#editor-error").textContent = "";
  $("#save-editor").disabled = true;
  try {
    if (editing.kind === "space") {
      const s = await api("/api/spaces", { name: data.name });
      view = "today";
      query = "";
      projectId = "";
      await refresh(s.id);
    } else {
      const r = { ...editing.r, ...data, kind: editing.kind };
      if (r.kind === "task") {
        r.priority = Number(r.priority);
        r.duration = r.duration === "" ? null : Number(r.duration);
        r.actual_minutes = data.actual_minutes === "" ? null : Number(data.actual_minutes);
        r.repeat_interval = Number(data.repeat_interval || 1);
        if (!editing.r || (!editing.r.occurrence_date && r.due !== editing.r.due)) r.repeat_anchor = Number((r.due || "01").slice(-2));
        if (!editing.r && tasks().some(t => !finalTask(t) && t.title.trim().toLocaleLowerCase() === r.title.trim().toLocaleLowerCase() && (t.project || "") === (r.project || "") && (t.due || "") === (r.due || ""))) {
          if (!confirm(L("Une tâche similaire existe déjà. Créer quand même ?"))) return;
        }
        const old = editing.r?.steps || [];
        r.steps = String(data.step_text || "")
          .split(/\r?\n/)
          .map((x) => x.trim())
          .filter(Boolean)
          .map((title) => {
            const i = old.findIndex((x) => x.title === title);
            return { title, done: i >= 0 && !!data["step_done_" + i] };
          });
        delete r.step_text;
        Object.keys(r)
          .filter((k) => k.startsWith("step_done_"))
          .forEach((k) => delete r[k]);
      }
      if (r.kind === "project") r.favorite = !!data.favorite;
      if (r.kind === "event") {
        r.all_day = r.external ? !!editing.r.all_day : !!data.all_day;
        r.busy = r.external ? editing.r.busy !== false : !!data.busy;
        r.google_sync = !r.external && !!data.google_sync;
        if (r.all_day) {
          r.start = "00:00"; r.end = "24:00";
          r.end_date = data.end_date || editing.r?.end_date || r.date;
        } else r.end_date = r.date;
      }
      const file = $("#new-managed-file")?.files[0];
      if (r.kind === "document" && !editing.r && file && !demo) {
        if (r.location) throw Error(L("Pour un document déposé, laisser l’emplacement vide."));
        if (!confirm(L("Déposer le fichier chiffré dans Operis ?"))) return;
        busy = true;
        const space = cur.id;
        try {
          const payload = await filePayload(file);
          const state = await api("/api/spaces/" + space + "/upload", {
            new: r,
            ...payload,
            index: $("#new-managed-index").checked,
            classify: $("#new-managed-classify").checked,
            auto_project: $("#new-managed-project").checked,
            confirm: true,
            rev: cur.rev,
          });
          if (cur.id === space) {
            cur = state;
            render();
            notify(L("Document déposé."));
          }
        } finally {
          busy = false;
        }
      } else await mutate({ action: "upsert", record: r });
    }
    dialog.close();
  } catch (e) {
    $("#editor-error").textContent = e.message;
  } finally {
    $("#save-editor").disabled = false;
  }
});
function renderPlan(plan) {
  const f = $("#planner-result");
  if (!f) return;
  f.innerHTML =
    "<h3>" +
    plan.availableMinutes +
    (" " + L("min disponibles") + '</h3><div class="slot-list">') +
    plan.free
      .map(
        (r) =>
          '<span class="badge green">' +
          OperisPlanner.formatTime(r.start) +
          "–" +
          OperisPlanner.formatTime(r.end) +
          "</span>",
      )
      .join("") +
    "</div>" +
    (plan.suggestions.length
      ? "<p>" +
        L("Créneaux possibles") +
        (planTask
          ? " " + L("— sélectionner pour planifier.")
          : L(". Choisir une tâche pour enregistrer un créneau.")) +
        '</p><div class="slot-list">' +
        plan.suggestions
          .slice(0, 8)
          .map(
            (r, i) =>
              '<button type="button" class="slot" data-action="book" data-slot="' +
              i +
              '" ' +
              (!planTask ? "disabled" : "") +
              ">" +
              OperisPlanner.formatTime(r.start) +
              "–" +
              OperisPlanner.formatTime(r.end) +
              "</button>",
          )
          .join("") +
        "</div>" +
        (plan.suggestions.length > 8
          ? button(
              L("Afficher les") + " " + plan.suggestions.length + (" " + L("possibilités")),
              "all-slots",
              "",
              "quiet",
            )
          : "")
      : '<p class="error">' + L("Aucun créneau compatible.") + "</p>");
}
document.addEventListener("submit", async (e) => {
  if (e.target.id === "language-form") {
    e.preventDefault();
    if (busy) return;
    const f = e.target,
      code = f.elements.language.value,
      save = f.querySelector("button");
    const prefs = document.getElementById("prefs");
    const draft = prefs
      ? Array.from(prefs.elements)
          .filter((el) => el.name)
          .map((el) => [el.name, el.value, el.checked])
      : [];
    save.disabled = true;
    busy = true;
    try {
      const result = demo ? { language: code } : await api("/api/language", { language: code });
      applyLanguage(result.language);
      render();
      for (const [name, value, checked] of draft) {
        const target = document.getElementById("prefs")?.elements.namedItem(name);
        if (target) {
          if (target.type === "checkbox") target.checked = checked;
          else target.value = value;
        }
      }
      document.querySelector("#language-form select")?.focus();
      notify(L("Langue enregistrée."));
    } catch (err) {
      save.disabled = false;
      notify(err.message || L("Échec de l’enregistrement."));
    } finally {
      busy = false;
    }
    return;
  }
  if (e.target.id === "doc-batch-form") {
    e.preventDefault();
    await runBatch(e.target);
    return;
  }
  if (e.target === form) return;
  const id = e.target.id;
  if (
    id === "automation-form" ||
    id === "admin-create" ||
    id === "admin-google" ||
    e.target.classList.contains("admin-grant") ||
    e.target.classList.contains("admin-nas") ||
    e.target.classList.contains("admin-ai") ||
    id === "password-form" ||
    id === "admin-reset-form"
  ) {
    e.preventDefault();
    if (busy) return;
    busy = true;
    const f = e.target,
      d = Object.fromEntries(new FormData(f)),
      space = cur.id;
    try {
      if (id === "automation-form") {
        const rules = Object.create(null);
        for (const line of String(d.rules || "")
          .split(/\r?\n/)
          .map((x) => x.trim())
          .filter(Boolean)) {
          const i = line.indexOf("=");
          if (i < 1) throw Error(L("Une règle par ligne : catégorie = mot-clé ; mot-clé"));
          rules[line.slice(0, i).trim()] = line
            .slice(i + 1)
            .split(";")
            .map((x) => x.trim())
            .filter(Boolean);
        }
        automationState = await api("/api/spaces/" + space + "/automation", {
          enabled: !!d.enabled,
          rules,
          confirm: true,
        });
        if (cur.id === space) {
          render();
          notify(L("Paramètres enregistrés."));
        }
      } else if (id === "admin-google") {
        await api("/api/admin/google", {client_id: d.client_id, client_secret: d.client_secret, confirm: true});
        f.reset();
        adminState = await api("/api/admin");
        render();
        notify(L("Client OAuth configuré"));
      } else if (id === "admin-create") {
        adminState = await api("/api/admin", {
          action: "create",
          name: d.name,
          password: d.password,
          role: d.role,
          confirm: true,
        });
        render();
        notify(L("Compte créé."));
      } else if (id === "admin-reset-form") {
        adminState = await api("/api/admin", {
          action: "password",
          name: d.name,
          password: d.password,
          confirm: true,
        });
        render();
        notify(L("Mot de passe remplacé."));
      } else if (id === "password-form") {
        await api("/api/password", { old: d.old, password: d.password });
        location.replace("/login");
      } else if (f.classList.contains("admin-nas")) {
        adminState = await api("/api/admin", {
          action: "grant-nas",
          name: f.dataset.owner,
          space: f.dataset.space,
          ...d,
          confirm: true,
        });
        render();
        notify(L("Accès NAS autorisé."));
      } else if (f.classList.contains("admin-ai")) {
        adminState = await api("/api/admin", {
          action: "grant-ai",
          name: f.dataset.owner,
          space: f.dataset.space,
          provider: d.provider,
          model: d.model,
          calls: Number(d.calls),
          confirm: true,
        });
        render();
        notify(L("Autorisation IA enregistrée ; clé locale nécessaire."));
      } else {
        adminState = await api("/api/admin", {
          action: "grant-automation",
          name: f.dataset.owner,
          space: f.dataset.space,
          inbox: d.inbox,
          export: d.export,
          confirm_plaintext: !!d.plaintext,
          confirm: true,
        });
        render();
        notify(L("Autorisation enregistrée ; automation en pause."));
      }
    } catch (e) {
      err(e);
    } finally {
      busy = false;
    }
    return;
  }
  if (id === "doc-search" || id === "template-form") {
    e.preventDefault();
    if (busy) return;
    busy = true;
    const space = cur.id;
    try {
      const d = Object.fromEntries(new FormData(e.target));
      if (id === "doc-search") {
        const result = await api("/api/spaces/" + space + "/document-search", { query: d.query });
        if (cur.id === space && view === "docs") {
          docQuery = d.query;
          docResults = result.results;
          render();
        }
      } else {
        const path = "/api/spaces/" + space + "/template",
          payload = { ...d, project: projectId, rev: cur.rev };
        const result = await api(path, payload);
        if (
          cur.id === space &&
          result.count &&
          confirm(
            result.preview.map((x) => x.title + (x.due ? " — " + x.due : "")).join("\n") +
              ("\n" + L("Créer") + " ") +
              result.count +
              (" " + L("éléments ?")),
          )
        ) {
          const state = await api(path, { ...payload, confirm: true });
          if (cur.id === space) {
            cur = state;
            render();
            notify(L("Procédure créée."));
          }
        } else if (!result.count) notify(L("Tous les éléments existent déjà."));
      }
    } catch (e) {
      err(e);
    } finally {
      busy = false;
    }
    return;
  }
  if (id === "ai-form") {
    e.preventDefault();
    await runAI(e.target);
    return;
  }
  if (!["quick", "search", "prefs", "planner-form"].includes(id)) return;
  e.preventDefault();
  const d = Object.fromEntries(new FormData(e.target));
  try {
    if (id === "quick") {
      await mutate({
        action: "upsert",
        record: { kind: "task", title: d.title, status: "inbox", priority: 2, duration: null },
      });
    }
    if (id === "search") {
      query = d.query.trim();
      render();
    }
    if (id === "prefs") {
      await mutate({
        action: "prefs",
        prefs: {
          start: d.start,
          end: d.end,
          margin: Number(d.margin),
          concentration: !!d.concentration,
          theme: d.theme || "standard",
          large_text: !!d.large_text,
          guided: !!d.guided,
        },
      });
    }
    if (id === "planner-form") {
      planTask = d.task;
      const { parseTime, planDay } = OperisPlanner;
      let window = { start: parseTime(d.start), end: parseTime(d.end) };
      let b = busyIntervals();
      planResult = planDay(window, b, Number(d.duration), Number(d.margin));
      planResult.date = selectedDay;
      planResult.margin = Number(d.margin);
      renderPlan(planResult);
    }
  } catch (e) {
    if (id === "planner-form" && $("#planner-result"))
      $("#planner-result").textContent = L("Vérifie les heures, la durée et les marges.");
    else err(e);
  }
});
document.addEventListener("change", async (e) => {
  if (e.target.name === "doc-project-filter") {
    docProject = e.target.value;
    render();
    return;
  }

  const t = e.target;
  try {
    if (t.id === "space-select") {
      if (busy) {
        t.value = cur.id;
        return;
      }
      batchPanel = false;
      batchReport = null;
      docQuery = "";
      docResults = null;
      integrationsState = null;
      integrationRows = null;
      aiResult = null;
      if (busy) {
        render();
        return;
      }
      query = "";
      view = "today";
      projectId = "";
      planTask = "";
      await refresh(t.value);
    } else if (t.id === "workload-date") {
      workloadDay = t.value && t.validity.valid ? t.value : today; render();
    } else if (t.id === "day") {
      selectedDay = t.value || today;
      render();
    } else if (t.dataset.step !== undefined) {
      const r = by(t.dataset.id);
      if (!r?.steps) return;
      const steps = r.steps.map((x, i) => (i === Number(t.dataset.step) ? { ...x, done: t.checked } : x));
      await mutate({ action: "upsert", record: { ...r, steps } });
    } else if (t.dataset.toggle) {
      let r = by(t.dataset.toggle);
      await mutate({ action: "upsert", record: { ...r, status: t.checked ? "done" : "todo" } });
    } else if (t.matches('#planner-form select[name="task"]')) {
      planTask = t.value;
      let duration = $("#planner-form input[name=duration]");
      if (by(planTask)) duration.value = by(planTask).duration ?? "";
      planResult = null;
      $("#planner-result").textContent = "";
    } else if (t.closest("#planner-form")) {
      planResult = null;
      $("#planner-result").textContent = L("Paramètres modifiés : recalculer.");
    } else if (t.id === "transcript" && t.files[0]) {
      const file = t.files[0];
      if (file.size > 64000) throw Error(L("Fichier texte trop volumineux. 16 000 caractères maximum."));
      const text = await file.text();
      if (text.length > 16000) throw Error(L("16 000 caractères maximum."));
      if (view !== "integrations") return;
      showEditor("note");
      fields.querySelector("[name=title]").value = file.name.slice(0, 180);
      fields.querySelector("[name=body]").value = text;
    } else if ((t.id === "portable-contacts" || t.id === "portable-ics") && t.files[0] && !demo) {
      if (busy) return;
      busy = true;
      const space = cur.id;
      try {
        const file = t.files[0];
        if (file.size > 800000) throw Error(L("Fichier trop volumineux."));
        const payload = {
            kind: t.id === "portable-contacts" ? "contacts" : "ics",
            text: await file.text(),
            rev: cur.rev,
          },
          path = "/api/spaces/" + space + "/portable-import";
        const preview = await api(path, payload);
        if (
          cur.id === space &&
          preview.count &&
          confirm(
            preview.count +
              (" " + L("nouveaux éléments ;") + " ") +
              preview.skipped +
              " " +
              L("doublons.") +
              "\n" +
              preview.preview.map((x) => x.title).join("\n") +
              ("\n" + L("Confirmer ?")),
          )
        ) {
          const state = await api(path, { ...payload, confirm: true });
          if (cur.id === space) {
            cur = state;
            render();
            notify(L("Import terminé."));
          }
        } else if (!preview.count) notify(L("Aucun nouvel élément."));
      } finally {
        busy = false;
      }
    } else if (t.id === "import-csv" && t.files[0] && !demo) {
      if (busy) return;
      busy = true;
      const id = cur.id,
        rev = cur.rev;
      try {
        const file = t.files[0];
        if (file.size > 800000) throw Error(L("CSV trop volumineux."));
        const csv = await file.text();
        const path = "/api/spaces/" + id + "/import-csv";
        const preview = await api(path, { csv, rev });
        if (cur.id !== id) return;
        const message =
          preview.count +
          (" " + L("tâche(s) à créer,") + " ") +
          preview.skipped +
          (" " + L("doublon(s) ignoré(s).") + "\n") +
          preview.preview.map((r) => r.title + (r.due ? " – " + r.due : "")).join("\n");
        if (preview.count && confirm(message + ("\n" + L("Confirmer l’import ?")))) {
          const result = await api(path, { csv, rev, confirm: true });
          if (cur.id === id) {
            cur = result;
            render();
            notify(result.count + (" " + L("tâche(s) importée(s).")));
          }
        }
      } finally {
        busy = false;
      }
    } else if (t.id === "reference-import" && t.files[0] && !demo) {
      if(busy)return;
      busy=true;
      try {
        const file=t.files[0];
        if(file.size>1000000)throw Error(L("Fichier trop volumineux."));
        const payload=JSON.parse(await file.text());
        const id=cur.id,rev=cur.rev,path="/api/spaces/"+id+"/reference-import";
        const preview=await api(path,{payload,rev});
        const lines=preview.preview.map(r=>r.reference+" · "+r.title+" · "+(statusNames[r.status]||r.status));
        if(preview.count && confirm(preview.count+" "+L("objet(s) à créer")+" · "+preview.skipped.length+" "+L("référence(s) existante(s) conservée(s)")+"\n"+lines.join("\n")+"\n"+L("Confirmer l’import ?"))){
          const result=await api(path,{payload,rev,confirm:true});
          if(cur.id===id){cur=result;render();notify(L("Enregistré."));}
        }else if(!preview.count)notify(L("Aucun nouvel objet à importer."));
      }finally{busy=false;t.value="";}
    } else if (t.id === "import" && t.files[0]) {
      let file = t.files[0];
      if (file.size > 4 * 1024 * 1024) throw Error(L("Fichier trop volumineux."));
      const data = JSON.parse(await file.text());
      if (!confirm(L("Restaurer dans un nouvel espace ?"))) return;
      const s = await api("/api/import", {
        ...data,
        name: (data.name || L("Espace")) + (" " + L("— restauré")),
      });
      view = "today";
      query = "";
      await refresh(s.id);
      notify(L("Espace restauré."));
    }
  } catch (e) {
    err(e);
    render();
  }
});
document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-action]");
  if (!b || b.disabled) return;
  const a = b.dataset.action;
  if (busy && batchPanel && view === "docs" && a !== "batch-stop") {
    notify(L("Dépôt en cours : attendre ou demander l’arrêt."));
    return;
  }
  try {
    if (a === "nav") {
      if (busy && batchPanel && view === "docs") {
        notify(L("Attendre la fin du dépôt ou demander son arrêt."));
        return;
      }
      automationState = null;
      batchPanel = false;
      docScope = "all";
      docProject = "";
      integrationsState = null;
      integrationRows = null;
      aiResult = null;
      view = b.dataset.view;
      query = "";
      projectId = "";
      filter = "open";
      docQuery = "";
      docResults = null;
      render();
      await refreshRevision({force: true});
      if (view === "admin") {
        adminState = await api("/api/admin");
        render();
      }
      $("h1")?.focus();
    } else if (a === "stop-series") {
      if(confirm(L("Arrêter les futures répétitions de cette série ? Aucune fiche ne sera supprimée."))) await mutate({action:"stop_series",id:b.dataset.id,confirm:true});
    } else if (a === "followup-done") {
      if(confirm(L("Enregistrer la relance déjà effectuée et libérer sa date ? Aucun message ne sera envoyé."))) await mutate({action:"followup_done",id:b.dataset.id});
    } else if (a === "refresh-data") {
      if (!await refreshRevision({force: true, quiet: false})) notify(L("Vérification terminée."));
    } else if (a === "integrations") {
      view = "integrations";
      query = "";
      integrationRows = null;
      aiResult = null;
      integrationsState = null;
      render();
      await loadIntegrations();
    } else if (a.startsWith("int-")) await integrationAction(a, b);
    else if (a === "doc-scope") {
      docScope = b.dataset.scope;
      render();
    } else if (a === "doc-layout") {
      docLayout = b.dataset.layout;
      render();
    } else if (a === "doc-clear") {
      docResults = null;
      docQuery = "";
      render();
    } else if (a === "doc-automation") {
      const space = cur.id;
      const result = await api("/api/spaces/" + space + "/automation");
      const state = await api("/api/spaces/" + space);
      if (cur.id === space && view === "docs") {
        if (state.rev !== cur.rev) {
          cur = state;
          docResults = null;
        }
        automationState = result;
        render();
      }
    } else if (a === "doc-automation-close") {
      automationState = null;
      render();
    } else if (a === "logout") {
      await api("/api/logout", {});
      location.replace("/login");
    } else if (a === "admin-refresh") {
      adminState = await api("/api/admin");
      render();
    } else if (a === "admin-active") {
      if (confirm(L("Modifier l’accès de ce compte ?"))) {
        adminState = await api("/api/admin", {
          action: "active",
          name: b.dataset.name,
          active: b.dataset.active === "true",
          confirm: true,
        });
        render();
      }
    } else if (a === "admin-nas-revoke") {
      if (confirm(L("Retirer cet accès NAS ?"))) {
        adminState = await api("/api/admin", {
          action: "revoke-nas",
          name: b.dataset.name,
          space: b.dataset.space,
          confirm: true,
        });
        render();
      }
    } else if (a === "admin-ai-revoke") {
      const f = b.closest("form");
      if (confirm(L("Retirer ce fournisseur IA ?"))) {
        adminState = await api("/api/admin", {
          action: "revoke-ai",
          name: f.dataset.owner,
          space: f.dataset.space,
          provider: f.elements.provider.value,
          confirm: true,
        });
        render();
      }
    } else if (a === "admin-pause") {
      adminState = await api("/api/admin", {
        action: "pause-automation",
        space: b.dataset.space,
        confirm: true,
      });
      render();
    } else if (a === "admin-reset") {
      const name = b.dataset.name;
      $("#main").insertAdjacentHTML(
        "afterbegin",
        card(
          L("Réinitialisation ·") + " " + esc(name),
          '<form id="admin-reset-form" class="card-body stack"><input type="hidden" name="name" value="' +
            esc(name) +
            '">' +
            inputField(
              "password",
              L("Nouveau mot de passe"),
              "",
              "password",
              'required minlength="14" maxlength="256" autocomplete="new-password"',
            ) +
            ('<button type="submit" class="primary">' +
              L("Remplacer le mot de passe") +
              "</button></form>"),
        ),
      );
      $("#admin-reset-form input[type=password]").focus();
    } else if (a === "account-password") {
      if ($("#password-form")) return;
      $("#main").insertAdjacentHTML(
        "afterbegin",
        card(
          L("Changer le mot de passe"),
          '<form id="password-form" class="card-body stack">' +
            inputField(
              "old",
              L("Mot de passe actuel"),
              "",
              "password",
              'required autocomplete="current-password"',
            ) +
            inputField(
              "password",
              L("Nouveau mot de passe"),
              "",
              "password",
              'required minlength="14" maxlength="256" autocomplete="new-password"',
            ) +
            ('<button type="submit" class="primary">' +
              L("Modifier et se reconnecter") +
              "</button></form>"),
        ),
      );
      $("#password-form input").focus();
    } else if (a === "doc-versions" && !demo) {
      const id = cur.id,
        r = b.dataset.id,
        result = await api("/api/spaces/" + id + "/documents/" + r);
      if (cur.id === id && editing?.r?.id === r && $("#managed-versions"))
        $("#managed-versions").innerHTML = result.length
          ? result
              .map(
                (v, i) =>
                  '<p><a href="/api/spaces/' +
                  id +
                  "/documents/" +
                  r +
                  "/" +
                  v.version +
                  '" download>Version ' +
                  v.version +
                  " · " +
                  esc(v.name) +
                  "</a> · " +
                  esc(L(v.extraction)) +
                  " · " +
                  esc(v.at.slice(0, 10)) +
                  " · " +
                  Math.ceil(v.size / 1024) +
                  (" " + L("Kio") + " ") +
                  button(
                    L("Texte extrait"),
                    "doc-text",
                    'data-id="' + r + '" data-version="' + v.version + '"',
                    "quiet",
                  ) +
                  (i
                    ? button(
                        L("Restaurer cette version"),
                        "doc-restore-version",
                        'data-id="' + r + '" data-version="' + v.version + '"',
                        "secondary",
                      )
                    : " <strong>" + L("Actuelle") + "</strong>") +
                  "</p>",
              )
              .join("")
          : "<p>" + L("Aucune version.") + "</p>";
    } else if (a === "doc-batch" && !demo) {
      if (busy) return;
      batchPanel = true;
      render();
      $("#doc-batch-form input[type=file]")?.focus();
    } else if (a === "batch-stop") {
      batchStop = true;
      b.disabled = true;
      const el = $("#batch-progress");
      if (el) el.textContent = L("Arrêt demandé après le fichier en cours…");
    } else if (a === "batch-close") {
      if (busy) return;
      batchPanel = false;
      render();
    } else if (a === "doc-usage" && !demo) {
      const id = cur.id,
        v = await api("/api/spaces/" + id + "/document-usage");
      if (cur.id === id)
        notify(
          v.managed +
            " documents · " +
            v.versions +
            "/" +
            v.max_versions +
            " versions · " +
            (v.bytes / 1048576).toFixed(1) +
            "/" +
            v.max_bytes / 1048576 +
            (" " + L("Mio (fichiers d'origine, hors surcharge de chiffrement).")),
        );
    } else if (a === "doc-reindex" && !demo) {
      if (busy) return;
      const id = cur.id,
        r = b.dataset.id;
      if (!confirm(L("Réindexer le fichier localement, sans IA ?"))) return;
      busy = true;
      try {
        const state = await api("/api/spaces/" + id + "/document-reindex", {
          record: r,
          rev: cur.rev,
          confirm: true,
        });
        if (cur.id === id) {
          cur = state;
          dialog.close();
          render();
          notify(
            state.kept_index
              ? L("Index précédent conservé :") + " " + L(state.index_status)
              : L("Indexation :") + " " + L(state.index_status),
          );
        }
      } finally {
        busy = false;
      }
    } else if (a === "doc-restore-version" && !demo) {
      if (busy) return;
      const id = cur.id,
        r = b.dataset.id;
      if (
        !confirm(
          L("Créer une nouvelle version à partir de cette ancienne version, sans effacer l’historique ?"),
        )
      )
        return;
      busy = true;
      try {
        const state = await api("/api/spaces/" + id + "/document-restore", {
          record: r,
          version: Number(b.dataset.version),
          rev: cur.rev,
          confirm: true,
        });
        if (cur.id === id) {
          cur = state;
          dialog.close();
          render();
          notify(
            state.duplicate
              ? L("Version déjà actuelle.")
              : L("Ancienne version restaurée comme nouvelle version."),
          );
        }
      } finally {
        busy = false;
      }
    } else if (a === "doc-text" && !demo) {
      const id = cur.id,
        r = b.dataset.id,
        result = await api("/api/spaces/" + id + "/documents/" + r + "/" + b.dataset.version + "/text");
      if (cur.id === id && editing?.r?.id === r && $("#managed-versions")) {
        $("#managed-versions").querySelector(".extracted-preview")?.remove();
        $("#managed-versions").insertAdjacentHTML(
          "beforeend",
          '<div class="extracted-preview"><p>' +
            esc(L(result.status)) +
            '</p><pre class="history-body">' +
            esc(result.text || L("Aucun texte extrait.")) +
            "</pre></div>",
        );
      }
    } else if (a === "doc-upload" && !demo) {
      if (busy) return;
      const id = cur.id,
        r = b.dataset.id,
        file = $("#managed-file")?.files[0];
      if (!file || file.size > 8 * 1024 * 1024) throw Error(L("Choisir un fichier de 8 Mio maximum."));
      if (!confirm(L("Déposer une nouvelle version chiffrée dans Operis ?"))) return;
      busy = true;
      b.disabled = true;
      try {
        const bytes = new Uint8Array(await file.arrayBuffer());
        let binary = "";
        for (let i = 0; i < bytes.length; i += 16384)
          binary += String.fromCharCode(...bytes.subarray(i, i + 16384));
        const state = await api("/api/spaces/" + id + "/upload", {
          record: r,
          name: file.name,
          data: btoa(binary),
          index: $("#managed-index").checked,
          classify: $("#managed-classify").checked,
          confirm: true,
          rev: cur.rev,
        });
        if (cur.id === id) {
          cur = state;
          dialog.close();
          render();
          notify(state.duplicate ? L("Version identique : aucun doublon.") : L("Version déposée."));
        }
      } finally {
        busy = false;
        b.disabled = false;
      }
    } else if (a === "review-project") {
      if (busy) return;
      b.disabled = true;
      try {
        await mutate({ action: "review", id: b.dataset.id });
      } finally {
        b.disabled = false;
      }
    } else if (a === "project-actions" || a === "project-docs")
      document.getElementById(a)?.scrollIntoView?.({ behavior: "smooth" });
    else if (a === "calendar-sync" && !demo) {
      if (busy) return;
      busy = true;
      b.disabled = true;
      const id = cur.id,
        day = selectedDay;
      try {
        const result = await intApi(id, "calendar-sync", { rev: cur.rev, date: day });
        if (cur.id === id) {
          cur = result;
          render();
          notify(L("Disponibilités chargées."));
        }
      } finally {
        busy = false;
        b.disabled = false;
      }
    } else if (a === "new") showEditor(b.dataset.kind, null, b.dataset.project || "");
    else if (a === "edit") {
      const r = by(b.dataset.id);
      if (r) showEditor(r.kind, r);
    } else if (a === "space-new") spaceEditor();
    else if (a === "filter") {
      filter = b.dataset.filter;
      render();
    } else if (a === "project") {
      view = "projects";
      query = "";
      projectId = b.dataset.id;
      render();
    } else if (a === "project-back") {
      projectId = "";
      render();
    } else if (a === "search-clear") {
      query = "";
      render();
    } else if (["overdue", "waiting", "today-due"].includes(a)) {
      view = "tasks";
      filter = a === "today-due" ? "today" : a;
      render();
    } else if (a === "guided-toggle")
      await mutate({ action: "prefs", prefs: { ...cur.prefs, guided: !cur.prefs.guided } });
    else if (a === "concentrate")
      await mutate({ action: "prefs", prefs: { ...cur.prefs, concentration: !cur.prefs.concentration } });
    else if (a === "trash") {
      const r = by(b.dataset.id);
      if (!r) return;
      const msg = r.kind === "project" ? L("Mettre ce projet et ses éléments actifs rattachés à la corbeille ?") :
        r.kind === "task" ? L("Mettre cette tâche, ses sous-tâches et créneaux liés à la corbeille ?") :
        L("Mettre ce créneau à la corbeille ?");
      if (confirm(msg)) {
        await mutate({action:"trash",id:r.id,confirm:true});
        dialog.close();
      }
    } else if (a === "untrash") {
      if (confirm(L("Restaurer tous les éléments de ce groupe ?"))) await mutate({action:"untrash",id:b.dataset.id,confirm:true});
    } else if (a === "restore") {
      await mutate({ action: "restore", id: b.dataset.id });
    } else if (a === "archive") {
      if (confirm(L("Archiver cet élément ? Les références actives doivent d’abord être retirées."))) {
        await mutate({ action: "archive", id: b.dataset.id });
        dialog.close();
      }
    } else if (a === "workload-mode") {
      workloadMode=b.dataset.mode; render();
    } else if (a === "workload-today") {
      workloadDay=today; render();
    } else if (a === "agenda-mode") {
      agendaMode = b.dataset.mode;
      render();
    } else if (a === "period-prev" || a === "period-next") {
      const n = a === "period-prev" ? -1 : 1;
      if (agendaMode === "week") selectedDay = dayPlus(selectedDay, n * 7);
      else {
        const d = new Date(selectedDay + "T12:00:00");
        selectedDay = iso(new Date(d.getFullYear(), d.getMonth() + n, 1));
      }
      render();
    } else if (a === "day-prev" || a === "day-next" || a === "day-today") {
      selectedDay = a === "day-today" ? today : dayPlus(selectedDay, a === "day-prev" ? -1 : 1);
      render();
    } else if (a === "all-slots" && planResult) {
      const f = $("#planner-result");
      f.querySelector(".slot-list:last-of-type").innerHTML = planResult.suggestions
        .map(
          (r, i) =>
            '<button class="slot" data-action="book" data-slot="' +
            i +
            '" ' +
            (!planTask ? "disabled" : "") +
            ">" +
            OperisPlanner.formatTime(r.start) +
            "–" +
            OperisPlanner.formatTime(r.end) +
            "</button>",
        )
        .join("");
      b.remove();
    } else if (a === "book" && planResult && planTask) {
      let t = by(planTask),
        r = planResult.suggestions[Number(b.dataset.slot)];
      if (!t || !r || !actionable(t)) return;
      const start = OperisPlanner.formatTime(r.start),
        end = OperisPlanner.formatTime(r.end);
      if (
        !confirm(
          L("Planifier «") +
            " " +
            t.title +
            (" " + L("» de") + " ") +
            start +
            (" " + L("à") + " ") +
            end +
            " ?",
        )
      )
        return;
      await mutate({
        action: "upsert",
        record: {
          kind: "event",
          title: t.title,
          project: t.project,
          task: t.id,
          date: planResult.date,
          start,
          end,
          body: L("Créneau de travail planifié"),
          margin: planResult.margin,
        },
      });
    } else if (a === "export-csv") {
      const safe = (v) => {
        let s = String(v ?? "");
        if (/^[\s]*[=+@-]/.test(s) || /^[\t\r\n]/.test(s)) s = "'" + s;
        return '"' + s.replaceAll('"', '""') + '"';
      };
      const data = [
        ["Titre", "Projet", "État", "Échéance", "Relance", "Priorité", "Durée (min)", "Interlocuteur"],
        ...tasks().map((t) => [
          t.title,
          pname(t),
          csvStatus[t.status],
          t.due,
          t.followup,
          t.priority,
          t.duration,
          by(t.contact)?.title || "",
        ]),
      ]
        .map((r) => r.map(safe).join(";"))
        .join("\r\n");
      const url = URL.createObjectURL(new Blob(["\uFEFF" + data], { type: "text/csv;charset=utf-8" }));
      const a = document.createElement("a");
      a.href = url;
      a.download = "Operis-taches-" + today + ".csv";
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 2000);
    } else if (a === "export") {
      const blob = new Blob(
        [
          JSON.stringify(
            {
              format: "operis-1",
              name: cur.name,
              records: cur.records,
              journal: cur.journal,
              prefs: cur.prefs,
            },
            null,
            2,
          ),
        ],
        { type: "application/json" },
      );
      const url = URL.createObjectURL(blob),
        link = document.createElement("a");
      link.href = url;
      link.download = "Operis-" + today + ".json";
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 2000);
    }
  } catch (e) {
    err(e);
  }
});

let integrationsState = null,
  integrationRows = null,
  aiResult = null,
  integrating = false;

function integrationsPage() {
  const intro = titlePage(
    L("Intégrations"),
    L("Aucun accès automatique. Les connexions sont propres à cet espace."),
    button(L("Retour aux paramètres"), "nav", 'data-view="settings"'),
  );
  if (demo)
    return (
      intro +
      card(
        L("Démonstration locale"),
        '<div class="card-body"><p>' +
          L(
            "Les connecteurs externes exigent le serveur privé. Aucun accès aux comptes dans ce fichier HTML.",
          ) +
          "</p><p>" +
          L(
            "NAS, Drive, Calendar, Gmail, Google Contacts, OpenAI, Gemini, Claude et Mistral sont disponibles dans le serveur après configuration.",
          ) +
          '</p><label class="field">' +
          L("Importer une transcription TXT ou Markdown") +
          '<input type="file" id="transcript" accept=".txt,.md,text/plain"></label></div>',
      )
    );
  if (!integrationsState)
    return (
      intro +
      card(
        L("Connexions"),
        '<div class="card-body"><p>' +
          L("Vérification de la configuration…") +
          "</p>" +
          button(L("Actualiser"), "int-refresh") +
          "</div>",
      )
    );
  let st = integrationsState;
  let controls = Object.entries(serviceNames)
    .map(([p, label]) => {
      let c = st[p] || {},
        enabled =
          p === "nas"
            ? c.enabled
            : ["openai", "gemini", "claude", "mistral"].includes(p)
              ? c.enabled
              : c.connected;
      let act =
        p === "nas"
          ? enabled
            ? button(L("Parcourir"), "int-list", 'data-provider="nas"') +
              button(L("Retirer l’accès"), "int-nas-disable")
            : L("Autorisation NAS requise")
          : ["openai", "gemini", "claude", "mistral"].includes(p)
            ? enabled
              ? button(L("Désactiver"), "int-ai-disable", 'data-provider="' + p + '"')
              : L("Désactivé — configuration SSH")
            : p === "calendar-write" && enabled
              ? (st.calendar_bridge?.created
                  ? button(L("Synchroniser"), "int-calendar-exchange", 'data-op="sync"') +
                    button(L("Synchroniser avec annulations"), "int-calendar-exchange", 'data-op="delete"')
                  : button(L("Créer un agenda Operis dans Google"), "int-calendar-exchange", 'data-op="create"')) +
                button(L("Déconnecter"), "int-disconnect", 'data-provider="' + p + '"')
            : enabled
              ? button(L("Consulter"), "int-list", 'data-provider="' + p + '"') +
                button(L("Déconnecter"), "int-disconnect", 'data-provider="' + p + '"')
              : c.configured
                ? button(L("Connecter"), "int-oauth", 'data-provider="' + p + '"')
                : L("Client OAuth à configurer");
      return (
        '<div class="record"><div class="record-main"><strong>' +
        label +
        '</strong><div class="meta">' +
        (enabled
          ? "<span class='badge green'>" + L("Autorisé localement") + "</span>"
          : "<span class='badge'>" + L("Inactif") + "</span>") +
        (p === "calendar-write" && enabled && st.calendar_bridge?.last_sync ? esc(st.calendar_bridge.last_sync) : "") +
        (c.model ? esc(c.model) : "") +
        (p === "nas" && enabled ? esc((c.brand || "generic") + " / " + (c.transport || "local")) : "") +
        '</div></div><div class="int-actions">' +
        act +
        "</div></div>"
      );
    })
    .join("");
  let results = "";
  if (integrationRows) {
    const v = integrationRows;
    results = card(
      serviceNames[v.provider],
      " <div class='card-body'><p class='muted'>" +
        esc(
          v.provider === "calendar"
            ? L("Instantané du calendrier principal –") +
                " " +
                v.date +
                L(
                  ". Les journées entières et événements traversant minuit doivent être contrôlés sur Google.",
                )
            : v.provider === "gmail"
              ? L("Métadonnées de la boîte de réception, sans corps du message.")
              : v.provider === "nas"
                ? L("Dossier :") + " " + (v.path || "/")
                : L("Dossier Drive :") + " " + (v.folder || "racine"),
        ) +
        "</p>" +
        (v.truncated
          ? "<p class='muted'>" +
            L("Résultats partiels.") +
            " " +
            (v.next ? L("Page suivante disponible.") : L("Affiner le dossier.")) +
            "</p>"
          : "") +
        (v.provider === "calendar"
          ? '<label class="field">Date<input type="date" id="calendar-date" value="' +
            esc(v.date) +
            '"></label>' +
            button(L("Consulter cette date"), "int-date")
          : "") +
        (v.provider === "nas" && v.path ? button(L("Dossier parent"), "int-parent") : "") +
        (v.provider === "drive" && v.folder ? button(L("Retour à la racine"), "int-root") : "") +
        ('<label class="field">' +
          L("Rattacher au projet (facultatif)") +
          '<select id="integration-project"><option value="">' +
          L("Sans projet") +
          "</option>") +
        projects()
          .map((p) => '<option value="' + p.id + '">' + esc(p.title) + "</option>")
          .join("") +
        "</select></label></div>" +
        v.items
          .map(
            (r, i) =>
              '<div class="record"><div class="record-main"><div class="record-title">' +
              esc(r.title) +
              '</div><div class="meta">' +
              esc(r.detail || r.path || "") +
              "</div></div>" +
              (r.folder
                ? button(L("Ouvrir"), "int-folder", 'data-index="' + i + '"')
                : r.token
                  ? button(L("Référencer"), "int-select", 'data-index="' + i + '"', "primary")
                  : '<span class="muted">' + L("Consultation seule") + "</span>") +
              "</div>",
          )
          .join("") +
        (v.items.length ? "" : '<p class="empty">' + L("Aucun résultat.") + "</p>") +
        (v.next ? '<div class="card-body">' + button(L("Page suivante"), "int-next") + "</div>" : ""),
    );
  }
  const enabled = ["openai", "gemini", "claude", "mistral"].filter((p) => st[p]?.enabled);
  let ia = enabled.length
    ? '<form id="ai-form"><div class="fields">' +
      selectField(
        "provider",
        L("Fournisseur"),
        enabled.map((p) => [p, serviceNames[p]]),
        enabled[0],
      ) +
      selectField(
        "mode",
        "Action",
        [
          ["summary", L("Résumé")],
          ["actions", L("Extraire les actions")],
          ["rewrite", L("Reformuler")],
        ],
        "summary",
      ) +
      ('<label class="field full">' +
        L("Extrait exact à transmettre") +
        '<textarea name="text" maxlength="4000" required placeholder="' +
        L("Coller uniquement un extrait autorisé.") +
        '"></textarea></label><label class="field full"><span><input type="checkbox" name="consent" required> ' +
        L("Je confirme que cet extrait peut être transmis au fournisseur choisi.") +
        '</span></label></div><button class="primary" type="submit">' +
        L("Envoyer à l’IA") +
        '</button></form><p class="muted">' +
        L("512 tokens de sortie demandés au maximum,") +
        " ") +
      st.ai_limit +
      (" " + L("tentatives quotidiennes par espace. Aujourd’hui :") + " ") +
      esc(st.ai_meter?.attempts ?? 0) +
      (" " + L("tentatives ·") + " ") +
      esc(st.ai_meter?.reported_total ?? 0) +
      (" " + L("tokens déclarés ·") + " ") +
      esc(st.ai_meter?.unreported ?? 0) +
      (" " +
        L(
          "sans compteur total. Cache local des réponses identiques pendant 24 h. Aucun autre contenu de l’espace transmis.",
        ) +
        "</p>")
    : '<p class="muted">' +
      L("Désactivé. L’administrateur doit autoriser un fournisseur et un modèle pour cet espace.") +
      "</p>";
  if (aiResult)
    ia +=
      '<div class="section-title"><h3>' +
      L("Proposition à vérifier") +
      '</h3><p class="muted">' +
      (aiResult.cached ? L("Cache local : aucun nouvel appel.") : L("Appel fournisseur effectué.")) +
      (" " + L("· Tokens entrée :") + " ") +
      esc(aiResult.usage.input ?? L("non communiqué")) +
      (" " + L("· sortie :") + " ") +
      esc(aiResult.usage.output ?? L("non communiqué")) +
      (" " + L("· total :") + " ") +
      esc(aiResult.usage.total ?? L("non communiqué")) +
      '</p><textarea readonly rows="8">' +
      esc(aiResult.text) +
      "</textarea>" +
      button(L("Reprendre dans une note"), "int-ai-note") +
      "</div>";
  return (
    intro +
    '<div class="stack">' +
    card(L("Connexions de cet espace"), controls) +
    results +
    card(
      L("Importer une transcription"),
      '<div class="card-body"><label class="field">' +
        L("Fichier TXT / Markdown (16 000 caractères maximum)") +
        '<input type="file" id="transcript" accept=".txt,.md,text/plain"></label><p class="muted">' +
        L(
          "Aucune IA, aucun téléversement externe. Vérifier le texte dans l’éditeur avant enregistrement.",
        ) +
        "</p></div>",
    ) +
    card(L("Assistant facultatif"), '<div class="card-body">' + ia + "</div>") +
    "</div>"
  );
}
const activeIntegration = (id) => cur?.id === id && view === "integrations";
const intApi = (id, op, body) => api("/api/spaces/" + id + "/integrations" + (op ? "/" + op : ""), body);
async function loadIntegrations() {
  if (demo) return;
  const id = cur.id;
  try {
    const status = await intApi(id, "");
    if (activeIntegration(id)) {
      integrationsState = status;
      render();
    }
  } catch (e) {
    if (activeIntegration(id)) err(e);
  }
}
async function loadRows(p, params = {}) {
  const id = cur.id;
  const body = { provider: p, path: "", folder: "", date: selectedDay || today, ...params };
  const data = await intApi(id, p === "nas" ? "nas" : "google", body);
  if (activeIntegration(id)) {
    integrationRows = { ...body, ...data, provider: p };
    render();
  }
}
async function integrationAction(a, b) {
  if (demo || integrating) return;
  integrating = true;
  b.disabled = true;
  const id = cur.id,
    p = b.dataset.provider;
  try {
    if (a === "int-refresh") await loadIntegrations();
    else if (a === "int-calendar-exchange") {
      const op = b.dataset.op;
      const msg = op === "create" ? L("Créer un agenda secondaire Operis dans Google ?") :
        op === "delete" ? L("Synchroniser et autoriser la suppression des événements archivés non modifiés dans Google ?") :
        L("Synchroniser les événements sélectionnés et importer ceux de l’agenda Operis Google ?");
      if (confirm(msg)) {
        const r = await intApi(id, "calendar-exchange", {action: op === "create" ? "create" : "sync", confirm: true, delete: op === "delete", rev: cur.rev});
        if (activeIntegration(id)) {
          if (r.state) cur = r.state;
          await loadIntegrations();
          if (r.changes) alert(Object.entries(r.changes).map(([k,v]) => L(k) + " : " + v).join("\n"));
          else notify(L("Agenda Google créé"));
        }
      }
    }
    else if (a === "int-list") await loadRows(p);
    else if (a === "int-oauth") {
      const r = await intApi(id, "oauth", { provider: p });
      if (activeIntegration(id) && r.url.startsWith("https://accounts.google.com/")) location.assign(r.url);
    } else if (a === "int-disconnect" || a === "int-ai-disable" || a === "int-nas-disable") {
      if (confirm(L("Désactiver cette connexion dans cet espace ?"))) {
        await intApi(
          id,
          a === "int-disconnect" ? "disconnect" : a === "int-nas-disable" ? "nas-disable" : "ai-disable",
          { provider: p },
        );
        if (activeIntegration(id)) {
          integrationRows = null;
          aiResult = null;
          await loadIntegrations();
        }
      }
    } else if (a === "int-folder") {
      const v = integrationRows,
        r = v.items[Number(b.dataset.index)];
      await loadRows(v.provider, v.provider === "nas" ? { path: r.path } : { folder: r.path });
    } else if (a === "int-parent")
      await loadRows("nas", { path: integrationRows.path.split("/").slice(0, -1).join("/") });
    else if (a === "int-root") await loadRows("drive");
    else if (a === "int-date") await loadRows("calendar", { date: $("#calendar-date").value });
    else if (a === "int-next") {
      const v = integrationRows;
      await loadRows(v.provider, { date: v.date, folder: v.folder, page: v.next });
    } else if (a === "int-select") {
      const r = integrationRows.items[Number(b.dataset.index)];
      if (!r?.token) return;
      const result = await intApi(id, "select", {
        token: r.token,
        rev: cur.rev,
        project: $("#integration-project")?.value || "",
      });
      if (activeIntegration(id)) {
        cur = result;
        notify(result.duplicate ? L("Déjà référencé (aucun doublon).") : L("Référence enregistrée."));
      }
    } else if (a === "int-ai-note" && aiResult) {
      showEditor("note");
      fields.querySelector("[name=title]").value = L("Proposition IA à vérifier");
      fields.querySelector("[name=body]").value = aiResult.text;
    }
  } catch (e) {
    if (activeIntegration(id)) err(e);
  } finally {
    integrating = false;
    b.disabled = false;
  }
}
async function runAI(f) {
  if (demo || integrating) return;
  const id = cur.id,
    d = Object.fromEntries(new FormData(f));
  if (!d.consent) return;
  integrating = true;
  let sb = f.querySelector("button[type=submit]");
  sb.disabled = true;
  try {
    const r = await intApi(id, "ai", { provider: d.provider, mode: d.mode, text: d.text, consent: true });
    if (activeIntegration(id)) {
      aiResult = r;
      render();
    }
  } catch (e) {
    if (activeIntegration(id)) err(e);
  } finally {
    integrating = false;
    sb.disabled = false;
  }
}

if (!demo) {
  setInterval(() => refreshRevision(), 30000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refreshRevision(); });
  window.addEventListener("focus", () => refreshRevision());
}
refresh().catch((e) => {
  root.innerHTML =
    '<main class="loading"><h1>Operis</h1><p class="error">' +
    esc(e.message) +
    ("</p><p>" + L("Recharge la page ou vérifie le serveur.") + "</p></main>");
});
