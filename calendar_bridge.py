"""Opt-in, two-way exchange with an application-created Google calendar.

No access to other calendars through the write connector; only event titles,
times and availability are sent. Conflicts are reported, never overwritten.
"""
import datetime as dt
import json
import re
import threading
import urllib.parse as u
from zoneinfo import ZoneInfo
from connectors import need, sha, jsonstr, ConnectorError

BASE = "https://www.googleapis.com/calendar/v3"
PROVIDER = "calendar-write"
STATE = "calendar-bridge"
PARIS = ZoneInfo("Europe/Paris")
LOCK = threading.Lock()
FIELDS = "id,summary,start,end,status,transparency,etag,recurrence,recurringEventId,attendees,eventType"


def local_event(r):
    if r.get("all_day"):
        end = dt.date.fromisoformat(r.get("end_date", r["date"])) + dt.timedelta(days=1)
        start, end = {"date": r["date"]}, {"date": end.isoformat()}
    else:
        def stamp(h):
            return dt.datetime.fromisoformat(r["date"] + "T" + h).replace(tzinfo=PARIS).isoformat()
        start, end = {"dateTime": stamp(r["start"])}, {"dateTime": stamp(r["end"])}
    return {"summary": r["title"], "start": start, "end": end,
            "transparency": "opaque" if r.get("busy", True) else "transparent"}


def remote_event(e):
    if e.get("status") == "cancelled":
        return None
    if e.get("recurrence") or e.get("recurringEventId") or e.get("attendees") or e.get("eventType", "default") != "default":
        raise ValueError("unsupported event")
    title = e.get("summary", "Événement sans titre")
    if not isinstance(title, str) or not title.strip() or len(title) > 180:
        raise ValueError("unsupported title")
    a, b = e["start"], e["end"]
    if "date" in a and "date" in b:
        d, end = dt.date.fromisoformat(a["date"]), dt.date.fromisoformat(b["date"]) - dt.timedelta(days=1)
        if end < d:
            raise ValueError("invalid all-day dates")
        r = {"date": d.isoformat(), "end_date": end.isoformat(), "all_day": True, "start": "00:00", "end": "24:00"}
    else:
        d, end = (dt.datetime.fromisoformat(x["dateTime"]) for x in (a, b))
        if d.tzinfo is None or end.tzinfo is None:
            raise ValueError("missing timezone")
        d, end = d.astimezone(PARIS), end.astimezone(PARIS)
        if d.date() != end.date() or d >= end or d.second or end.second or d.microsecond or end.microsecond or d.utcoffset() != end.utcoffset():
            raise ValueError("unsupported time range")
        r = {"date": d.date().isoformat(), "end_date": d.date().isoformat(), "all_day": False,
             "start": d.strftime("%H:%M"), "end": end.strftime("%H:%M")}
    return {**r, "kind": "event", "title": title.strip(), "busy": e.get("transparency") != "transparent", "google_sync": True}


def status(it, space):
    state = it.get(space, STATE)
    return {"created": bool(state.get("calendar")), "last_sync": state.get("last_sync", "")}


def request(it, headers, url, method="GET", body=None, etag=None):
    h = dict(headers)
    if body is not None:
        h["Content-Type"] = "application/json"
    if etag:
        h["If-Match"] = etag
    return it.call(url, h, jsonstr(body).encode() if body is not None else None, method)


