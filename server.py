"""Operis. Single-instance, private HTTP over localhost/SSH. AGPL-3.0."""

import argparse, base64, csv, io, datetime as dt, getpass, hashlib, hmac, json, os, re, secrets, sqlite3, sys, time, uuid, threading, tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs, quote
from contextlib import contextmanager
from connectors import Integrations, ConnectorError, SCOPES
from proxy_access import ProxyAccess, CALLBACK
from vault import Vault, VaultError
from exports import docx_report, xlsx_tasks
import advanced
import relational
from calendar import monthrange

ROOT = Path(__file__).resolve().parent
from version import VERSION

LIMIT = 4 * 1024 * 1024
UPLOAD_LIMIT = ((advanced.MAX_FILE + 2) // 3) * 4 + 128 * 1024
KINDS = {"task", "project", "note", "document", "event", "decision", "contact"}
STATUSES = {"inbox", "todo", "doing", "waiting", "done", "suspended", "cancelled", "not_applicable"}
DEFAULT_PREFS = {
    "start": "09:00",
    "end": "17:00",
    "margin": 15,
    "concentration": False,
    "theme": "standard",
    "large_text": False,
    "guided": False,
}


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="microseconds")


def uid():
    return uuid.uuid4().hex


class Problem(Exception):
    def __init__(self, status, message):
        self.status = status
        self.message = message


def require(condition, message="Données invalides.", status=400):
    if not condition:
        raise Problem(status, message)


def string(value, maxlen=200, required=False):
    require(
        isinstance(value, str) and len(value) <= maxlen and (not required or value.strip()),
        "Texte manquant ou trop long.",
    )
    return value.strip()


def date(value):
    if not value:
        return ""
    require(isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value), "Date invalide.")
    try:
        dt.date.fromisoformat(value)
    except ValueError:
        raise Problem(400, "Date invalide.")
    return value


def clock(value):
    require(
        isinstance(value, str) and re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value),
        "Heure invalide.",
    )
    return value


def integer(value, lo, hi):
    require(type(value) is int and lo <= value <= hi, "Valeur numérique invalide.")
    return value


def prefs(value):
    require(isinstance(value, dict))
    start, end = clock(value.get("start")), clock(value.get("end"))
    require(start < end, "La fin doit suivre le début.")
    mode = value.get("concentration", False)
    require(type(mode) is bool)
    theme = value.get("theme", "standard")
    large = value.get("large_text", False)
    guided = value.get("guided", False)
    require(
        theme in ("standard", "contrast", "bleu") and type(large) is bool and type(guided) is bool,
        "Préférences visuelles invalides.",
    )
    return {
        "start": start,
        "end": end,
        "margin": integer(value.get("margin"), 0, 240),
        "concentration": mode,
        "theme": theme,
        "large_text": large,
        "guided": guided,
    }


def clean_record(raw, old=None, keep_id=False):
    require(isinstance(raw, dict))
    kind = raw.get("kind")
    require(isinstance(kind, str) and kind in KINDS, "Type inconnu.")
    if old:
        require(old["kind"] == kind, "Le type ne peut pas changer.")
    record = {
        "id": old["id"] if old else (raw.get("id") if keep_id else uid()),
        "kind": kind,
        "title": string(raw.get("title", ""), 180, True),
        "body": string(raw.get("body", ""), 16000),
        "project": string(raw.get("project", ""), 32),
        "created": old["created"] if old else now(),
        "updated": now(),
        "archived": old.get("archived", False) if old else False,
    }
    if keep_id:
        require(
            isinstance(record["id"], str) and re.fullmatch(r"[a-f0-9]{32}", record["id"]),
            "Identifiant invalide.",
        )
        record["created"] = string(raw.get("created", now()), 40)
        record["updated"] = string(raw.get("updated", now()), 40)
        require(type(raw.get("archived", False)) is bool)
        record["archived"] = raw.get("archived", False)
    if old and old.get("trash_group") or keep_id and raw.get("trash_group"):
        source = old or raw
        group = source.get("trash_group")
        require(isinstance(group, str) and re.fullmatch(r"[a-f0-9]{32}",group) and record["archived"], "Corbeille incohérente.")
        record["trash_group"] = group
        record["trashed_at"] = string(source.get("trashed_at",""),40,True)
    if kind in ("project", "task"):
        previous = old or {}
        ref = string(raw.get("reference", previous.get("reference", "")), 10)
        require(not ref or re.fullmatch(("DOS" if kind == "project" else "ACT") + r"-[0-9]{6}", ref), "Référence métier invalide.")
        require(not previous.get("reference") or previous["reference"] == ref, "Référence métier stable : modification interdite.")
        record["reference"] = ref
        for field in ("source_ref", "resume_condition"):
            record[field] = string(raw.get(field, previous.get(field, "")), 1000)
        record["institutional_due"] = date(raw.get("institutional_due", previous.get("institutional_due", "")))
        record["followup_policy"] = raw.get("followup_policy", previous.get("followup_policy", "unspecified"))
        require(record["followup_policy"] in ("unspecified", "allowed", "forbidden"), "Consigne de relance invalide.")
    if kind == "project":
        require(not record["project"], "Projet parent non pris en charge.")
        record["activity"] = string(raw.get("activity", ""), 80)
        record["document_aliases"] = string(
            raw.get("document_aliases", old.get("document_aliases", "") if old else ""), 500
        )
        record["status"] = raw.get("status", "doing")
        require(record["status"] in ["doing", "waiting", "done", "suspended", "information"])
        record["due"] = date(raw.get("due", ""))
        record["next_review"] = date(raw.get("next_review", ""))
        fav = raw.get("favorite", False)
        require(type(fav) is bool)
        record["favorite"] = fav
        record["reviewed_at"] = (
            old.get("reviewed_at", "")
            if old
            else string(raw.get("reviewed_at", ""), 40)
            if keep_id
            else ""
        )
    if kind == "task":
        record["status"] = raw.get("status", "inbox")
        require(record["status"] in STATUSES)
        record["priority"] = integer(raw.get("priority", 2), 1, 3)
        record["due"] = date(raw.get("due", ""))
        estimate = raw.get("duration", (old or {}).get("duration"))
        record["duration"] = None if estimate is None else integer(estimate, 1, 1440)
        actual = raw.get("actual_minutes", (old or {}).get("actual_minutes"))
        record["actual_minutes"] = None if actual is None else integer(actual, 0, 1000000)
        record["followup"] = date(raw.get("followup", ""))
        record["contact"] = string(raw.get("contact", ""), 32)
        record["parent"] = string(raw.get("parent", ""), 32)
        record["repeat"] = raw.get("repeat", "none")
        require(record["repeat"] in ("none", "daily", "weekdays", "weekly", "monthly", "yearly"), "Récurrence inconnue.")
        record["repeat_interval"] = integer(1 if raw.get("repeat_interval") is None else raw["repeat_interval"], 1, 52)
        record["repeat_until"] = date(raw.get("repeat_until", ""))
        scheduled = (old or {}).get("occurrence_date") or (raw.get("occurrence_date") if keep_id else "") or record["due"]
        require(not record["repeat_until"] or not scheduled or record["repeat_until"] >= scheduled, "Fin de répétition avant l’échéance.")
        record["repeat_anchor"] = integer(raw.get("repeat_anchor", int(record["due"][-2:]) if record["due"] else 1), 1, 31)
        require(
            record["repeat"] == "none" or record["due"],
            "Une tâche récurrente doit avoir une échéance.",
        )
        steps = raw.get("steps", old.get("steps", []) if old else [])
        require(isinstance(steps, list) and len(steps) <= 12, "12 étapes maximum.")
        record["steps"] = []
        for step in steps:
            require(isinstance(step, dict) and type(step.get("done")) is bool, "Étape invalide.")
            record["steps"].append(
                {"title": string(step.get("title", ""), 180, True), "done": step["done"]}
            )
        require(
            len({x["title"] for x in record["steps"]}) == len(record["steps"]), "Étapes en double."
        )
        record["series_next"] = (
            old.get("series_next", "")
            if old
            else string(raw.get("series_next", ""), 32)
            if keep_id
            else ""
        )
        # Server-owned recurrence identity and last follow-up marker, preserved in backups.
        trusted = old if old is not None else raw if keep_id else {}
        if trusted.get("series_id"):
            series = trusted["series_id"]
            require(isinstance(series, str) and re.fullmatch(r"[a-f0-9]{32}", series), "Identité de série invalide.")
            record["series_id"] = series
            record["occurrence_date"] = date(trusted.get("occurrence_date"))
            require(record["occurrence_date"], "Date théorique manquante.")
            record["repeat_anchor"] = int(record["occurrence_date"][-2:]) if not trusted.get("repeat_anchor") else integer(trusted["repeat_anchor"], 1, 31)
        if trusted.get("series_stopped"):
            require(trusted["series_stopped"] is True, "Arrêt de série invalide.")
            record["series_stopped"] = True
        if trusted.get("last_followup_at"):
            record["last_followup_at"] = string(trusted["last_followup_at"], 40, True)
    if kind == "document":
        record["check"] = raw.get("check", "unverified")
        require(record["check"] in ["expected", "unverified", "verified"])
        record["location"] = string(raw.get("location", ""), 2000, record["check"] != "expected")
        record["category"] = string(raw.get("category", ""), 100)
        record["classification"] = (
            old.get("classification", "manuel")
            if old and old.get("category", "") == record["category"]
            else "manuel"
            if record["category"]
            else ""
        )
        if keep_id:
            record["classification"] = string(
                raw.get("classification", record["classification"]), 80
            )
        record["tags"] = string(raw.get("tags", ""), 250)
        if old and old.get("location") == "operis:local":
            require(
                record["location"] == "operis:local", "Document géré : emplacement protégé.", 409
            )
            require(
                record["check"] != "expected",
                "Une pièce déposée ne peut pas redevenir une pièce attendue.",
                409,
            )
        elif not keep_id:
            require(record["location"] != "operis:local", "Utiliser le dépôt de fichier explicite.")
    if kind == "contact":
        record["organisation"] = string(raw.get("organisation", ""), 180)
        record["email"] = string(raw.get("email", ""), 250)
        record["phone"] = string(raw.get("phone", ""), 60)
    if kind in ("note", "decision"):
        history = list(old.get("history", [])) if old else raw.get("history", []) if keep_id else []
        require(isinstance(history, list) and len(history) <= 10, "Historique invalide.")
        history = [
            {
                "at": string(x.get("at", ""), 40),
                "title": string(x.get("title", ""), 180, True),
                "body": string(x.get("body", ""), 16000),
            }
            for x in history
        ]
        if old and (record["title"], record["body"]) != (old["title"], old["body"]):
            history.append({"at": old["updated"], "title": old["title"], "body": old["body"]})
        record["history"] = history[-10:]
    if kind == "event":
        record["date"] = date(raw.get("date", ""))
        require(record["date"], "Date requise.")
        record["all_day"] = raw.get("all_day", False)
        record["busy"] = raw.get("busy", True)
        require(type(record["all_day"]) is bool and type(record["busy"]) is bool)
        record["end_date"] = date(raw.get("end_date") or record["date"]) if record["all_day"] else record["date"]
        require(record["date"] <= record["end_date"], "Date de fin avant le début.")
        record["category"] = string(raw.get("category", ""), 100)
        record["google_sync"] = raw.get("google_sync", False)
        require(type(record["google_sync"]) is bool)
        require(not record["google_sync"] or not (old or raw).get("external"), "Référence externe protégée.")
        record["start"], record["end"] = ("00:00", "24:00") if record["all_day"] else (clock(raw.get("start")), clock(raw.get("end")))
        require(record["start"] < record["end"], "Fin après le début, dans la même journée.")
        record["task"] = string(raw.get("task", ""), 32)
        record["margin"] = integer(raw.get("margin", 0), 0, 240)
    # Trusted provenance only from connector import or validated backup; immutable on normal edits.
    ext = (old or {}).get("external") if old else raw.get("external") if keep_id else None
    if ext:
        require(
            isinstance(ext, dict)
            and ext.get("provider") in ("nas", "drive", "calendar", "gmail", "people")
            and isinstance(ext.get("key"), str)
            and re.fullmatch(r"[a-f0-9]{64}", ext["key"]),
            "Provenance invalide.",
        )
        require(
            (ext["provider"] == "calendar" and kind == "event")
            or (ext["provider"] == "people" and kind == "contact")
            or (ext["provider"] in ("nas", "drive", "gmail") and kind == "document"),
            "Type de référence invalide.",
        )
        record["external"] = {"provider": ext["provider"], "key": ext["key"]}
        if old:
            fixed = (
                ("date", "start", "end", "title", "all_day", "end_date", "busy")
                if kind == "event"
                else ()
                if kind == "contact"
                else ("location",)
            )
            require(
                all(record.get(k) == old.get(k, {"all_day": False, "end_date": old.get("date"), "busy": True}.get(k)) for k in fixed),
                "Référence externe protégée ; modifier la source, pas le lien.",
                409,
            )
    return record


