"""Transactional relational persistence of the existing Operis API model.

Version 1: per-object rows, typed detail tables, scoped foreign keys, journal rows.
The JSON API continues to be a projection, never the canonical object collection.
"""
import json
import sqlite3

SCHEMA = 2
WORKFLOW_FIELDS = {"reference":"TEXT","source_ref":"TEXT","resume_condition":"TEXT","institutional_due":"TEXT","followup_policy":"TEXT"}
# Explicit scalar fields (other bounded, structured properties are per-object extensions).
DETAILS = {
    "project": ("projects", {"activity":"TEXT","status":"TEXT","due":"TEXT","next_review":"TEXT","favorite":"BOOL","reviewed_at":"TEXT","document_aliases":"TEXT", **WORKFLOW_FIELDS}),
    "task": ("tasks", {"status":"TEXT","priority":"INTEGER","due":"TEXT","duration":"INTEGER","followup":"TEXT","contact":"REF","parent":"REF","repeat":"TEXT","repeat_interval":"INTEGER","repeat_until":"TEXT","repeat_anchor":"INTEGER","series_next":"TEXT", **WORKFLOW_FIELDS,"actual_minutes":"INTEGER"}),
    "event": ("calendar_events", {"date":"TEXT","end_date":"TEXT","all_day":"BOOL","busy":"BOOL","category":"TEXT","start":"TEXT","end":"TEXT","task":"REF","margin":"INTEGER","google_sync":"BOOL"}),
    "document": ("documents", {"check":"TEXT","location":"TEXT","category":"TEXT","classification":"TEXT","tags":"TEXT"}),
    "contact": ("contacts", {"organisation":"TEXT","email":"TEXT","phone":"TEXT"}),
    "note": ("notes", {}),
    "decision": ("decisions", {}),
}
CORE = {"id","kind","title","body","project","created","updated","archived","external"}
LINKS = {"contact":"contacts","parent":"tasks","task":"tasks"}


def dump(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",",":"))


def schema_version(c):
    if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migrations'").fetchone():
        return 0
    versions = [r[0] for r in c.execute("SELECT version FROM schema_migrations ORDER BY version")]
    if not versions or versions[-1] > SCHEMA or versions != list(range(1, versions[-1] + 1)):
        raise ValueError("Version de schéma inconnue ou incomplète.")
    return versions[-1]


def create_schema(c):
    # No executescript: it would commit the caller's migration transaction.
    c.execute("""CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)""")
    c.execute("""CREATE TABLE records(
      space TEXT NOT NULL REFERENCES spaces(id), id TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('project','task','event','document','contact','note','decision')),
      position INTEGER NOT NULL CHECK(position>=0), title TEXT NOT NULL, body TEXT NOT NULL,
      project_id TEXT, created TEXT NOT NULL, updated TEXT NOT NULL, archived INTEGER NOT NULL CHECK(archived IN (0,1)),
      extension TEXT NOT NULL CHECK(json_valid(extension)), PRIMARY KEY(space,id), UNIQUE(space,id,kind),
      FOREIGN KEY(space,project_id) REFERENCES projects(space,id) DEFERRABLE INITIALLY DEFERRED,
      CHECK(kind!='project' OR project_id IS NULL))""")
    for kind, (table, fields) in DETAILS.items():
        cols = ["space TEXT NOT NULL", "id TEXT NOT NULL",
                f"kind TEXT NOT NULL DEFAULT '{kind}' CHECK(kind='{kind}')"]
        for field, typ in fields.items():
            sqltype = "INTEGER" if typ == "BOOL" else "TEXT" if typ == "REF" else typ
            cols.append(f'"{field}" {sqltype}' + (f' CHECK("{field}" IN (0,1))' if typ == "BOOL" else ""))
        cols += ["PRIMARY KEY(space,id)", "FOREIGN KEY(space,id,kind) REFERENCES records(space,id,kind) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED"]
        for field, typ in fields.items():
            if typ == "REF":
                cols.append(f'FOREIGN KEY(space,"{field}") REFERENCES {LINKS[field]}(space,id) DEFERRABLE INITIALLY DEFERRED')
        c.execute(f"CREATE TABLE {table}({','.join(cols)})")
    c.execute("""CREATE TABLE external_references(
      space TEXT NOT NULL, record TEXT NOT NULL, provider TEXT NOT NULL, source_key TEXT NOT NULL,
      PRIMARY KEY(space,record), UNIQUE(space,provider,source_key),
      FOREIGN KEY(space,record) REFERENCES records(space,id) ON DELETE CASCADE)""")
    c.execute("""CREATE TABLE journal_entries(
      space TEXT NOT NULL REFERENCES spaces(id), position INTEGER NOT NULL, at TEXT NOT NULL, label TEXT NOT NULL,
      record TEXT, project TEXT, extension TEXT NOT NULL CHECK(json_valid(extension)), PRIMARY KEY(space,position))""")
    create_workflow_indexes(c)
    for sql in (
        "CREATE INDEX records_project ON records(space,project_id,archived,kind)",
        "CREATE INDEX records_kind ON records(space,kind,archived,position)",
        "CREATE INDEX tasks_due ON tasks(space,status,due)",
        "CREATE INDEX events_date ON calendar_events(space,date,end_date)",
        "CREATE INDEX journal_date ON journal_entries(space,at)",
        "CREATE INDEX documents_category ON documents(space,category)",
    ):
        c.execute(sql)