def exchange(it, owner, space, body):
    from server import clean_record, validate_links, now, LIMIT
    it.owner(owner, space)
    need(body.get("confirm") is True, "Confirmation requise.")
    need(LOCK.acquire(blocking=False), "Synchronisation déjà en cours.", 409)
    try:
        # Revocation and credential changes are rechecked before local commit.
        token = it.get(space, PROVIDER)
        headers = it.access(space, PROVIDER)
        state = it.get(space, STATE)
        if body.get("action") == "create":
            need(not state.get("calendar"), "Agenda Google déjà créé.", 409)
            result = request(it, headers, BASE + "/calendars", "POST", {"summary": "Operis", "timeZone": "Europe/Paris"})
            cid = result.get("id")
            need(isinstance(cid, str) and 0 < len(cid) <= 500, "Identifiant agenda invalide.", 502)
            need(it.get(space, PROVIDER) == token, "Connexion modifiée.", 409)
            it.set(space, STATE, {"calendar": cid, "links": {}})
            return {"created": True}
        need(body.get("action") == "sync", "Action inconnue.")
        need(state.get("calendar"), "Créer d’abord l’agenda dédié.")
        old = it.st.fetch(owner, space)
        need(type(body.get("rev")) is int and old["rev"] == body["rev"], "Recharger l’espace.", 409)
        path = BASE + "/calendars/" + u.quote(state["calendar"], safe="") + "/events"
        remote = {}
        page = ""
        seen = set()
        for _ in range(10):
            params = {"maxResults": 250, "showDeleted": "true", "fields": "nextPageToken,items(" + FIELDS + ")"}
            if page:
                params["pageToken"] = page
            batch = request(it, headers, path + "?" + u.urlencode(params))
            for e in batch.get("items", []):
                rid = e.get("id")
                need(isinstance(rid, str) and 0 < len(rid) <= 1024 and rid not in remote, "Identifiant distant invalide.", 502)
                remote[rid] = e
            page = batch.get("nextPageToken", "")
            if not page:
                break
            need(isinstance(page, str) and page not in seen and len(page) <= 1500, "Pagination invalide.", 502)
            seen.add(page)
        else:
            raise ConnectorError(409, "Agenda trop volumineux pour cette version.")
        links = state.get("links", {})
        records = old["records"]
        changes = {"created": 0, "updated_google": 0, "updated_operis": 0, "imported": 0, "archived": 0, "conflicts": 0, "skipped": 0}
        def signature(e):
            return sha(jsonstr(local_event(e)))
        def write_allowed():
            need(it.get(space, PROVIDER) == token and it.st.fetch(owner, space)["rev"] == old["rev"],
                 "Connexion ou espace modifié : relancer la synchronisation.", 409)
        claimed = {v["remote"] for v in links.values()}
        for r in records:
            if r["kind"] != "event" or r.get("external") or not r.get("google_sync"):
                continue
            link = links.get(r["id"])
            rid = link["remote"] if link else "o" + space + r["id"]
            e = remote.get(rid)
            if r["archived"]:
                # No automatic remote deletion. Explicit confirmation on each batch.
                if link and e and e.get("status") != "cancelled":
                    try:
                        rr = remote_event(e)
                        if not body.get("delete") or signature(rr) != link["base"] or not e.get("etag"):
                            changes["conflicts"] += 1
                            continue
                        write_allowed()
                        request(it, headers, path + "/" + u.quote(rid, safe="") + "?sendUpdates=none", "DELETE", etag=e["etag"])
                        changes["archived"] += 1
                    except ValueError:
                        changes["conflicts"] += 1
                continue
            sig = signature(r)
            if not e:
                if link:
                    changes["conflicts"] += 1
                    continue
                write_allowed()
                result = request(it, headers, path + "?sendUpdates=none", "POST", {**local_event(r), "id": rid})
                need(result.get("id") == rid, "Identifiant distant inattendu.", 502)
                links[r["id"]] = {"remote": rid, "base": sig}
                changes["created"] += 1
                claimed.add(rid)
                continue
            claimed.add(rid)
            try:
                rr = remote_event(e)
            except (ValueError, KeyError, TypeError, OverflowError):
                changes["conflicts"] += 1
                continue
            if rr is None:
                if link and sig == link["base"]:
                    r["archived"] = True
                    changes["archived"] += 1
                else:
                    changes["conflicts"] += 1
                continue
            other = signature(rr)
            if sig == other:
                links[r["id"]] = {"remote": rid, "base": sig}
            elif not link or (sig != link["base"] and other != link["base"]):
                changes["conflicts"] += 1
            elif sig == link["base"]:
                records[records.index(r)] = clean_record({**r, **rr}, r)
                links[r["id"]] = {"remote": rid, "base": other}
                changes["updated_operis"] += 1
            else:
                if not e.get("etag"):
                    changes["conflicts"] += 1
                    continue
                write_allowed()
                request(it, headers, path + "/" + u.quote(rid, safe="") + "?sendUpdates=none", "PATCH", local_event(r), e["etag"])
                links[r["id"]] = {"remote": rid, "base": sig}
                changes["updated_google"] += 1
        for rid, e in remote.items():
            if rid in claimed or e.get("status") == "cancelled":
                continue
            # An earlier partial publish with a deterministic id must never be duplicated.
            if rid.startswith("o" + space):
                changes["conflicts"] += 1
                continue
            try:
                rr = remote_event(e)
                if rr is None:
                    continue
                r = clean_record(rr)
            except (ValueError, KeyError, TypeError, OverflowError):
                changes["skipped"] += 1
                continue
            records.append(r)
            links[r["id"]] = {"remote": rid, "base": signature(r)}
            changes["imported"] += 1
        validate_links(records)
        state["last_sync"] = now()
        state["links"] = links
        old["calendar_busy"] = {}  # old primary snapshots cannot mask freshly changed local events
        journal = old["journal"]
        journal.append({"at": now(), "label": "Synchronisation Google Calendar · " + str(changes["conflicts"]) + " conflit(s)"})
        payload = {k: v for k, v in old.items() if k not in ("id", "name", "rev")}
        payload["journal"] = journal[-1000:]
        encoded = json.dumps(payload, ensure_ascii=False)
        need(len(encoded.encode()) <= LIMIT, "Espace trop volumineux.", 409)
        with it.st.db() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute("SELECT rev FROM spaces WHERE id=? AND owner=?", (space, owner)).fetchone()
            need(row and row["rev"] == old["rev"] and c.execute("SELECT 1 FROM accounts WHERE name=? AND active=1", (owner,)).fetchone(),
                 "Espace modifié : relancer la synchronisation.", 409)
            row = c.execute("SELECT data FROM integration_settings WHERE space=? AND provider=?", (space, PROVIDER)).fetchone()
            need(row and json.loads(it.vault.open(row[0], "integration:" + space + ":" + PROVIDER)) == token,
                 "Connexion modifiée.", 409)
            c.execute("UPDATE spaces SET state=?,rev=rev+1 WHERE id=?", (encoded, space))
            c.execute("INSERT INTO integration_settings VALUES (?,?,?) ON CONFLICT(space,provider) DO UPDATE SET data=excluded.data",
                      (space, STATE, it.vault.seal(jsonstr(state), "integration:" + space + ":" + STATE)))
        return {"changes": changes, "state": it.st.fetch(owner, space)}
    finally:
        LOCK.release()