def validate_links(records):
    require(len(records) <= 5000, "Limite de 5 000 objets.")
    by = {r["id"]: r for r in records}
    require(len(by) == len(records), "Identifiants en double.")
    refs = [(r["external"]["provider"], r["external"]["key"]) for r in records if r.get("external")]
    require(len(refs) == len(set(refs)), "Références externes en double.")
    business = [r["reference"] for r in records if r.get("reference")]
    require(len(business) == len(set(business)), "Référence métier en double.")
    occurrences = [(r["series_id"], r.get("occurrence_date")) for r in records if r["kind"] == "task" and r.get("series_id")]
    require(len(occurrences) == len(set(occurrences)), "Occurrences de série en double.")
    for r in records:
        if r["project"]:
            p = by.get(r["project"])
            require(
                p and p["kind"] == "project" and (r["archived"] or not p["archived"]),
                "Projet absent ou archivé dans cet espace.",
            )
        if r.get("contact"):
            t = by.get(r["contact"])
            require(
                t and t["kind"] == "contact" and (r["archived"] or not t["archived"]),
                "Contact absent de cet espace.",
            )
        if r.get("parent"):
            t = by.get(r["parent"])
            require(
                t
                and t["kind"] == "task"
                and t["project"] == r["project"]
                and (r["archived"] or not t["archived"]),
                "Tâche parente absente ou dans un autre projet.",
            )
            seen = {r["id"]}
            anc = t
            while anc:
                require(anc["id"] not in seen, "Cycle de sous-tâches interdit.")
                seen.add(anc["id"])
                anc = by.get(anc.get("parent"))
        if r.get("task"):
            t = by.get(r["task"])
            require(
                t
                and t["kind"] == "task"
                and t["project"] == r["project"]
                and (r["archived"] or not t["archived"]),
                "Tâche absente, archivée ou projet différent.",
            )


def new_state():
    return {"records": [], "journal": [], "prefs": dict(DEFAULT_PREFS), "calendar_busy": {}}


def project_active(task, records):
    return not task.get("project") or any(p["id"] == task["project"] and p["kind"] == "project" and not p["archived"] and p["status"] == "doing" for p in records)


def recurrence_component(records, task):
    """Include archived/closed rows and backwards links. Never infer identity from title."""
    tasks = {r["id"]: r for r in records if r["kind"] == "task"}
    neighbors = {k: set() for k in tasks}
    series = {}
    for key, row in tasks.items():
        next_id = row.get("series_next")
        if next_id in tasks:
            neighbors[key].add(next_id)
            neighbors[next_id].add(key)
        if row.get("series_id"):
            previous = series.setdefault(row["series_id"], key)
            neighbors[key].add(previous)
            neighbors[previous].add(key)
    seen, pending = set(), [task["id"]]
    while pending:
        key = pending.pop()
        if key in seen:
            continue
        seen.add(key)
        pending.extend(neighbors[key] - seen)
    return [r for key, r in tasks.items() if key in seen]


def recurrence_issues(component):
    by_id = {r["id"]: r for r in component}
    dates = [r.get("occurrence_date") or r.get("due") for r in component]
    parents = {}
    identities = {r["series_id"] for r in component if r.get("series_id")}
    bad = len(identities) > 1 or any(not d for d in dates) or len(set(dates)) != len(dates)
    for r in component:
        n = r.get("series_next")
        if not n:
            continue
        if n not in by_id:
            bad = True
            continue
        parents[n] = parents.get(n, 0) + 1
        child = by_id[n]
        if (child.get("occurrence_date") or child.get("due") or "") <= (r.get("occurrence_date") or r.get("due") or ""):
            bad = True
    return bad or any(n > 1 for n in parents.values())


def prepare_recurrence(records, item, old, generating):
    if item["repeat"] == "none":
        return
    if not old:
        item.update(series_id=item["id"], occurrence_date=item["due"])
        return
    if not old.get("series_stopped") and not old.get("series_id") and not old.get("series_next") and old.get("repeat", "none") == "none" and not any(r.get("series_next") == old["id"] for r in records):
        item.update(series_id=item["id"], occurrence_date=item["due"])
        return
    component = recurrence_component(records, old)
    if any(r.get("series_stopped") for r in component):
        require(not generating and old.get("repeat") == item["repeat"], "Série arrêtée : créer une nouvelle tâche pour reprendre.", 409)
        item["series_stopped"] = True
        return
    if recurrence_issues(component):
        require(not generating, "Série incohérente : arrêter la série avant de poursuivre.", 409)
        return
    # Adopt only an unambiguous legacy chain; preserve its original dates BEFORE editing.
    series_id = next((r["series_id"] for r in component if r.get("series_id")), None)
    if not series_id:
        root = min(component, key=lambda x: (x.get("occurrence_date") or x.get("due") or "", x["id"]))
        series_id = root["id"]
    for row in component:
        row.setdefault("series_id", series_id)
        row.setdefault("occurrence_date", row.get("due"))
    item["series_id"] = series_id
    item["occurrence_date"] = old["occurrence_date"]
    # Reporting the occurrence never changes the original monthly/yearly anchor.
    item["repeat_anchor"] = old.get("repeat_anchor") or int(item["occurrence_date"][-2:])


def apply_change(state, body):
    require(isinstance(body, dict))
    action = body.get("action")
    records = state["records"]
    item = None
    if action == "upsert":
        raw = body.get("record")
        require(isinstance(raw, dict))
        id = raw.get("id")
        old = next((x for x in records if x["id"] == id), None) if id else None
        require(not id or old, "Objet introuvable.", 404)
        require(not old or not old["archived"], "Objet archivé.")
        item = clean_record(raw, old)
        generating = (item["kind"] == "task" and item["status"] == "done" and item.get("repeat") != "none"
                      and not item.get("series_next") and (not old or old["status"] in ("inbox", "todo", "doing", "waiting"))
                      and project_active(item, records))
        if item["kind"] == "task":
            prepare_recurrence(records, item, old, generating)
        if item["kind"] == "event" and item.get("task"):
            require(not item["all_day"], "Une tâche planifiée exige des heures.")
            if not old or any(old.get(k) != item.get(k) for k in ("task", "project", "date", "end_date", "start", "end")):
                task = next((r for r in records if r["id"] == item["task"] and r["kind"] == "task"), None)
                require(task and not task["archived"] and task["status"] in ("todo", "doing") and project_active(task, records), "Cette action n’est pas planifiable dans son état actuel.", 409)

            def minute(v):
                return int(v[:2]) * 60 + int(v[3:])

            for other in records:
                if (
                    other["kind"] == "event"
                    and not other["archived"]
                    and other.get("busy", True)
                    and other["date"] <= item["date"] <= other.get("end_date", other["date"])
                    and other["id"] != item["id"]
                    and not (
                        other.get("external", {}).get("provider") == "calendar"
                        and item["date"] in state.get("calendar_busy", {})
                    )
                ):
                    margin = item["margin"]
                    require(
                        minute(item["end"]) <= minute(other["start"]) - margin
                        or minute(item["start"]) >= minute(other["end"]) + margin,
                        "Créneau incompatible avec un rendez-vous ou sa marge.",
                        409,
                    )
            for a, b in state.get("calendar_busy", {}).get(item["date"], {}).get("ranges", []):
                require(
                    minute(item["end"]) <= a - item["margin"]
                    or minute(item["start"]) >= b + item["margin"],
                    "Créneau incompatible avec le calendrier Google chargé.",
                    409,
                )
        if old and item["kind"] == "task":
            for event in records:
                if event["kind"] == "event" and event.get("task") == item["id"]:
                    if event["project"] != item["project"] or (event["title"] == old["title"] and old["title"] != item["title"]):
                        event["project"] = item["project"]
                        if event["title"] == old["title"]:
                            event["title"] = item["title"]
                        event["updated"] = now()
        if old:
            records[records.index(old)] = item
        else:
            records.append(item)
        if generating:
            require(item.get("series_id") and item.get("occurrence_date"), "Série incohérente : arrêter la série avant de poursuivre.", 409)
            require(not item.get("series_stopped"), "Série arrêtée : créer une nouvelle tâche pour reprendre.", 409)
            d = dt.date.fromisoformat(item["occurrence_date"])
            repeat, interval = item["repeat"], item["repeat_interval"]
            try:
                if repeat in ("monthly", "yearly"):
                    y, m = divmod(d.year * 12 + d.month - 1 + interval * (12 if repeat == "yearly" else 1), 12)
                    next_due = d.replace(year=y, month=m+1, day=min(item["repeat_anchor"], monthrange(y,m+1)[1]))
                elif repeat == "weekdays":
                    next_due = d
                    for _ in range(interval):
                        next_due += dt.timedelta(days=1)
                        while next_due.weekday() >= 5:
                            next_due += dt.timedelta(days=1)
                else:
                    next_due = d + dt.timedelta(days=interval * (1 if repeat == "daily" else 7))
            except (ValueError, OverflowError):
                raise Problem(400, "Échéance de répétition hors limites.")
            scheduled = next_due.isoformat()
            if not item["repeat_until"] or scheduled <= item["repeat_until"]:
                same_series = [x for x in records if x["kind"] == "task" and x.get("series_id") == item["series_id"]]
                matches = [x for x in same_series if x.get("occurrence_date") == scheduled]
                require(len(matches) <= 1, "Série incohérente : arrêter la série avant de poursuivre.", 409)
                if matches:
                    require(not any(x["id"] != item["id"] and x.get("series_next") == matches[0]["id"] for x in same_series),
                            "Série incohérente : arrêter la série avant de poursuivre.", 409)
                    item["series_next"] = matches[0]["id"]
                else:
                    require(not any(x.get("occurrence_date", "") > scheduled for x in same_series),
                            "Série incohérente : arrêter la série avant de poursuivre.", 409)
                    # Names are only a collision warning, never an identity key.
                    require(not any(x["kind"] == "task" and x.get("series_id") != item["series_id"]
                        and x["title"].casefold().strip() == item["title"].casefold().strip()
                        and x.get("project") == item["project"] and (x.get("occurrence_date") or x.get("due")) == scheduled
                        and x.get("repeat") == repeat for x in records),
                        "Occurrence semblable dans une autre série : vérifier les doublons.", 409)
                    successor = clean_record({
                        **item, "status": "todo", "due": scheduled, "followup": "",
                        "parent": "", "reference": "", "actual_minutes": None, "institutional_due": "", "resume_condition": "", "followup_policy": "unspecified", "steps": [{"title": x["title"], "done": False} for x in item["steps"]],
                    })
                    successor.update(series_id=item["series_id"], occurrence_date=scheduled, repeat_anchor=item["repeat_anchor"])
                    item["series_next"] = successor["id"]
                    records.append(successor)
        prefix = ("Modification" if old else "Création")
        if old and item["kind"] == "task" and old["status"] != item["status"]:
            prefix = "Changement d’état"
            label = (prefix + " · " + item["title"] + " · " + old["status"] + " → " + item["status"])[:220]
        else:
            label = prefix + " · " + item["title"]
    elif action == "stop_series":
        require(body.get("confirm") is True, "Confirmation requise.")
        item = next((r for r in records if r["id"] == body.get("id") and r["kind"] == "task"), None)
        require(item and (item.get("series_id") or item.get("series_next") or item.get("repeat") not in (None, "none") or any(r.get("series_next") == item["id"] for r in records)), "Série introuvable.", 404)
        for r in recurrence_component(records, item):
            r.update(series_stopped=True, updated=now())
            if r["status"] not in ("done", "cancelled", "not_applicable"):
                r["repeat"] = "none"
        label = "Arrêt de série · " + item["title"]
    elif action == "followup_done":
        item = next((r for r in records if r["id"] == body.get("id") and r["kind"] == "task"), None)
        require(item and not item["archived"] and item["status"] == "waiting" and item.get("followup_policy") == "allowed"
                and item.get("followup") and project_active(item, records)
                and not any(p["id"] == item["project"] and p.get("followup_policy") == "forbidden" for p in records),
                "Relance non autorisée ou non planifiée.", 409)
        previous = item["followup"]
        next_date = date(body.get("next_date", ""))
        require(not next_date or next_date > previous, "La prochaine relance doit suivre la précédente.")
        item.update(followup=next_date, last_followup_at=now(), updated=now())
        label = "Relance enregistrée · " + item["title"]
    elif action in ("trash", "untrash"):
        require(body.get("confirm") is True, "Confirmation requise.")
        item = next((x for x in records if x["id"] == body.get("id")), None)
        require(item and item["kind"] in ("project","task","event"), "Objet introuvable.",404)
        if action == "trash":
            require(not item["archived"], "Objet déjà archivé.")
            affected = {item["id"]}
            if item["kind"] == "project":
                affected.update(x["id"] for x in records if x.get("project") == item["id"] and not x["archived"])
            elif item["kind"] == "task":
                while True:
                    more = {x["id"] for x in records if not x["archived"] and
                            (x.get("parent") in affected or x.get("task") in affected)}
                    if more <= affected:
                        break
                    affected.update(more)
            group, stamp = uid(), now()
            for x in records:
                if x["id"] in affected:
                    x.update(archived=True, trash_group=group, trashed_at=stamp, updated=stamp)
            label = "Corbeille · " + item["title"]
        else:
            group = item.get("trash_group")
            require(item["archived"] and group, "Élément absent de la corbeille.",404)
            for x in records:
                if x.get("trash_group") == group:
                    x.pop("trash_group",None)
                    x.pop("trashed_at",None)
                    x.update(archived=False, updated=now())
            label = "Restauration corbeille · " + item["title"]
    elif action in ("archive", "restore"):
        item = next((x for x in records if x["id"] == body.get("id")), None)
        require(item and not item.get("trash_group") and item["archived"] == (action == "restore"), "Objet introuvable.", 404)
        item["archived"] = action == "archive"
        item["updated"] = now()
        label = ("Archivage" if action == "archive" else "Restauration") + " · " + item["title"]
    elif action == "review":
        item = next(
            (
                x
                for x in records
                if x["id"] == body.get("id") and x["kind"] == "project" and not x["archived"]
            ),
            None,
        )
        require(item, "Projet introuvable.", 404)
        item["reviewed_at"] = now()
        label = "Reprise du dossier · " + item["title"]
    elif action == "prefs":
        state["prefs"] = prefs(body.get("prefs"))
        label = "Préférences modifiées"
    else:
        raise Problem(400, "Opération inconnue.")
    validate_links(records)
    state["journal"].append(
        {
            "at": now(),
            "label": label,
            **(
                {
                    "record": item["id"],
                    "project": item["id"] if item["kind"] == "project" else item["project"],
                }
                if item
                else {}
            ),
        }
    )
    state["journal"] = state["journal"][-1000:]
    return state


