"""Small deterministic OOXML reports: no executable formulas or external relations."""

import io, zipfile, xml.etree.ElementTree as ET
from datetime import datetime

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
R = "http://schemas.openxmlformats.org/package/2006/relationships"
OD = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"


def clean(x):
    return "".join(
        c
        for c in str("" if x is None else x)
        if c in "\t\n\r"
        or ord(c) >= 32
        and ord(c) not in (0xFFFE, 0xFFFF)
        and not 0xD800 <= ord(c) <= 0xDFFF
    )


def xml(e):
    return ET.tostring(e, encoding="utf-8", xml_declaration=True)


def add(parent, ns, name, attrs=None, text=None):
    e = ET.SubElement(parent, "{" + ns + "}" + name, attrs or {})
    if text is not None:
        e.text = clean(text)
    return e


def package(parts, content, root_target):
    c = ET.Element("{" + CT + "}Types")
    add(
        c,
        CT,
        "Default",
        {
            "Extension": "rels",
            "ContentType": "application/vnd.openxmlformats-package.relationships+xml",
        },
    )
    add(c, CT, "Default", {"Extension": "xml", "ContentType": "application/xml"})
    for path, t in content.items():
        add(c, CT, "Override", {"PartName": "/" + path, "ContentType": t})
    rel = ET.Element("{" + R + "}Relationships")
    add(
        rel, R, "Relationship", {"Id": "rId1", "Type": OD + "officeDocument", "Target": root_target}
    )
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", xml(c))
        z.writestr("_rels/.rels", xml(rel))
        for path, data in parts.items():
            z.writestr(path, data)
    return out.getvalue()


STATUS = {
    "inbox": "Réception",
    "todo": "À faire",
    "doing": "En cours",
    "waiting": "En attente",
    "done": "Terminé",
    "suspended": "Suspendu",
    "cancelled": "Annulé",
    "not_applicable": "Sans objet",
    "information": "Information seulement",
}


def docx_report(project, records):
    d = ET.Element("{" + W + "}document")
    body = add(d, W, "body")

    def para(text, heading=False, large=False):
        for line in clean(text).split("\n"):
            p = add(body, W, "p")
            pr = add(p, W, "pPr")
            add(pr, W, "spacing", {"{" + W + "}after": "100"})
            run = add(p, W, "r")
            rp = add(run, W, "rPr")
            add(rp, W, "rFonts", {"{" + W + "}ascii": "Arial", "{" + W + "}hAnsi": "Arial"})
            add(rp, W, "sz", {"{" + W + "}val": "32" if large else "26" if heading else "22"})
            if heading or large:
                add(rp, W, "b")
            add(run, W, "t", {"{http://www.w3.org/XML/1998/namespace}space": "preserve"}, line)

    para(" · ".join(filter(None,[project.get("reference"),project["title"]])), large=True)
    para(
        "État du dossier : "
        + STATUS.get(project.get("status"), "")
        + " – échéance : "
        + (project.get("due") or "non renseignée")
    )
    def workflow(r):
        for label,key in (("Référence","reference"),("Source","source_ref"),("Condition de reprise","resume_condition"),("Échéance institutionnelle","institutional_due"),("Consigne de relance","followup_policy")):
            value=r.get(key)
            if value:
                para(label+" : "+{"allowed":"Autorisée","forbidden":"Interdite","unspecified":"Non renseignée"}.get(value,value) if key=="followup_policy" else label+" : "+str(value))
        if r["kind"]=="task":
            for label,key in (("Estimation (min)","duration"),("Réalisé cumulé (min)","actual_minutes")):
                value=r.get(key)
                para(label+" : "+(str(value) if value is not None else "Non renseigné"))
    workflow(project)
    if project.get("body"):
        para(project["body"])
    for kind, label in [
        ("task", "Actions"),
        ("decision", "Décisions"),
        ("document", "Documents"),
        ("event", "Agenda"),
        ("note", "Notes"),
        ("contact", "Contacts"),
    ]:
        para(label, True)
        rows = [r for r in records if r["kind"] == kind and not r["archived"]]
        if not rows:
            para("Aucun élément.")
        for r in rows:
            para(
                "• "
                + r["title"]
                + (
                    " — "
                    + STATUS.get(r.get("status"), "")
                    + " ; échéance : "
                    + (r.get("due") or "non renseignée")
                    if kind == "task"
                    else ""
                )
                + (
                    " — " + r.get("date", "") + " " + r.get("start", "") + "–" + r.get("end", "")
                    if kind == "event"
                    else ""
                )
            )
            if kind == "task":
                workflow(r)
            if kind == "document":
                para(
                    "Référence : "
                    + (r.get("location") or "pièce attendue")
                    + " ; contrôle : "
                    + r.get("check", "")
                )
            if r.get("body"):
                para(r["body"])
    sec = add(body, W, "sectPr")
    add(sec, W, "pgSz", {"{" + W + "}w": "11906", "{" + W + "}h": "16838"})
    add(
        sec,
        W,
        "pgMar",
        {
            "{" + W + "}top": "1417",
            "{" + W + "}bottom": "1417",
            "{" + W + "}left": "1417",
            "{" + W + "}right": "1417",
        },
    )
    return package(
        {"word/document.xml": xml(d)},
        {
            "word/document.xml": "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
        },
        "word/document.xml",
    )