def create_workflow_indexes(c):
    for table in ("projects", "tasks"):
        c.execute(f"CREATE UNIQUE INDEX {table}_business_reference ON {table}(space,reference) WHERE reference IS NOT NULL AND reference!=''")


def read_state(c, row, *, legacy=False):
    if legacy:
        return json.loads(row["state"])
    space = row["id"]
    result = json.loads(row["settings"])
    records = {}
    for r in c.execute("SELECT * FROM records WHERE space=? ORDER BY position,id", (space,)):
        item = json.loads(r["extension"])
        item.update(id=r["id"], kind=r["kind"], title=r["title"], body=r["body"],
                    project=r["project_id"] or "", created=r["created"], updated=r["updated"],
                    archived=bool(r["archived"]))
        records[r["id"]] = item
    for kind, (table, fields) in DETAILS.items():
        seen = set()
        for row_detail in c.execute(f"SELECT * FROM {table} WHERE space=?", (space,)):
            rid = row_detail["id"]
            item = records[rid]
            if item["kind"] != kind:
                raise ValueError("Type relationnel incohérent.")
            seen.add(rid)
            for field, typ in fields.items():
                if field not in row_detail.keys():
                    continue
                value = row_detail[field]
                if value is not None:
                    item[field] = bool(value) if typ == "BOOL" else value
        if seen != {r["id"] for r in records.values() if r["kind"] == kind}:
            raise ValueError("Détail relationnel manquant.")
    for ref in c.execute("SELECT * FROM external_references WHERE space=?", (space,)):
        records[ref["record"]]["external"] = {"provider":ref["provider"],"key":ref["source_key"]}
    result["records"] = list(records.values())
    result["journal"] = []
    for r in c.execute("SELECT * FROM journal_entries WHERE space=? ORDER BY position", (space,)):
        item = json.loads(r["extension"])
        item.update(at=r["at"], label=r["label"])
        for field in ("record","project"):
            if r[field] is not None:
                item[field] = r[field]
        result["journal"].append(item)
    return result


def upsert(c, table, keys, values):
    fields = list(values)
    names = ",".join(f'"{f}"' for f in fields)
    placeholders = ",".join("?" for _ in fields)
    update = ",".join(f'"{f}"=excluded."{f}"' for f in fields if f not in keys)
    c.execute(f"INSERT INTO {table}({names}) VALUES ({placeholders}) ON CONFLICT({','.join(keys)}) DO UPDATE SET {update}", tuple(values.values()))