def imported_state(raw):
    require(
        isinstance(raw, dict) and raw.get("format") == "operis-1", "Format de sauvegarde inconnu."
    )
    require(isinstance(raw.get("records"), list), "Objets absents.")
    records = [clean_record(x, keep_id=True) for x in raw["records"]]
    for r in records:
        if r["kind"] == "document" and r["location"] == "operis:local":
            r.update(location="", check="expected")
    validate_links(records)
    journal = raw.get("journal", [])
    require(isinstance(journal, list) and len(journal) <= 1000)
    clean = []
    for j in journal:
        require(isinstance(j, dict))
        clean.append(
            {
                "at": string(j.get("at", ""), 40, True),
                "label": string(j.get("label", ""), 220, True),
                "record": string(j.get("record", ""), 32),
                "project": string(j.get("project", ""), 32),
            }
        )
    clean.append({"at": now(), "label": "Restauration dans un nouvel espace"})
    return {"records": records, "journal": clean[-1000:], "prefs": prefs(raw.get("prefs"))}


def csv_candidates(text, records):
    require(isinstance(text, str) and 0 < len(text) <= 200000, "CSV : 200 000 caractères maximum.")
    bystatus = {
        "Réception": "inbox",
        "À faire": "todo",
        "En cours": "doing",
        "En attente": "waiting",
        "Terminé": "done",
        **{x: x for x in STATUSES},
    }

    def lookup(kind, label):
        if not label:
            return ""
        matches = [
            r["id"]
            for r in records
            if r["kind"] == kind and not r["archived"] and r["title"] == label
        ]
        require(len(matches) == 1, "Référence CSV inconnue ou ambiguë : " + label[:100])
        return matches[0]

    def signature(r):
        return tuple(
            r.get(k, "")
            for k in (
                "title",
                "project",
                "status",
                "due",
                "followup",
                "priority",
                "duration",
                "contact",
            )
        )

    seen = {signature(r) for r in records if r["kind"] == "task" and not r["archived"]}
    out = []
    skipped = 0
    try:
        reader = csv.DictReader(io.StringIO(text.lstrip("﻿")), delimiter=";")
        allowed = {
            "Titre",
            "Projet",
            "État",
            "Échéance",
            "Relance",
            "Priorité",
            "Durée (min)",
            "Interlocuteur",
        }
        require(
            reader.fieldnames
            and "Titre" in reader.fieldnames
            and len(reader.fieldnames) == len(set(reader.fieldnames))
            and set(reader.fieldnames) <= allowed,
            "En-têtes CSV inconnues ; utiliser le modèle exporté.",
        )
        for i, row in enumerate(reader):
            require(i < 200, "CSV : 200 lignes maximum.")
            require(
                None not in row and all(v is not None for v in row.values()),
                "Ligne CSV incomplète.",
            )
            if not any(row.values()):
                continue
            val = row.get("État") or "À faire"
            require(val in bystatus, "État CSV inconnu.")
            try:
                priority = int(row.get("Priorité") or 2)
                duration = int(row.get("Durée (min)") or 60)
            except ValueError:
                raise Problem(400, "Priorité ou durée CSV invalide.")
            r = clean_record(
                {
                    "kind": "task",
                    "title": row["Titre"],
                    "project": lookup("project", row.get("Projet", "")),
                    "status": bystatus[val],
                    "due": row.get("Échéance", ""),
                    "followup": row.get("Relance", ""),
                    "priority": priority,
                    "duration": duration,
                    "contact": lookup("contact", row.get("Interlocuteur", "")),
                }
            )
            sig = signature(r)
            if sig in seen:
                skipped += 1
                continue
            seen.add(sig)
            out.append(r)
        return out, skipped
    except csv.Error:
        raise Problem(400, "CSV illisible.")


def reference_candidates(payload, records):
    """Import-only, explicit DOS/ACT references. Existing records never overwritten."""
    require(isinstance(payload, dict) and payload.get("format") == "operis-reference-1", "Format référentiel inconnu.")
    rows = payload.get("records")
    require(isinstance(rows,list) and 0 < len(rows) <= 200, "200 objets maximum.")
    byref = {r["reference"]:r for r in records if r.get("reference")}
    seen, new, skipped = set(), [], []
    common = {"kind","title","body","reference","source_ref","resume_condition","institutional_due","followup_policy","due","status"}
    fields = {"project":common|{"activity","next_review"}, "task":common|{"project_ref","priority","duration","actual_minutes","followup"}}
    for raw in rows:
        require(isinstance(raw,dict) and raw.get("kind") in ("project","task"), "Type de référentiel invalide.")
        require(set(raw)<=fields[raw["kind"]], "Champ de référentiel inconnu.")
        ref=raw.get("reference")
        require(isinstance(ref,str) and re.fullmatch(("DOS" if raw["kind"]=="project" else "ACT")+r"-[0-9]{6}",ref), "Référence DOS/ACT obligatoire.")
        require(ref not in seen, "Référence en double dans le fichier.")
        seen.add(ref)
        require("status" in raw, "État explicite obligatoire.")
    for raw in sorted(rows,key=lambda x:x["kind"]!="project"):
        ref=raw["reference"]
        data=dict(raw)
        project_ref=data.pop("project_ref","")
        require(isinstance(project_ref,str),"Référence dossier invalide.")
        if data["kind"]=="task" and project_ref:
            project=byref.get(project_ref)
            require(project and project["kind"]=="project" and not project["archived"], "Dossier de rattachement introuvable ou archivé.")
            data["project"]=project["id"]
        candidate=clean_record(data)
        old=byref.get(ref)
        if old:
            require(not old["archived"] and old["kind"]==candidate["kind"] and old["title"].casefold().strip()==candidate["title"].casefold().strip() and old.get("project","")==candidate.get("project",""), "Référence existante incompatible : "+ref,409)
            skipped.append({"reference":ref,"title":old["title"]})
            continue
        require(not any(r["kind"]==candidate["kind"] and not r["archived"] and r["title"].casefold().strip()==candidate["title"].casefold().strip() and r["project"]==candidate["project"] for r in records+new), "Titre déjà présent : attribuer sa référence dans Operis avant import.",409)
        new.append(candidate)
        byref[ref]=candidate
    validate_links(records+new)
    return new,skipped