def xlsx_tasks(records):
    by = {r["id"]: r["title"] for r in records}
    refs = {r["id"]: r.get("reference","") for r in records}
    rows = [
        [
            "Titre",
            "Projet",
            "État",
            "Échéance",
            "Relance",
            "Priorité",
            "Durée (min)",
            "Interlocuteur",
            "Référence ACT", "Référence DOS", "Échéance institutionnelle", "Temps réalisé (min)", "Source", "Condition de reprise", "Consigne de relance",
        ]
    ]
    for r in records:
        if r["kind"] == "task" and not r["archived"]:
            rows.append(
                [
                    r["title"],
                    by.get(r.get("project"), ""),
                    STATUS.get(r["status"], ""),
                    r.get("due", ""),
                    r.get("followup", ""),
                    r["priority"],
                    r["duration"],
                    by.get(r.get("contact"), ""),
                    r.get("reference",""),refs.get(r.get("project"),""),r.get("institutional_due",""),r.get("actual_minutes"),r.get("source_ref",""),r.get("resume_condition",""),{"allowed":"Autorisée","forbidden":"Interdite","unspecified":"Non renseignée"}.get(r.get("followup_policy"),""),
                ]
            )
    ws = ET.Element("{" + S + "}worksheet")
    cols = add(ws, S, "cols")
    for i, w in enumerate([55, 30, 18, 14, 14, 12, 16, 30, 18, 18, 22, 20, 35, 40, 24], 1):
        add(cols, S, "col", {"min": str(i), "max": str(i), "width": str(w), "customWidth": "1"})
    sheet = add(ws, S, "sheetData")
    for idx, vals in enumerate(rows, 1):
        row = add(sheet, S, "row", {"r": str(idx)})
        for j, v in enumerate(vals):
            ref = chr(65 + j) + str(idx)
            if type(v) is int:
                add(add(row, S, "c", {"r": ref}), S, "v", text=v)
            else:
                add(
                    add(add(row, S, "c", {"r": ref, "t": "inlineStr"}), S, "is"),
                    S,
                    "t",
                    {"{http://www.w3.org/XML/1998/namespace}space": "preserve"},
                    v,
                )
    add(ws, S, "autoFilter", {"ref": "A1:O" + str(len(rows))})
    wb = ET.Element("{" + S + "}workbook")
    sheets = add(wb, S, "sheets")
    add(
        sheets, S, "sheet", {"name": "Tâches", "sheetId": "1", "{" + OD.rstrip("/") + "}id": "rId1"}
    )
    rel = ET.Element("{" + R + "}Relationships")
    add(
        rel,
        R,
        "Relationship",
        {"Id": "rId1", "Type": OD + "worksheet", "Target": "worksheets/sheet1.xml"},
    )
    return package(
        {
            "xl/workbook.xml": xml(wb),
            "xl/_rels/workbook.xml.rels": xml(rel),
            "xl/worksheets/sheet1.xml": xml(ws),
        },
        {
            "xl/workbook.xml": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml",
            "xl/worksheets/sheet1.xml": "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml",
        },
        "xl/workbook.xml",
    )