def write_state(c, space, state, *, old=None, bump=True):
    """Caller owns the write transaction. Store only changed object rows; no shadow snapshot."""
    if old is None:
        row = c.execute("SELECT * FROM spaces WHERE id=?", (space,)).fetchone()
        old = read_state(c, row)
    previous = {r["id"]:(i,r) for i,r in enumerate(old["records"])}
    incoming = {r["id"] for r in state["records"]}
    if len(incoming) != len(state["records"]):
        raise ValueError("Identifiants en double.")
    for rid in previous.keys() - incoming:
        c.execute("DELETE FROM records WHERE space=? AND id=?", (space,rid))
    for pos, r in enumerate(state["records"]):
        if previous.get(r["id"]) == (pos,r):
            continue
        table, fields = DETAILS[r["kind"]]
        extension = {k:v for k,v in r.items() if k not in CORE and k not in fields}
        values = {"space":space,"id":r["id"]}
        for field, typ in fields.items():
            if field not in r:
                values[field] = None
                continue
            value = r[field]
            if value is None or (typ == "REF" and not value):
                extension[field] = value
                value = None
            values[field] = int(value) if typ == "BOOL" and value is not None else value
        upsert(c,"records",("space","id"),{
            "space":space,"id":r["id"],"kind":r["kind"],"position":pos,
            "title":r["title"],"body":r["body"],"project_id":r["project"] or None,
            "created":r["created"],"updated":r["updated"],"archived":int(r["archived"]),
            "extension":dump(extension)})
        # Empty subtype maps still have the kind field, necessary for the composite FK.
        upsert(c,table,("space","id"),dict(values,kind=r["kind"]))
        if r.get("external"):
            ref = r["external"]
            upsert(c,"external_references",("space","record"),{"space":space,"record":r["id"],"provider":ref["provider"],"source_key":ref["key"]})
        else:
            c.execute("DELETE FROM external_references WHERE space=? AND record=?", (space,r["id"]))
    if old["journal"] != state["journal"]:
        c.execute("DELETE FROM journal_entries WHERE space=?", (space,))
        for pos, j in enumerate(state["journal"]):
            extra = {k:v for k,v in j.items() if k not in ("at","label","record","project")}
            c.execute("INSERT INTO journal_entries VALUES (?,?,?,?,?,?,?)",
                      (space,pos,j["at"],j["label"],j.get("record"),j.get("project"),dump(extra)))
    settings = {k:v for k,v in state.items() if k not in ("records","journal")}
    c.execute("UPDATE spaces SET settings=?,rev=rev+? WHERE id=?", (dump(settings),int(bump),space))


def migrate(c, validate, now):
    """Run inside BEGIN IMMEDIATE. Preserve all IDs, revision counters and payloads."""
    version = schema_version(c)
    if version == SCHEMA:
        return
    if version == 1:
        for kind in ("project", "task"):
            table, fields = DETAILS[kind]
            for field in list(WORKFLOW_FIELDS) + (["actual_minutes"] if kind == "task" else []):
                c.execute(f'ALTER TABLE {table} ADD COLUMN "{field}" {fields[field]}')
        create_workflow_indexes(c)
        c.execute("INSERT INTO schema_migrations VALUES (?,?)", (2,now()))
        return
    old = [(r["id"],json.loads(r["state"])) for r in c.execute("SELECT id,state FROM spaces")]
    for _, state in old:
        validate(state["records"])
    c.execute("ALTER TABLE spaces RENAME COLUMN state TO settings")
    create_schema(c)
    for space, state in old:
        write_state(c,space,state,old={"records":[],"journal":[]},bump=False)
        row = c.execute("SELECT * FROM spaces WHERE id=?", (space,)).fetchone()
        if read_state(c,row) != state:
            raise ValueError("Migration non fidèle : transaction annulée.")
    if c.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("Migration : liaison incohérente.")
    for version in range(1, SCHEMA + 1):
        c.execute("INSERT INTO schema_migrations VALUES (?,?)", (version,now()))


def create_space(c, space, owner, name, state):
    c.execute("INSERT INTO spaces(id,owner,name,rev,settings) VALUES (?,?,?,0,'{}')", (space,owner,name))
    write_state(c,space,state,old={"records":[],"journal":[]},bump=False)