class Store:
    def __init__(self, path):
        self.path = path
        self.auth_lock = threading.Lock()
        self.auth_failures = {}
        self.auth_slots = threading.BoundedSemaphore(4)
        self.upload_slots = threading.BoundedSemaphore(1)
        self.sessions = {}
        self.session_lock = threading.Lock()
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self.db() as c:
            c.executescript("""CREATE TABLE IF NOT EXISTS accounts (name TEXT PRIMARY KEY, salt TEXT NOT NULL, digest TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS spaces (id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES accounts(name), name TEXT NOT NULL, rev INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS space_owner ON spaces(owner);
            CREATE TABLE IF NOT EXISTS admin_audit(id INTEGER PRIMARY KEY, at TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL, target TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS document_automation(space TEXT PRIMARY KEY REFERENCES spaces(id), inbox TEXT UNIQUE, export TEXT UNIQUE, enabled INTEGER NOT NULL DEFAULT 0, rules TEXT NOT NULL DEFAULT '{}', status TEXT NOT NULL DEFAULT '{}', last_export TEXT NOT NULL DEFAULT '');
            CREATE TABLE IF NOT EXISTS inbox_receipts(space TEXT NOT NULL REFERENCES spaces(id), source TEXT NOT NULL, record TEXT NOT NULL, fingerprint TEXT NOT NULL, PRIMARY KEY(space,source));
            CREATE TABLE IF NOT EXISTS document_versions(space TEXT NOT NULL REFERENCES spaces(id), record TEXT NOT NULL, version INTEGER NOT NULL, name TEXT NOT NULL, size INTEGER NOT NULL, fingerprint TEXT NOT NULL, at TEXT NOT NULL, content TEXT NOT NULL, extracted TEXT NOT NULL, extraction TEXT NOT NULL, PRIMARY KEY(space,record,version));""")
            c.execute("BEGIN IMMEDIATE")
            columns = {r["name"] for r in c.execute("PRAGMA table_info(accounts)")}
            if "role" not in columns:
                c.execute("ALTER TABLE accounts ADD COLUMN role TEXT NOT NULL DEFAULT 'user'")
            if "active" not in columns:
                c.execute("ALTER TABLE accounts ADD COLUMN active INTEGER NOT NULL DEFAULT 1")
            if "epoch" not in columns:
                c.execute("ALTER TABLE accounts ADD COLUMN epoch TEXT NOT NULL DEFAULT ''")
            if "language" not in columns:
                c.execute(
                    "ALTER TABLE accounts ADD COLUMN language TEXT NOT NULL DEFAULT 'fr' CHECK(language IN ('fr','en'))"
                )
            for account in c.execute("SELECT name FROM accounts WHERE epoch=''").fetchall():
                c.execute(
                    "UPDATE accounts SET epoch=? WHERE name=?",
                    (secrets.token_hex(16), account["name"]),
                )
            relational.migrate(c, validate_links, now)
        os.chmod(path, 0o600)

    @contextmanager
    def db(self):
        c = sqlite3.connect(self.path, timeout=10)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        try:
            yield c
            c.commit()
        except BaseException:
            c.rollback()
            raise
        finally:
            c.close()

    def add_user(self, name, password, role="user"):
        require(
            isinstance(name, str) and bool(re.fullmatch(r"[a-zA-Z0-9_.-]{1,48}", name)),
            "Identifiant invalide.",
        )
        require(
            isinstance(password, str) and 14 <= len(password) <= 256,
            "Mot de passe : 14 à 256 caractères.",
        )
        require(role in ("admin", "user"), "Rôle inconnu.")
        salt = secrets.token_hex(16)
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 310000).hex()
        with self.db() as c:
            require(
                not c.execute("SELECT 1 FROM accounts WHERE name=?", (name,)).fetchone(),
                "Compte déjà existant.",
                409,
            )
            c.execute(
                "INSERT INTO accounts(name,salt,digest,role,active,epoch) VALUES (?,?,?,?,1,?)",
                (name, salt, digest, role, secrets.token_hex(16)),
            )
            relational.create_space(c, uid(), name, "Mon espace", new_state())

    def limited_auth(self, header, peer):
        if not header:
            return None
        clock = time.monotonic()
        with self.auth_lock:
            self.auth_failures = {k: v for k, v in self.auth_failures.items() if clock - v[0] < 60}
            require(
                self.auth_failures.get(peer, (clock, 0))[1] < 12,
                "Trop de tentatives : réessayer après une minute.",
                429,
            )
        require(
            len(header) <= 2048 and self.auth_slots.acquire(blocking=False),
            "Authentification momentanément indisponible.",
            429,
        )
        try:
            owner = self.auth(header)
        finally:
            self.auth_slots.release()
        if not owner:
            with self.auth_lock:
                first, n = self.auth_failures.get(peer, (clock, 0))
                self.auth_failures[peer] = (first, n + 1)
        return owner

    def auth(self, header):
        try:
            scheme, encoded = header.split(" ", 1)
            if scheme.lower() != "basic":
                return None
            name, password = base64.b64decode(encoded, validate=True).decode("utf-8").split(":", 1)
            if len(password) > 1024:
                return None
        except (ValueError, UnicodeError, AttributeError):
            return None
        with self.db() as c:
            row = c.execute("SELECT * FROM accounts WHERE name=?", (name,)).fetchone()
        salt = row["salt"] if row else "0" * 32
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 310000).hex()
        return (
            name
            if hmac.compare_digest(digest, row["digest"] if row else "0" * 64)
            and row
            and row["active"]
            else None
        )

    def account_role(self, owner):
        with self.db() as c:
            r = c.execute("SELECT role,active FROM accounts WHERE name=?", (owner,)).fetchone()
        require(r and r["active"], "Compte désactivé.", 403)
        return r["role"]

    def session_create(self, owner):
        with self.db() as c:
            r = c.execute("SELECT epoch,active FROM accounts WHERE name=?", (owner,)).fetchone()
        require(r and r["active"], "Compte désactivé.", 403)
        token = secrets.token_urlsafe(32)
        clock = time.monotonic()
        with self.session_lock:
            self.sessions = {k: v for k, v in self.sessions.items() if v[2] > clock}
            require(len(self.sessions) < 200, "Trop de sessions actives.", 429)
            self.sessions[hashlib.sha256(token.encode()).hexdigest()] = (
                owner,
                r["epoch"],
                clock + 8 * 3600,
            )
        return token

    def session_token(self, header):
        if not isinstance(header, str) or len(header) > 4096:
            return ""
        m = re.search(r"(?:^|;\s*)operis_session=([A-Za-z0-9_-]{43})(?:;|$)", header)
        return hashlib.sha256(m[1].encode()).hexdigest() if m else ""

    def session_owner(self, header):
        key = self.session_token(header)
        with self.session_lock:
            entry = self.sessions.get(key)
        if not entry or entry[2] < time.monotonic():
            return None
        with self.db() as c:
            r = c.execute("SELECT active,epoch FROM accounts WHERE name=?", (entry[0],)).fetchone()
        return entry[0] if r and r["active"] and r["epoch"] == entry[1] else None

    def session_end(self, header):
        with self.session_lock:
            self.sessions.pop(self.session_token(header), None)

    def password(self, name, password):
        require(
            isinstance(password, str) and 14 <= len(password) <= 256,
            "Mot de passe : 14 à 256 caractères.",
        )
        salt = secrets.token_hex(16)
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 310000).hex()
        with self.db() as c:
            require(
                c.execute(
                    "UPDATE accounts SET salt=?,digest=?,epoch=? WHERE name=?",
                    (salt, digest, secrets.token_hex(16), name),
                ).rowcount
                == 1,
                "Compte introuvable.",
                404,
            )

    def language(self, owner):
        with self.db() as c:
            row = c.execute(
                "SELECT language FROM accounts WHERE name=? AND active=1", (owner,)
            ).fetchone()
            require(row, "Compte introuvable.", 404)
            return row["language"]

    def set_language(self, owner, language):
        require(language in ("fr", "en"), "Langue non prise en charge.")
        with self.db() as c:
            changed = c.execute(
                "UPDATE accounts SET language=? WHERE name=? AND active=1", (language, owner)
            )
            require(changed.rowcount == 1, "Compte introuvable.", 404)
        return {"language": language}

    def admin_list(self, owner):
        require(self.account_role(owner) == "admin", "Administration réservée.", 403)
        with self.db() as c:
            accounts = [
                dict(r) for r in c.execute("SELECT name,role,active FROM accounts ORDER BY name")
            ]
            spaces = [
                dict(r)
                for r in c.execute(
                    "SELECT s.id,s.owner,s.name,a.inbox,a.export,a.enabled FROM spaces s LEFT JOIN document_automation a ON a.space=s.id ORDER BY s.owner,s.name"
                )
            ]
            audit = [
                dict(r)
                for r in c.execute(
                    "SELECT at,actor,action,target FROM admin_audit ORDER BY id DESC LIMIT 50"
                )
            ]
        return {"accounts": accounts, "spaces": spaces, "audit": audit}

    def admin_change(self, owner, body, integrations=None):
        require(self.account_role(owner) == "admin", "Administration réservée.", 403)
        require(body.get("confirm") is True, "Confirmation requise.")
        action = body.get("action")
        name = body.get("name")
        if action == "create":
            self.add_user(name, body.get("password"), body.get("role", "user"))
        elif action == "password":
            require(name != owner, "Utiliser le changement de mot de passe personnel.")
            self.password(name, body.get("password"))
        elif action == "active":
            require(name != owner, "Impossible de désactiver son propre compte.")
            active = body.get("active")
            require(type(active) is bool, "État invalide.")
            with self.db() as c:
                c.execute("BEGIN IMMEDIATE")
                require(
                    c.execute(
                        "UPDATE accounts SET active=?,epoch=? WHERE name=?",
                        (int(active), secrets.token_hex(16), name),
                    ).rowcount
                    == 1,
                    "Compte introuvable.",
                    404,
                )
                if not active:
                    c.execute(
                        "UPDATE document_automation SET enabled=0 WHERE space IN (SELECT id FROM spaces WHERE owner=?)",
                        (name,),
                    )
        elif action == "grant-automation":
            from automation import grant

            require(
                not body.get("export") or body.get("confirm_plaintext") is True,
                "Confirmer les copies en clair.",
            )
            grant(
                self, name, body.get("space"), body.get("inbox") or None, body.get("export") or None
            )
        elif action in ("grant-nas", "revoke-nas", "grant-ai", "revoke-ai"):
            it = integrations or Integrations(self)
            space = body.get("space")
            if action == "grant-nas":
                it.grant_nas(
                    name,
                    space,
                    string(body.get("relative", ""), 500),
                    body.get("brand", "generic"),
                    body.get("transport", "local"),
                    string(body.get("source", ""), 64, True),
                )
            elif action == "revoke-nas":
                it.revoke_nas(name, space)
            elif action == "grant-ai":
                it.grant_ai(
                    name,
                    space,
                    body.get("provider"),
                    string(body.get("model", ""), 100, True),
                    integer(body.get("calls"), 1, 20),
                )
            else:
                it.disable_ai(name, space, body.get("provider"))
        elif action == "pause-automation":
            with self.db() as c:
                c.execute(
                    "UPDATE document_automation SET enabled=0 WHERE space=?", (body.get("space"),)
                )
        else:
            raise Problem(400, "Action d’administration inconnue.")
        with self.db() as c:
            c.execute(
                "INSERT INTO admin_audit(at,actor,action,target) VALUES (?,?,?,?)",
                (now(), owner, action, str(name or body.get("space", ""))[:100]),
            )
            c.execute(
                "DELETE FROM admin_audit WHERE id NOT IN (SELECT id FROM admin_audit ORDER BY id DESC LIMIT 1000)"
            )
        return self.admin_list(owner)

    def list(self, owner):
        with self.db() as c:
            return [
                dict(r)
                for r in c.execute(
                    "SELECT id,name,rev FROM spaces WHERE owner=? ORDER BY rowid", (owner,)
                )
            ]

    def create(self, owner, name, state=None):
        name = string(name, 100, True)
        id = uid()
        with self.db() as c:
            require(
                c.execute("SELECT count(*) FROM spaces WHERE owner=?", (owner,)).fetchone()[0]
                < 100,
                "Limite de 100 espaces.",
            )
            data = state if state is not None else new_state()
            validate_links(data["records"])
            require(len(json.dumps(data, ensure_ascii=False).encode()) <= LIMIT, "Espace trop volumineux.")
            relational.create_space(c, id, owner, name, data)
        return {"id": id, "name": name, "rev": 0}

    def fetch(self, owner, id):
        with self.db() as c:
            c.execute("BEGIN")
            row = c.execute("SELECT * FROM spaces WHERE id=? AND owner=?", (id, owner)).fetchone()
            require(row, "Espace introuvable.", 404)
            return {"id": id, "name": row["name"], "rev": row["rev"], **relational.read_state(c,row)}

    def mutate(self, owner, id, body):
        with self.db() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute("SELECT * FROM spaces WHERE id=? AND owner=?", (id, owner)).fetchone()
            require(row, "Espace introuvable.", 404)
            require(
                type(body.get("rev")) is int and body["rev"] == row["rev"],
                "Cette version a changé. Recharge les données avant de recommencer.",
                409,
            )
            state = apply_change(relational.read_state(c,row), body)
            encoded = json.dumps(state, ensure_ascii=False)
            require(len(encoded.encode()) <= LIMIT, "Espace trop volumineux.")
            relational.write_state(c,id,state)
            return {"id": id, "name": row["name"], "rev": row["rev"] + 1, **state}

    def import_csv(self, owner, id, body):
        with self.db() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute("SELECT * FROM spaces WHERE id=? AND owner=?", (id, owner)).fetchone()
            require(row, "Espace introuvable.", 404)
            require(
                type(body.get("rev")) is int and body["rev"] == row["rev"],
                "Cette version a changé. Recharge les données.",
                409,
            )
            state = relational.read_state(c,row)
            new, skipped = csv_candidates(body.get("csv"), state["records"])
            if body.get("confirm") is not True:
                return {
                    "count": len(new),
                    "skipped": skipped,
                    "preview": [{"title": r["title"], "due": r["due"]} for r in new[:20]],
                }
            state["records"].extend(new)
            validate_links(state["records"])
            if new:
                state["journal"].append(
                    {"at": now(), "label": "Import CSV · " + str(len(new)) + " tâche(s)"}
                )
                state["journal"] = state["journal"][-1000:]
                encoded = json.dumps(state, ensure_ascii=False)
                require(len(encoded.encode()) <= LIMIT, "Espace trop volumineux.")
                relational.write_state(c,id,state)
            return {
                "count": len(new),
                "skipped": skipped,
                "id": id,
                "name": row["name"],
                "rev": row["rev"] + bool(new),
                **state,
            }

    def import_reference(self, owner, id, body):
        with self.db() as c:
            c.execute("BEGIN IMMEDIATE")
            row=c.execute("SELECT * FROM spaces WHERE id=? AND owner=?",(id,owner)).fetchone()
            require(row,"Espace introuvable.",404)
            require(type(body.get("rev")) is int and body["rev"]==row["rev"],"Cette version a changé. Recharge les données.",409)
            state=relational.read_state(c,row)
            new,skipped=reference_candidates(body.get("payload"),state["records"])
            if body.get("confirm") is not True:
                return {"count":len(new),"skipped":skipped,"preview":[{k:r[k] for k in ("kind","reference","title","status")} for r in new]}
            if new:
                state["records"].extend(new)
                state["journal"].append({"at":now(),"label":"Import référentiel · "+str(len(new))+" objet(s)"})
                state["journal"]=state["journal"][-1000:]
                require(len(json.dumps(state,ensure_ascii=False).encode())<=LIMIT,"Espace trop volumineux.")
                relational.write_state(c,id,state)
            return {"count":len(new),"skipped":skipped,"id":id,"name":row["name"],"rev":row["rev"]+bool(new),**state}

    def save_busy(self, owner, id, rev, day, snapshot):
        with self.db() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute("SELECT * FROM spaces WHERE id=? AND owner=?", (id, owner)).fetchone()
            require(row, "Espace introuvable.", 404)
            require(
                type(rev) is int and rev == row["rev"],
                "Cette version a changé. Recharge les données.",
                409,
            )
            state = relational.read_state(c,row)
            busy = state.setdefault("calendar_busy", {})
            busy[day] = snapshot
            if len(busy) > 60:
                oldest = min(busy, key=lambda d: busy[d]["fetched_at"])
                del busy[oldest]
            state["journal"].append(
                {"at": now(), "label": "Disponibilités Google actualisées · " + day}
            )
            state["journal"] = state["journal"][-1000:]
            encoded = json.dumps(state, ensure_ascii=False)
            require(len(encoded.encode()) <= LIMIT, "Espace trop volumineux.")
            relational.write_state(c,id,state)
            return {"id": id, "name": row["name"], "rev": row["rev"] + 1, **state}

    def import_external(self, owner, id, body, item):
        with self.db() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute("SELECT * FROM spaces WHERE id=? AND owner=?", (id, owner)).fetchone()
            require(row, "Espace introuvable.", 404)
            require(
                type(body.get("rev")) is int and body["rev"] == row["rev"],
                "Cette version a changé. Recharge les données.",
                409,
            )
            state = relational.read_state(c,row)
            ext = item["external"]
            existing = next((x for x in state["records"] if x.get("external") == ext), None)
            if existing:
                return {
                    "id": id,
                    "name": row["name"],
                    "rev": row["rev"],
                    **state,
                    "duplicate": True,
                }
            item = {**item, "project": body.get("project", "")}
            r = clean_record(item)
            r["external"] = ext
            if r["kind"] == "document" and not r.get("category"):
                cfg = c.execute(
                    "SELECT rules FROM document_automation WHERE space=?", (id,)
                ).fetchone()
                r["category"], r["classification"] = advanced.classify(
                    r["title"], r["title"], "", json.loads(cfg[0]) if cfg else {}
                )
            state["records"].append(r)
            validate_links(state["records"])
            state["journal"].append(
                {
                    "at": now(),
                    "label": "Référence externe · " + r["title"],
                    "record": r["id"],
                    "project": r["project"],
                }
            )
            state["journal"] = state["journal"][-1000:]
            encoded = json.dumps(state, ensure_ascii=False)
            require(len(encoded.encode()) <= LIMIT, "Espace trop volumineux.")
            relational.write_state(c,id,state)
            return {
                "id": id,
                "name": row["name"],
                "rev": row["rev"] + 1,
                **state,
                "duplicate": False,
            }

    @contextmanager
    def transaction(self, owner, id, rev):
        with self.db() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute("SELECT * FROM spaces WHERE id=? AND owner=?", (id, owner)).fetchone()
            require(row, "Espace introuvable.", 404)
            require(
                type(rev) is int and rev == row["rev"],
                "Cette version a changé. Recharge les données.",
                409,
            )
            yield c, row, relational.read_state(c,row)

    def commit_state(self, c, row, state, label):
        validate_links(state["records"])
        state["journal"].append({"at": now(), "label": label})
        state["journal"] = state["journal"][-1000:]
        encoded = json.dumps(state, ensure_ascii=False)
        require(len(encoded.encode()) <= LIMIT, "Espace trop volumineux.")
        relational.write_state(c,row["id"],state)
        return {"id": row["id"], "name": row["name"], "rev": row["rev"] + 1, **state}

    def upload(self, owner, id, body, vault, source=None):
        self.fetch(owner, id)
        try:
            name, data = advanced.parse_upload(body)
        except (ValueError, TypeError):
            raise Problem(400, "Fichier invalide (8 Mio maximum).")
        require(body.get("confirm") is True, "Dépôt à confirmer.")
        fingerprint = vault.fingerprint(base64.b64encode(data).decode())
        if source:
            with self.db() as c:
                prior = c.execute(
                    "SELECT fingerprint FROM inbox_receipts WHERE space=? AND source=?",
                    (id, source),
                ).fetchone()
                if prior and prior[0] == fingerprint:
                    return {"duplicate": True, "source_duplicate": True}
        text, extraction = (
            advanced.extract(name, data)
            if body.get("index", True) is True
            else ("", "Non indexé (choix utilisateur)")
        )
        with self.transaction(owner, id, body.get("rev")) as (c, row, state):
            cfg = c.execute(
                "SELECT rules,inbox,enabled FROM document_automation WHERE space=?", (id,)
            ).fetchone()
            rules = json.loads(cfg["rules"]) if cfg else {}
            if source:
                require(
                    cfg
                    and cfg["enabled"]
                    and cfg["inbox"]
                    and source.startswith(cfg["inbox"] + "/"),
                    "Source désactivée.",
                    409,
                )
                receipt = c.execute(
                    "SELECT record,fingerprint FROM inbox_receipts WHERE space=? AND source=?",
                    (id, source),
                ).fetchone()
                if receipt:
                    if receipt["fingerprint"] == fingerprint:
                        return {"duplicate": True, "source_duplicate": True}
                    latest = c.execute(
                        "SELECT fingerprint FROM document_versions WHERE space=? AND record=? ORDER BY version DESC LIMIT 1",
                        (id, receipt["record"]),
                    ).fetchone()
                    require(
                        latest and latest[0] == receipt["fingerprint"],
                        "Conflit de version : fichier source modifié après une intervention manuelle.",
                        409,
                    )
                    body = {**body, "record": receipt["record"]}
                    body.pop("new", None)
            if "new" in body:
                require(
                    not body.get("record") and isinstance(body["new"], dict),
                    "Choisir une pièce existante ou un nouveau document.",
                )
                record = clean_record(
                    {**body["new"], "kind": "document", "check": "expected", "location": ""}
                )
                if not record["project"] and body.get("auto_project") is True:
                    record["project"] = advanced.suggest_project(
                        state["records"], record["title"], name, text
                    )
                if body.get("deduplicate") is True:
                    # Only collapse identical current content + filename within this project.
                    # Cross-project or renamed copies remain independent; manual replace is explicit.
                    matches = c.execute(
                        "SELECT v.record FROM document_versions v WHERE v.space=? AND v.name=? AND v.fingerprint=? AND v.version=(SELECT max(version) FROM document_versions WHERE space=v.space AND record=v.record)",
                        (id, name, fingerprint),
                    ).fetchall()
                    active = {
                        r["id"]: r
                        for r in state["records"]
                        if r["kind"] == "document"
                        and not r["archived"]
                        and r.get("project", "") == record["project"]
                    }
                    match = next((m["record"] for m in matches if m["record"] in active), None)
                    if match:
                        return {
                            "id": id,
                            "name": row["name"],
                            "rev": row["rev"],
                            **state,
                            "duplicate": True,
                            "existing_record": match,
                        }
                state["records"].append(record)
            else:
                record = next(
                    (
                        x
                        for x in state["records"]
                        if x["id"] == body.get("record")
                        and x["kind"] == "document"
                        and not x["archived"]
                    ),
                    None,
                )
            require(
                record
                and not record.get("external")
                and (record["check"] == "expected" or record["location"] == "operis:local"),
                "Créer une pièce attendue locale, distincte des références externes.",
                409,
            )
            versions = c.execute(
                "SELECT version,fingerprint FROM document_versions WHERE space=? AND record=? ORDER BY version DESC",
                (id, record["id"]),
            ).fetchall()
            if versions and versions[0]["fingerprint"] == fingerprint:
                if body.get("index", True) is True and text:
                    version = versions[0]["version"]
                    context = f"doc:{id}:{record['id']}:{version}"
                    prior = c.execute(
                        "SELECT extracted FROM document_versions WHERE space=? AND record=? AND version=?",
                        (id, record["id"], version),
                    ).fetchone()
                    if vault.open(prior[0], context + ":text") == text:
                        return {
                            "id": id,
                            "name": row["name"],
                            "rev": row["rev"],
                            **state,
                            "duplicate": True,
                        }
                    c.execute(
                        "UPDATE document_versions SET extracted=?,extraction=? WHERE space=? AND record=? AND version=?",
                        (
                            vault.seal(text, context + ":text"),
                            extraction,
                            id,
                            record["id"],
                            version,
                        ),
                    )
                    record["updated"] = now()
                    return self.commit_state(
                        c, row, state, "Indexation documentaire · " + record["title"]
                    )
                return {
                    "id": id,
                    "name": row["name"],
                    "rev": row["rev"],
                    **state,
                    "duplicate": True,
                }
            require(len(versions) < advanced.MAX_VERSIONS, "Limite de 30 versions par pièce.", 409)
            count, total = c.execute(
                "SELECT count(*),coalesce(sum(size),0) FROM document_versions WHERE space=?", (id,)
            ).fetchone()
            require(
                count < advanced.MAX_SPACE_VERSIONS
                and total + len(data) <= advanced.MAX_SPACE_BYTES,
                "Limite documentaire de cet espace atteinte.",
                409,
            )
            version = versions[0]["version"] + 1 if versions else 1
            context = f"doc:{id}:{record['id']}:{version}"
            c.execute(
                "INSERT INTO document_versions VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    id,
                    record["id"],
                    version,
                    name,
                    len(data),
                    fingerprint,
                    now(),
                    vault.seal(base64.b64encode(data).decode(), context),
                    vault.seal(text, context + ":text"),
                    extraction,
                ),
            )
            record.update(location="operis:local", check="unverified", updated=now())
            if not record.get("category") and body.get("classify", True) is True:
                record["category"], record["classification"] = advanced.classify(
                    record["title"], name, text, rules
                )
            if source:
                c.execute(
                    "INSERT INTO inbox_receipts(space,source,record,fingerprint) VALUES(?,?,?,?) ON CONFLICT(space,source) DO UPDATE SET fingerprint=excluded.fingerprint",
                    (id, source, record["id"], fingerprint),
                )
            return self.commit_state(
                c, row, state, "Dépôt documentaire · " + record["title"] + " · v" + str(version)
            )

    def doc_versions(self, owner, id, record):
        state = self.fetch(owner, id)
        require(
            any(
                r["id"] == record and r["kind"] == "document" and not r["archived"]
                for r in state["records"]
            ),
            "Pièce introuvable.",
            404,
        )
        with self.db() as c:
            return [
                dict(r)
                for r in c.execute(
                    "SELECT version,name,size,at,extraction FROM document_versions WHERE space=? AND record=? ORDER BY version DESC",
                    (id, record),
                )
            ]

    def doc_download(self, owner, id, record, version, vault):
        self.doc_versions(owner, id, record)
        with self.db() as c:
            r = c.execute(
                "SELECT name,content,size,fingerprint FROM document_versions WHERE space=? AND record=? AND version=?",
                (id, record, version),
            ).fetchone()
        require(r, "Version introuvable.", 404)
        encoded = vault.open(r["content"], f"doc:{id}:{record}:{version}")
        try:
            data = base64.b64decode(encoded, validate=True)
        except ValueError:
            raise Problem(503, "Version documentaire altérée.")
        require(
            len(data) == r["size"]
            and hmac.compare_digest(vault.fingerprint(encoded), r["fingerprint"]),
            "Version documentaire altérée.",
            503,
        )
        return data, r["name"]

    def doc_text(self, owner, id, record, version, vault):
        self.doc_versions(owner, id, record)
        with self.db() as c:
            r = c.execute(
                "SELECT extracted,extraction FROM document_versions WHERE space=? AND record=? AND version=?",
                (id, record, version),
            ).fetchone()
        require(r, "Version introuvable.", 404)
        return {
            "text": vault.open(r["extracted"], f"doc:{id}:{record}:{version}:text"),
            "status": r["extraction"],
        }

    def doc_search(self, owner, id, query, vault):
        state = self.fetch(owner, id)
        query = advanced.normalize(string(query, 160, True))
        active = {
            r["id"]: r for r in state["records"] if r["kind"] == "document" and not r["archived"]
        }
        found = {}
        for rid, r in active.items():
            if query in advanced.normalize(
                " ".join(
                    str(r.get(k, "")) for k in ("title", "category", "tags", "body", "location")
                )
            ):
                found[rid] = {
                    "id": rid,
                    "title": r["title"],
                    "version": None,
                    "match": "métadonnées",
                }
        with self.db() as c:
            for r in c.execute(
                "SELECT record,version,extracted,name FROM document_versions v WHERE space=? AND version=(SELECT max(version) FROM document_versions WHERE space=v.space AND record=v.record)",
                (id,),
            ):
                if r["record"] not in active:
                    continue
                text = vault.open(r["extracted"], f"doc:{id}:{r['record']}:{r['version']}:text")
                if query in advanced.normalize(text + " " + r["name"]):
                    found[r["record"]] = {
                        "id": r["record"],
                        "title": active[r["record"]]["title"],
                        "version": r["version"],
                        "match": "contenu ou nom",
                    }
        results = sorted(found.values(), key=lambda x: x["title"].casefold())
        return {"results": results}

    def doc_reindex(self, owner, id, body, vault):
        require(body.get("confirm") is True, "Indexation à confirmer.")
        state = self.fetch(owner, id)
        rid = body.get("record")
        require(
            any(
                r["id"] == rid
                and r["kind"] == "document"
                and not r["archived"]
                and r.get("location") == "operis:local"
                for r in state["records"]
            ),
            "Document introuvable.",
            404,
        )
        require(
            type(body.get("rev")) is int and body["rev"] == state["rev"],
            "Cette version a changé.",
            409,
        )
        with self.db() as c:
            r = c.execute(
                "SELECT * FROM document_versions WHERE space=? AND record=? ORDER BY version DESC LIMIT 1",
                (id, rid),
            ).fetchone()
        require(r, "Version introuvable.", 404)
        version = r["version"]
        context = f"doc:{id}:{rid}:{version}"
        data = base64.b64decode(vault.open(r["content"], context))
        text, status = advanced.extract(r["name"], data)
        with self.transaction(owner, id, body["rev"]) as (c, row, state):
            record = next(x for x in state["records"] if x["id"] == rid)
            # Do not destroy a valid prior index when the extractor temporarily fails.
            if not text and vault.open(r["extracted"], context + ":text"):
                return {
                    "id": id,
                    "name": row["name"],
                    "rev": row["rev"],
                    **state,
                    "index_status": status,
                    "kept_index": True,
                }
            c.execute(
                "UPDATE document_versions SET extracted=?,extraction=? WHERE space=? AND record=? AND version=?",
                (vault.seal(text, context + ":text"), status, id, rid, version),
            )
            if (
                record.get("category", "") in ("", "À classer")
                and body.get("classify", True) is True
            ):
                cfg = c.execute(
                    "SELECT rules FROM document_automation WHERE space=?", (id,)
                ).fetchone()
                record["category"], record["classification"] = advanced.classify(
                    record["title"], r["name"], text, json.loads(cfg[0]) if cfg else {}
                )
            record["updated"] = now()
            result = self.commit_state(c, row, state, "Réindexation · " + record["title"])
            result["index_status"] = status
            return result

    def doc_usage(self, owner, id):
        state = self.fetch(owner, id)
        with self.db() as c:
            count, total = c.execute(
                "SELECT count(*),coalesce(sum(size),0) FROM document_versions WHERE space=?", (id,)
            ).fetchone()
        return {
            "versions": count,
            "bytes": total,
            "max_versions": advanced.MAX_SPACE_VERSIONS,
            "max_bytes": advanced.MAX_SPACE_BYTES,
            "max_file": advanced.MAX_FILE,
            "managed": sum(
                r["kind"] == "document"
                and not r["archived"]
                and r.get("location") == "operis:local"
                for r in state["records"]
            ),
        }

    def doc_restore_version(self, owner, id, body, vault):
        require(body.get("confirm") is True, "Restauration à confirmer.")
        selected = integer(body.get("version"), 1, advanced.MAX_VERSIONS)
        with self.transaction(owner, id, body.get("rev")) as (c, row, state):
            record = next(
                (
                    r
                    for r in state["records"]
                    if r["id"] == body.get("record")
                    and r["kind"] == "document"
                    and r.get("location") == "operis:local"
                    and not r["archived"]
                ),
                None,
            )
            require(record, "Document introuvable.", 404)
            rid = record["id"]
            source = c.execute(
                "SELECT * FROM document_versions WHERE space=? AND record=? AND version=?",
                (id, rid, selected),
            ).fetchone()
            require(source, "Version introuvable.", 404)
            latest = c.execute(
                "SELECT version,fingerprint FROM document_versions WHERE space=? AND record=? ORDER BY version DESC LIMIT 1",
                (id, rid),
            ).fetchone()
            if latest["version"] == selected or latest["fingerprint"] == source["fingerprint"]:
                return {
                    "id": id,
                    "name": row["name"],
                    "rev": row["rev"],
                    **state,
                    "duplicate": True,
                }
            require(latest["version"] < advanced.MAX_VERSIONS, "Limite de versions atteinte.", 409)
            count, total = c.execute(
                "SELECT count(*),coalesce(sum(size),0) FROM document_versions WHERE space=?", (id,)
            ).fetchone()
            require(
                count < advanced.MAX_SPACE_VERSIONS
                and total + source["size"] <= advanced.MAX_SPACE_BYTES,
                "Limite documentaire de cet espace atteinte.",
                409,
            )
            version = latest["version"] + 1
            old = f"doc:{id}:{rid}:{selected}"
            new = f"doc:{id}:{rid}:{version}"
            content = vault.open(source["content"], old)
            text = vault.open(source["extracted"], old + ":text")
            c.execute(
                "INSERT INTO document_versions VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    id,
                    rid,
                    version,
                    source["name"],
                    source["size"],
                    source["fingerprint"],
                    now(),
                    vault.seal(content, new),
                    vault.seal(text, new + ":text"),
                    source["extraction"],
                ),
            )
            record.update(check="unverified", updated=now())
            return self.commit_state(
                c,
                row,
                state,
                "Version restaurée · "
                + record["title"]
                + " · v"
                + str(selected)
                + " → v"
                + str(version),
            )

    def portable_import(self, owner, id, body):
        text = string(body.get("text"), 200000, True)
        kind = body.get("kind")
        require(kind in ("contacts", "ics"), "Format inconnu.")
        try:
            items = advanced.contacts_csv(text) if kind == "contacts" else advanced.ics_events(text)
        except (ValueError, TypeError, csv.Error):
            raise Problem(
                400,
                "Format non pris en charge : CSV contacts modèle ou ICS simple (événements horaires d’une journée, sans récurrence).",
            )
        with self.transaction(owner, id, body.get("rev")) as (c, row, state):
            keys = (
                ("title", "organisation", "email", "phone")
                if kind == "contacts"
                else ("title", "date", "start", "end", "body")
            )
            seen = {
                tuple(r.get(k, "") for k in keys)
                for r in state["records"]
                if r["kind"] == ("contact" if kind == "contacts" else "event") and not r["archived"]
            }
            new = []
            skipped = 0
            for raw in items:
                record = clean_record(raw)
                sig = tuple(record.get(k, "") for k in keys)
                if sig in seen:
                    skipped += 1
                    continue
                seen.add(sig)
                new.append(record)
            if body.get("confirm") is not True:
                return {
                    "count": len(new),
                    "skipped": skipped,
                    "preview": [{"title": r["title"], "date": r.get("date", "")} for r in new[:20]],
                }
            state["records"].extend(new)
            return (
                self.commit_state(c, row, state, "Import portable · " + str(len(new)))
                if new
                else {"id": id, "name": row["name"], "rev": row["rev"], **state}
            )

    def apply_template(self, owner, id, body):
        key = body.get("template")
        require(key in advanced.TEMPLATES, "Modèle inconnu.")
        start = date(body.get("date"))
        require(start, "Date de départ obligatoire.")
        with self.transaction(owner, id, body.get("rev")) as (c, row, state):
            pid = body.get("project")
            require(
                any(
                    r["id"] == pid and r["kind"] == "project" and not r["archived"]
                    for r in state["records"]
                ),
                "Projet introuvable.",
                404,
            )
            seen = {
                (r["kind"], r["title"])
                for r in state["records"]
                if r["project"] == pid and not r["archived"]
            }
            items = []
            lang = c.execute("SELECT language FROM accounts WHERE name=?", (owner,)).fetchone()[0]
            for (kind, french, offset), english in zip(
                advanced.TEMPLATES[key]["steps"], advanced.ENGLISH_STEPS[key], strict=True
            ):
                if (kind, french) in seen or (kind, english) in seen:
                    continue
                title = english if lang == "en" else french
                raw = {
                    "kind": kind,
                    "title": title,
                    "project": pid,
                    **(
                        {
                            "status": "todo",
                            "due": (
                                dt.date.fromisoformat(start) + dt.timedelta(days=offset)
                            ).isoformat(),
                        }
                        if kind == "task"
                        else {"check": "expected"}
                    ),
                }
                items.append(clean_record(raw))
            if body.get("confirm") is not True:
                return {
                    "count": len(items),
                    "preview": [{"title": r["title"], "due": r.get("due", "")} for r in items],
                }
            if not items:
                return {"id": id, "name": row["name"], "rev": row["rev"], **state}
            state["records"].extend(items)
            return self.commit_state(c, row, state, "Modèle · " + advanced.TEMPLATES[key]["label"])


class BoundedHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 16

    def __init__(self, *args, **kwargs):
        self.slots = threading.BoundedSemaphore(12)
        super().__init__(*args, **kwargs)

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            try:
                request.settimeout(1)
                request.sendall(
                    b"HTTP/1.1 503 Service Unavailable\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"
                )
            except OSError:
                pass
            self.shutdown_request(request)
            return
        try:
            request.settimeout(40)
            super().process_request(request, address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()


class Handler(BaseHTTPRequestHandler):
    server_version = "Operis/" + VERSION
    sys_version = ""

    def log_message(self, fmt, *args):
        pass  # avoid logging potentially confidential URLs or data

    def respond(
        self,
        status,
        data,
        mime="application/json; charset=utf-8",
        auth=False,
        attachment=None,
        cookie=None,
    ):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
        )
        if cookie:
            if getattr(self, "request_origin", "").startswith("https://"):
                cookie += "; Secure"
            self.send_header("Set-Cookie", cookie)
        if auth:
            self.send_header("WWW-Authenticate", 'Basic realm="Operis", charset="UTF-8"')
        if attachment:
            self.send_header(
                "Content-Disposition", "attachment; filename*=UTF-8''" + quote(attachment, safe="")
            )
        self.end_headers()
        self.wfile.write(data)

    def body(self, limit=LIMIT):
        require(self.headers.get("X-Operis-Request") == "1", "Requête non autorisée.", 403)
        origins = self.headers.get_all("Origin", [])
        if origins or self.request_origin.startswith("https://"):
            require(
                origins == [self.request_origin],
                "Origine non autorisée.",
                403,
            )
        require(
            self.headers.get("Content-Type", "").split(";")[0] == "application/json",
            "JSON requis.",
            415,
        )
        try:
            n = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            raise Problem(400, "Taille invalide.")
        require(0 < n <= limit, "Requête trop volumineuse.", 413)
        require(
            not self.headers.get("Transfer-Encoding")
            and len(self.headers.get_all("Content-Length", [])) == 1,
            "En-têtes de taille invalides.",
        )
        try:
            payload = self.rfile.read(n)
            require(len(payload) == n, "Requête incomplète.")
            raw = json.loads(payload)
            require(isinstance(raw, dict))
            return raw
        except (ValueError, UnicodeError):
            raise Problem(400, "JSON invalide.")

    def dispatch(self, method):
        try:
            path = urlsplit(self.path).path
            if path == "/health" and method == "GET":
                return self.respond(200, {"status": "ok", "version": VERSION})
            # Default: local tunnel; opt-in HTTPS requires a trusted gateway and proxy token.
            self.request_origin = getattr(self.server, "proxy_access", ProxyAccess()).request_origin(
                self.headers, self.client_address[0]
            ) or ""
            require(self.request_origin, "Accès via localhost ou proxy HTTPS autorisé uniquement.", 403)
            st = self.server.store
            cookie = self.headers.get("Cookie", "")
            auth_header = self.headers.get("Authorization", "")
            if method == "GET" and path in ("/login", "/login.js", "/style.css", "/i18n.js"):
                name, mime = {
                    "/i18n.js": ("i18n.js", "text/javascript; charset=utf-8"),
                    "/login": ("login.html", "text/html; charset=utf-8"),
                    "/login.js": ("login.js", "text/javascript; charset=utf-8"),
                    "/style.css": ("style.css", "text/css; charset=utf-8"),
                }[path]
                return self.respond(200, (ROOT / "web" / name).read_bytes(), mime)
            if method == "POST" and path == "/api/login":
                body = self.body(4096)
                name = body.get("name")
                password = body.get("password")
                require(
                    isinstance(name, str)
                    and isinstance(password, str)
                    and re.fullmatch(r"[a-zA-Z0-9_.-]{1,48}", name)
                    and len(password) <= 256,
                    "Identifiants invalides.",
                    401,
                )
                owner = st.limited_auth(
                    "Basic " + base64.b64encode((name + ":" + password).encode()).decode(),
                    self.client_address[0],
                )
                require(owner, "Identifiants invalides.", 401)
                st.session_end(cookie)
                token = st.session_create(owner)
                return self.respond(
                    200,
                    {"ok": True},
                    cookie=f"operis_session={token}; HttpOnly; SameSite=Lax; Path=/; Max-Age=28800",
                )
            owner = st.session_owner(cookie) or st.limited_auth(auth_header, self.client_address[0])
            if not owner:
                if method == "GET" and path == "/" and not auth_header:
                    return self.respond(
                        200, (ROOT / "web" / "login.html").read_bytes(), "text/html; charset=utf-8"
                    )
                return self.respond(
                    401, {"error": "Authentification requise."}, auth=bool(auth_header)
                )
            if method == "POST" and path == "/api/logout":
                self.body(4096)
                st.session_end(cookie)
                return self.respond(
                    200,
                    {"ok": True},
                    cookie="operis_session=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0",
                )
            if path == "/api/language" and method == "POST":
                choice = self.body(512)
                require(set(choice) == {"language"})
                return self.respond(200, st.set_language(owner, choice["language"]))
            if path == "/api/admin/google":
                require(st.account_role(owner) == "admin", "Administration réservée.", 403)
                it = self.server.integrations
                return self.respond(200, it.google_status() if method == "GET" else it.configure_google(owner, self.body(4096)))
            if path == "/api/admin":
                return self.respond(
                    200,
                    {**st.admin_list(owner), "google": self.server.integrations.google_status()}
                    if method == "GET"
                    else {**st.admin_change(
                        owner, self.body(16384), getattr(self.server, "integrations", None)
                    ), "google": self.server.integrations.google_status()},
                )
            if method == "POST" and path == "/api/password":
                b = self.body(4096)
                old = b.get("old")
                require(isinstance(old, str) and len(old) <= 256, "Mot de passe invalide.")
                require(
                    st.limited_auth(
                        "Basic " + base64.b64encode((owner + ":" + old).encode()).decode(),
                        self.client_address[0],
                    ),
                    "Mot de passe actuel incorrect.",
                    403,
                )
                st.password(owner, b.get("password"))
                st.session_end(cookie)
                return self.respond(
                    200,
                    {"ok": True},
                    cookie="operis_session=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0",
                )
            if not hasattr(self.server, "integrations"):
                self.server.integrations = Integrations(st)
            it = self.server.integrations
            if method == "GET":
                m = re.fullmatch(r"/api/spaces/([a-f0-9]{32})/automation", path)
                if m:
                    from automation import status

                    return self.respond(200, status(st, owner, m[1]))
                m = re.fullmatch(r"/api/spaces/([a-f0-9]{32})/document-usage", path)
                if m:
                    return self.respond(200, st.doc_usage(owner, m[1]))
                m = re.fullmatch(
                    r"/api/spaces/([a-f0-9]{32})/documents/([a-f0-9]{32})(?:/([1-9][0-9]?)(/text)?)?",
                    path,
                )
                if m:
                    if m[3]:
                        if m[4]:
                            return self.respond(
                                200, st.doc_text(owner, m[1], m[2], int(m[3]), it.vault)
                            )
                        data, name = st.doc_download(owner, m[1], m[2], int(m[3]), it.vault)
                        return self.respond(200, data, "application/octet-stream", attachment=name)
                    return self.respond(200, st.doc_versions(owner, m[1], m[2]))
                m = re.fullmatch(
                    r"/api/spaces/([a-f0-9]{32})/export/(contacts.csv|agenda.ics)", path
                )
                if m:
                    state = st.fetch(owner, m[1])
                    return self.respond(
                        200,
                        advanced.contact_export(state["records"])
                        if m[2] == "contacts.csv"
                        else advanced.ics_export(state["records"]),
                        "text/csv; charset=utf-8"
                        if m[2] == "contacts.csv"
                        else "text/calendar; charset=utf-8",
                        attachment=m[2],
                    )
                if path == "/oauth/google/callback":
                    q = parse_qs(urlsplit(self.path).query)
                    it.oauth_end(owner, q.get("state", [""])[0], q.get("code", [""])[0])
                    lang = st.language(owner)
                    success, back = (
                        ("Google account connected.", "Return to Operis")
                        if lang == "en"
                        else ("Connexion Google enregistrée.", "Revenir à Operis")
                    )
                    return self.respond(
                        200,
                        f'<!doctype html><html lang="{lang}"><meta charset="utf-8"><title>Operis</title><p>{success} <a href="/">{back}</a></p></html>'.encode(),
                        "text/html; charset=utf-8",
                    )
                m = re.fullmatch(r"/api/spaces/([a-f0-9]{32})/integrations", path)
                if m:
                    return self.respond(200, it.status(owner, m[1]))
                m = re.fullmatch(r"/api/spaces/([a-f0-9]{32})/nas/([a-f0-9]{32})", path)
                if m:
                    data, name = it.nas_download(owner, m[1], m[2])
                    return self.respond(200, data, "application/octet-stream", attachment=name)
                m = re.fullmatch(r"/api/spaces/([a-f0-9]{32})/export/tasks\.xlsx", path)
                if m:
                    state = st.fetch(owner, m[1])
                    return self.respond(
                        200,
                        xlsx_tasks(state["records"]),
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        attachment="Operis-taches.xlsx",
                    )
                m = re.fullmatch(r"/api/spaces/([a-f0-9]{32})/export/([a-f0-9]{32})\.docx", path)
                if m:
                    state = st.fetch(owner, m[1])
                    p = next(
                        (
                            x
                            for x in state["records"]
                            if x["id"] == m[2] and x["kind"] == "project" and not x["archived"]
                        ),
                        None,
                    )
                    require(p, "Projet introuvable.", 404)
                    records = [x for x in state["records"] if x["project"] == p["id"]]
                    return self.respond(
                        200,
                        docx_report(p, records),
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        attachment="Operis-dossier.docx",
                    )
                static = {
                    "/": ("index.html", "text/html; charset=utf-8"),
                    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
                    "/planner.js": ("planner.js", "text/javascript; charset=utf-8"),
                    "/style.css": ("style.css", "text/css; charset=utf-8"),
                }
                if path in static:
                    name, mime = static[path]
                    return self.respond(200, (ROOT / "web" / name).read_bytes(), mime)
                if path == "/api/spaces":
                    return self.respond(
                        200,
                        {
                            "user": owner,
                            "language": st.language(owner),
                            "version": VERSION,
                            "role": st.account_role(owner),
                            "spaces": st.list(owner),
                        },
                    )
                m = re.fullmatch(r"/api/spaces/([a-f0-9]{32})", path)
                if m:
                    return self.respond(200, st.fetch(owner, m[1]))
            if method == "POST":
                m = re.fullmatch(r"/api/spaces/([a-f0-9]{32})/upload", path)
                if m:
                    require(
                        st.upload_slots.acquire(blocking=False),
                        "Un dépôt est déjà en cours. Réessayer.",
                        429,
                    )
                    try:
                        return self.respond(
                            200, st.upload(owner, m[1], self.body(UPLOAD_LIMIT), it.vault)
                        )
                    finally:
                        st.upload_slots.release()
                b = self.body()
                m = re.fullmatch(r"/api/spaces/([a-f0-9]{32})/automation", path)
                if m:
                    from automation import configure

                    result = configure(st, owner, m[1], b)
                    if getattr(self.server, "automation", None):
                        self.server.automation.wake.set()
                    return self.respond(200, result)
                m = re.fullmatch(
                    r"/api/spaces/([a-f0-9]{32})/(document-restore|document-reindex|document-search|portable-import|template)",
                    path,
                )
                if m:
                    op = m[2]
                    if op == "document-restore":
                        return self.respond(200, st.doc_restore_version(owner, m[1], b, it.vault))
                    if op == "document-reindex":
                        require(
                            st.upload_slots.acquire(blocking=False),
                            "Une indexation est déjà en cours.",
                            429,
                        )
                        try:
                            return self.respond(200, st.doc_reindex(owner, m[1], b, it.vault))
                        finally:
                            st.upload_slots.release()
                    if op == "document-search":
                        return self.respond(
                            200, st.doc_search(owner, m[1], b.get("query"), it.vault)
                        )
                    if op == "portable-import":
                        return self.respond(200, st.portable_import(owner, m[1], b))
                    return self.respond(200, st.apply_template(owner, m[1], b))
                m = re.fullmatch(
                    r"/api/spaces/([a-f0-9]{32})/integrations/(nas|nas-disable|google|calendar-sync|calendar-exchange|oauth|disconnect|select|ai|ai-disable)",
                    path,
                )
                if m:
                    space, op = m.groups()
                    it.owner(owner, space)
                    if op == "nas":
                        return self.respond(200, it.nas_list(owner, space, b.get("path", "")))
                    if op == "nas-disable":
                        return self.respond(200, it.revoke_nas(owner, space))
                    if op == "calendar-exchange":
                        from calendar_bridge import exchange
                        return self.respond(200, exchange(it, owner, space, b))
                    if op == "calendar-sync":
                        day = date(b.get("date"))
                        require(day, "Date requise.")
                        # Read remote first; no partial mutation if a page fails or revision changes.
                        snapshot = it.calendar_busy(owner, space, day)
                        return self.respond(
                            200, st.save_busy(owner, space, b.get("rev"), day, snapshot)
                        )
                    if op == "google":
                        return self.respond(200, it.google_list(owner, space, b.get("provider"), b))
                    if op == "oauth":
                        if self.headers.get("Origin"):
                            redirect = it.env.get(
                                "OPERIS_GOOGLE_REDIRECT",
                                "http://127.0.0.1:8095/oauth/google/callback",
                            )
                            require(
                                redirect == self.request_origin + CALLBACK,
                                "Ouvrir Operis à l’adresse de retour OAuth configurée.",
                                409,
                            )
                        return self.respond(200, it.oauth_start(owner, space, b.get("provider")))
                    if op == "disconnect":
                        return self.respond(200, it.disconnect(owner, space, b.get("provider")))
                    if op == "ai":
                        return self.respond(200, it.ai(owner, space, b))
                    if op == "ai-disable":
                        return self.respond(200, it.disable_ai(owner, space, b.get("provider")))
                    item = it.untoken(owner, space, b.get("token"))
                    provider = item["provider"]
                    if provider == "nas":
                        root, rel = it.nas_base(space)
                        p = item["extra"]["path"]
                        require(
                            item["record"]["external"]["key"] == it.nas_key(space, rel, p),
                            "Autorisation NAS modifiée.",
                            403,
                        )
                        from connectors import safe_fd

                        with safe_fd(root, "/".join(x for x in (rel, p) if x)):
                            pass
                    else:
                        require(
                            bool(it.get(space, provider).get("refresh_token")),
                            "Connecteur déconnecté.",
                            403,
                        )
                    return self.respond(200, st.import_external(owner, space, b, item["record"]))
                if path == "/api/spaces":
                    return self.respond(201, st.create(owner, b.get("name")))
                if path == "/api/import":
                    return self.respond(
                        201, st.create(owner, string(b.get("name"), 100, True), imported_state(b))
                    )
                m = re.fullmatch(r"/api/spaces/([a-f0-9]{32})/reference-import", path)
                if m:
                    return self.respond(200,st.import_reference(owner,m[1],b))
                m = re.fullmatch(r"/api/spaces/([a-f0-9]{32})/import-csv", path)
                if m:
                    return self.respond(200, st.import_csv(owner, m[1], b))
                m = re.fullmatch(r"/api/spaces/([a-f0-9]{32})/mutate", path)
                if m:
                    return self.respond(200, st.mutate(owner, m[1], b))
            raise Problem(404, "Page introuvable.")
        except (Problem, ConnectorError) as e:
            self.respond(e.status, {"error": e.message})
        except VaultError:
            self.respond(503, {"error": "Coffre inaccessible ; vérifier la clé."})
        except (TypeError, KeyError, ValueError):
            self.respond(400, {"error": "Données invalides."})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            self.respond(500, {"error": "Erreur du serveur. Aucune modification confirmée."})

    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")


def verify_backup(path, key):
    """Read-only proof of a copied database and its separate vault key."""
    file = Path(path).resolve()
    require(file.is_file(), "Sauvegarde introuvable.")
    with sqlite3.connect(file.as_uri() + "?mode=ro", uri=True) as c:
        c.row_factory = sqlite3.Row
        require(
            c.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "Intégrité SQLite invalide."
        )
        require(
            not c.execute("PRAGMA foreign_key_check").fetchone(), "Clés étrangères incohérentes."
        )
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        require({"accounts", "spaces", "document_versions"} <= tables, "Schéma incomplet.")
        v = Vault(key, existing=True)
        managed = set()
        for row in c.execute("SELECT * FROM spaces"):
            records = relational.read_state(c,row,legacy=not relational.schema_version(c))["records"]
            validate_links(records)
            for record in records:
                if record["kind"] == "document" and record.get("location") == "operis:local":
                    managed.add((row["id"], record["id"]))
        found = set()
        count = 0
        last = {}
        for r in c.execute("SELECT * FROM document_versions ORDER BY space,record,version"):
            pair = (r["space"], r["record"])
            require(r["version"] == last.get(pair, 0) + 1, "Versions non contiguës.")
            last[pair] = r["version"]
            found.add(pair)
            context = f"doc:{r['space']}:{r['record']}:{r['version']}"
            data = v.open(r["content"], context)
            v.open(r["extracted"], context + ":text")
            require(
                len(base64.b64decode(data, validate=True)) == r["size"]
                and v.fingerprint(data) == r["fingerprint"],
                "Version documentaire altérée.",
            )
            count += 1
        require(found == managed, "Références documentaires et versions incohérentes.")
        sealed = count * 2
        if "vault_check" in tables:
            proof = c.execute("SELECT seal FROM vault_check WHERE id=1").fetchone()
            require(
                proof and v.open(proof[0], "operis:vault-check") == "operis", "Clé non confirmée."
            )
            sealed += 1
        if "integration_settings" in tables:
            for r in c.execute("SELECT space,provider,data FROM integration_settings"):
                json.loads(v.open(r["data"], "integration:" + r["space"] + ":" + r["provider"]))
                sealed += 1
        if "instance_secrets" in tables:
            for r in c.execute("SELECT name,data FROM instance_secrets"):
                json.loads(v.open(r["data"], "instance:" + r["name"]))
                sealed += 1
        if "oauth_states" in tables:
            for r in c.execute("SELECT state,verifier FROM oauth_states"):
                v.open(r["verifier"], "oauth:" + r["state"])
                sealed += 1
        if "ai_calls" in tables:
            for r in c.execute("SELECT id,space,result FROM ai_calls WHERE result IS NOT NULL"):
                v.open(r["result"], "ai:" + r["id"] + ":" + r["space"])
                sealed += 1
        return {
            "documents": len(found),
            "versions": count,
            "encrypted_values_checked": sealed,
            "key_confirmed": sealed > 0,
        }


def atomic_backup(st, destination):
    target = Path(destination)
    require(not target.exists() and not target.is_symlink(), "La destination existe déjà.")
    require(target.parent.is_dir(), "Le dossier de sauvegarde doit exister.")
    fd, tmp = tempfile.mkstemp(prefix=".operis-backup-", dir=target.parent)
    os.close(fd)
    try:
        with st.db() as source, sqlite3.connect(tmp) as copy:
            source.backup(copy)
            require(
                copy.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "Sauvegarde invalide."
            )
            require(
                not copy.execute("PRAGMA foreign_key_check").fetchone(), "Sauvegarde incohérente."
            )
        with open(tmp, "rb") as f:
            os.fsync(f.fileno())
        # Atomic publication without replacing any pre-existing backup.
        os.link(tmp, target)
        d = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(d)
        finally:
            os.close(d)
    finally:
        os.unlink(tmp)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default=os.getenv("OPERIS_DB", str(ROOT / "data" / "operis.sqlite3")))
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", default=8095, type=int)
    u = sub.add_parser("add-user")
    u.add_argument("name")
    u.add_argument("--admin", action="store_true")
    pw = sub.add_parser("change-password")
    pw.add_argument("name")
    b = sub.add_parser("backup")
    b.add_argument("destination")
    sub.add_parser("check-db")
    pipe = sub.add_parser(
        "backup-stream", help="Flux privé pour sauvegarde Docker (rediriger la sortie)."
    )
    pipe.add_argument("part", choices=("database", "key"))
    recovery = sub.add_parser("restore-stream", help="Vérifier ou restaurer un flux clé + base.")
    mode = recovery.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--restore-empty", action="store_true")
    v = sub.add_parser("verify-backup")
    v.add_argument("snapshot")
    v.add_argument("key")
    r = sub.add_parser("reindex-space")
    r.add_argument("owner")
    r.add_argument("space")
    r.add_argument("--confirm", action="store_true")
    e = sub.add_parser("export-tree")
    e.add_argument("owner")
    e.add_argument("space")
    e.add_argument("destination")
    e.add_argument("--confirm-plaintext", action="store_true")
    g = sub.add_parser("grant-automation")
    g.add_argument("owner")
    g.add_argument("space")
    g.add_argument("--inbox")
    g.add_argument("--export")
    g.add_argument("--confirm", action="store_true")
    g.add_argument("--confirm-plaintext", action="store_true")
    l = sub.add_parser("list-spaces")
    l.add_argument("owner")
    n = sub.add_parser("grant-nas")
    n.add_argument("owner")
    n.add_argument("space")
    n.add_argument("relative")
    n.add_argument("--brand", default="generic")
    n.add_argument("--transport", default="local")
    n.add_argument("--source", default="")
    i = sub.add_parser("grant-ai")
    i.add_argument("owner")
    i.add_argument("space")
    i.add_argument("provider")
    i.add_argument("model")
    i.add_argument("--calls", type=int, default=5)
    a = p.parse_args()
    os.umask(0o077)
    key_path = os.getenv("OPERIS_VAULT_KEY_FILE") or str(a.db) + ".vault.key"
    if a.cmd == "restore-stream":
        from recovery import restore_stream

        require(not sys.stdin.isatty(), "Flux clé + sauvegarde attendu.")
        result = restore_stream(sys.stdin.buffer, a.db, key_path, verify_backup, check_only=a.check)
        print(json.dumps(result, ensure_ascii=False))
        require(result["key_confirmed"], "Aucune valeur chiffrée pour confirmer la clé.")
        return
    if a.cmd == "verify-backup":
        result = verify_backup(a.snapshot, a.key)
        print(json.dumps(result, ensure_ascii=False))
        return
    if a.cmd not in ("add-user", "serve"):
        require(Path(a.db).is_file(), "Base introuvable.")
    st = Store(a.db)
    if a.cmd == "backup-stream":
        from recovery import stream_backup

        stream_backup(st, key_path, verify_backup, a.part)
        return
    if a.cmd == "add-user":
        pw = getpass.getpass("Mot de passe (14 caractères minimum) : ")
        confirm = getpass.getpass("Confirmer : ")
        require(pw == confirm, "Les mots de passe diffèrent.")
        st.add_user(a.name, pw, "admin" if a.admin else "user")
        print("Compte créé.")
    elif a.cmd == "change-password":
        password = getpass.getpass("Nouveau mot de passe (14 caractères minimum) : ")
        confirm = getpass.getpass("Confirmer : ")
        require(password == confirm and 14 <= len(password) <= 1024, "Mot de passe invalide.")
        st.password(a.name, password)
        print("Mot de passe modifié.")
    elif a.cmd == "reindex-space":
        require(a.confirm, "Réindexation locale à confirmer (--confirm).")
        state = st.fetch(a.owner, a.space)
        key = os.getenv("OPERIS_VAULT_KEY_FILE") or str(st.path) + ".vault.key"
        vault = Vault(key, existing=True)
        ids = [
            r["id"]
            for r in state["records"]
            if r["kind"] == "document" and not r["archived"] and r.get("location") == "operis:local"
        ]
        for rid in ids:
            state = st.doc_reindex(
                a.owner, a.space, {"record": rid, "rev": state["rev"], "confirm": True}, vault
            )
            print(rid, state["index_status"], flush=True)
        print("Réindexation terminée :", len(ids), "documents.")
    elif a.cmd == "export-tree":
        require(
            a.confirm_plaintext, "Export en clair : confirmation --confirm-plaintext nécessaire."
        )
        from tree_export import export_tree

        key = os.getenv("OPERIS_VAULT_KEY_FILE") or str(st.path) + ".vault.key"
        print(
            json.dumps(
                export_tree(st, a.owner, a.space, a.destination, Vault(key, existing=True)),
                ensure_ascii=False,
            )
        )
    elif a.cmd == "grant-automation":
        from automation import grant

        require(a.confirm, "Confirmer l’autorisation des dossiers dédiés.")
        require(not a.export or a.confirm_plaintext, "Confirmer les copies en clair.")
        print(json.dumps(grant(st, a.owner, a.space, a.inbox, a.export), ensure_ascii=False))
    elif a.cmd == "list-spaces":
        for row in st.list(a.owner):
            print(row["id"], row["name"])
    elif a.cmd == "grant-nas":
        Integrations(st).grant_nas(a.owner, a.space, a.relative, a.brand, a.transport, a.source)
        print("NAS autorisé dans cet espace.")
    elif a.cmd == "grant-ai":
        Integrations(st).grant_ai(a.owner, a.space, a.provider, a.model, a.calls)
        print("IA autorisée dans cet espace.")
    elif a.cmd == "check-db":
        with st.db() as c:
            require(
                c.execute("PRAGMA integrity_check").fetchone()[0] == "ok",
                "Intégrité SQLite invalide.",
            )
            require(not c.execute("PRAGMA foreign_key_check").fetchone(), "Relations SQLite incohérentes.")
            for row in c.execute("SELECT * FROM spaces"):
                data = relational.read_state(c,row)
                validate_links(data["records"])
        it = Integrations(st)
        with st.db() as c:
            docs = {
                (r["space"], r["record"])
                for r in c.execute("SELECT space,record FROM document_versions")
            }
            managed = set()
            for row in c.execute("SELECT * FROM spaces"):
                for r in relational.read_state(c,row)["records"]:
                    if r["kind"] == "document" and r.get("location") == "operis:local":
                        managed.add((row["id"], r["id"]))
            require(docs == managed, "Références documentaires et versions incohérentes.")
            for r in c.execute("SELECT * FROM document_versions"):
                context = f"doc:{r['space']}:{r['record']}:{r['version']}"
                data = it.vault.open(r["content"], context)
                it.vault.open(r["extracted"], context + ":text")
                require(
                    len(base64.b64decode(data)) == r["size"]
                    and it.vault.fingerprint(data) == r["fingerprint"],
                    "Version documentaire altérée.",
                )
        print("Intégrité SQLite, relations, coffre et documents : OK.")
    elif a.cmd == "backup":
        atomic_backup(st, a.destination)
        print("Sauvegarde SQLite cohérente créée ; vérifier séparément avec la clé d'origine.")
    else:
        try:
            access = ProxyAccess.from_env(os.environ)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            sys.exit(1)
        server = BoundedHTTPServer((a.host, a.port), Handler)
        server.proxy_access = access
        server.store = st
        server.integrations = Integrations(st)
        from automation import Worker

        server.automation = Worker(st, server.integrations.vault)
        server.automation.start()
        print(f"Operis écoute sur {a.host}:{a.port}", flush=True)
        try:
            server.serve_forever()
        finally:
            server.automation.stop.set()
            server.automation.wake.set()
            server.server_close()


if __name__ == "__main__":
    try:
        main()
    except (Problem, ConnectorError) as e:
        print(e.message, file=sys.stderr)
        sys.exit(1)
    except VaultError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)
    except (OSError, sqlite3.Error, ValueError) as e:
        print("Opération refusée : vérifier le fichier, le format et les droits.", file=sys.stderr)
        sys.exit(1)
