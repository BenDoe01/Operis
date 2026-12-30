"""Local document extraction, portable exchange and deterministic templates. AGPL-3.0."""

import base64, csv, datetime as dt, io, re, shutil, subprocess, unicodedata, zipfile, tempfile, sys, threading
from pathlib import PurePath
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo

PARIS = ZoneInfo("Europe/Paris")
MAX_FILE = 8 * 1024 * 1024
MAX_VERSIONS = 30
MAX_SPACE_VERSIONS = 1000
MAX_SPACE_BYTES = 250 * 1024 * 1024
MAX_TEXT = 24000
EXTRACTION_SLOT = threading.BoundedSemaphore(1)
TEMPLATES = {
    "instruction": {
        "label": "Instruction d'un dossier",
        "steps": [
            ("task", "Vérifier la recevabilité", 0),
            ("document", "Pièces justificatives", 0),
            ("task", "Analyser le dossier", 7),
            ("task", "Préparer la décision", 14),
        ],
    },
    "meeting": {
        "label": "Préparer et suivre une réunion",
        "steps": [
            ("task", "Préparer l'ordre du jour", 0),
            ("document", "Compte rendu", 0),
            ("task", "Rédiger le compte rendu", 2),
            ("task", "Suivre les actions décidées", 7),
        ],
    },
    "works": {
        "label": "Suivi de travaux",
        "steps": [
            ("task", "Constater et documenter le besoin", 0),
            ("document", "Devis ou ordre de service", 0),
            ("task", "Planifier l'intervention", 7),
            ("task", "Contrôler la réalisation", 30),
        ],
    },
}
ENGLISH_STEPS = {
    "instruction": [
        "Check eligibility",
        "Supporting documents",
        "Assess the case",
        "Prepare the decision",
    ],
    "meeting": [
        "Prepare the agenda",
        "Meeting minutes",
        "Write the minutes",
        "Follow up on agreed actions",
    ],
    "works": [
        "Identify and document the need",
        "Quotation or work order",
        "Schedule the work",
        "Check completed work",
    ],
}


def normalize(s):
    return "".join(
        c for c in unicodedata.normalize("NFKD", s.casefold()) if not unicodedata.combining(c)
    )


def bounded_xml(z, name, budget):
    info = z.getinfo(name)
    if info.file_size > budget[0] or info.file_size > 2 * 1024 * 1024:
        raise ValueError("XML trop volumineux")
    budget[0] -= info.file_size
    xml = z.read(info)
    if b"<!DOCTYPE" in xml.upper() or b"<!ENTITY" in xml.upper():
        raise ValueError("XML non autorisé")
    return ET.fromstring(xml)


def office_extract(suffix, data):
    # Only selected XML parts, no archive extraction, macros, formula evaluation or links.
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        if len(names) > 2000 or len(names) != len(set(names)):
            raise ValueError("Archive complexe")
        budget = [8 * 1024 * 1024]
        parts = []
        if suffix == ".docx":
            selected = ["word/document.xml"] + [
                n for n in names if re.fullmatch(r"word/(header|footer)[0-9]+\.xml", n)
            ]
            for n in selected[:20]:
                root = bounded_xml(z, n, budget)
                parts.extend(x.text or "" for x in root.iter() if x.tag.endswith("}t"))
        elif suffix == ".pptx":
            selected = sorted(
                (n for n in names if re.fullmatch(r"ppt/slides/slide[0-9]+\.xml", n)),
                key=lambda n: int(re.search(r"([0-9]+)\.xml", n)[1]),
            )
            for n in selected[:30]:
                root = bounded_xml(z, n, budget)
                parts.extend(x.text or "" for x in root.iter() if x.tag.endswith("}t"))
        else:
            shared = []
            if "xl/sharedStrings.xml" in names:
                root = bounded_xml(z, "xl/sharedStrings.xml", budget)
                shared = [
                    "".join(x.text or "" for x in si.iter() if x.tag.endswith("}t"))
                    for si in root
                    if si.tag.endswith("}si")
                ]
            selected = sorted(
                (n for n in names if re.fullmatch(r"xl/worksheets/sheet[0-9]+\.xml", n)),
                key=lambda n: int(re.search(r"([0-9]+)\.xml", n)[1]),
            )
            for n in selected[:20]:
                root = bounded_xml(z, n, budget)
                for cell in root.iter():
                    if not cell.tag.endswith("}c"):
                        continue
                    value = next((x.text or "" for x in cell if x.tag.endswith("}v")), "")
                    if cell.get("t") == "s":
                        value = (
                            shared[int(value)]
                            if value.isdigit() and int(value) < len(shared)
                            else ""
                        )
                    elif cell.get("t") == "inlineStr":
                        value = "".join(x.text or "" for x in cell.iter() if x.tag.endswith("}t"))
                    if value:
                        parts.append(value)
        text = "\n".join(parts)[:MAX_TEXT]
        return text, ("Office · texte/valeurs (extrait limité)" if text else "aucun texte détecté")


def extract(name, data):
    """Local bounded extraction. No network, macros or AI."""
    suffix = PurePath(name.lower()).suffix
    if suffix in (".txt", ".md", ".csv"):
        for encoding in ("utf-8-sig",):
            try:
                return data.decode(encoding)[:MAX_TEXT], "texte · " + encoding
            except UnicodeError:
                pass
        return "", "encodage non reconnu"
    if suffix in (".docx", ".xlsx", ".pptx"):
        try:
            return office_extract(suffix, data)
        except (
            ValueError,
            KeyError,
            IndexError,
            zipfile.BadZipFile,
            ET.ParseError,
            RuntimeError,
            OverflowError,
        ):
            return "", "Office illisible ou limite atteinte"
    if suffix not in (".pdf", ".png", ".jpg", ".jpeg"):
        return "", "format non indexé"
    if not EXTRACTION_SLOT.acquire(blocking=False):
        return "", "extraction occupée ; réindexer"
    deadline = __import__("time").monotonic() + 26
    wrapper = "import resource,os,sys; resource.setrlimit(resource.RLIMIT_AS,(536870912,536870912)); resource.setrlimit(resource.RLIMIT_CPU,(10,10)); resource.setrlimit(resource.RLIMIT_FSIZE,(12582912,12582912)); os.execvp(sys.argv[1],sys.argv[1:])"

    def run(cmd, source):
        if not shutil.which(cmd[0]):
            raise OSError("outil absent")
        remaining = deadline - __import__("time").monotonic()
        if remaining <= 0:
            raise subprocess.TimeoutExpired(cmd, 0)
        with tempfile.TemporaryFile() as output:
            subprocess.run(
                [sys.executable, "-c", wrapper, *cmd],
                input=source,
                stdout=output,
                stderr=subprocess.DEVNULL,
                timeout=min(12, remaining),
                check=True,
            )
            output.seek(0)
            return output.read(12 * 1024 * 1024)

    def ocr(image):
        langs = "eng"
        try:
            if "fra" in run(["tesseract", "--list-langs"], b"").decode().splitlines():
                langs = "fra+eng"
        except (OSError, subprocess.SubprocessError):
            pass
        return run(["tesseract", "stdin", "stdout", "-l", langs], image).decode(
            "utf-8", errors="replace"
        )[:MAX_TEXT]

    try:
        if suffix == ".pdf":
            text = run(["pdftotext", "-f", "1", "-l", "20", "-", "-"], data).decode(
                "utf-8", errors="replace"
            )[:MAX_TEXT]
            if text.strip():
                return text, "PDF · 20 premières pages textuelles"
            # Scanned PDFs: bounded rasterization of at most 3 individual pages.
            out = []
            for page in range(1, 4):
                try:
                    image = run(
                        [
                            "pdftoppm",
                            "-f",
                            str(page),
                            "-l",
                            str(page),
                            "-scale-to",
                            "1800",
                            "-singlefile",
                            "-png",
                            "-",
                        ],
                        data,
                    )
                    if not image:
                        break
                    value = ocr(image)
                    if value.strip():
                        out.append(value)
                except (OSError, subprocess.SubprocessError):
                    break
            text = "\n".join(out)[:MAX_TEXT]
            return (
                text,
                "OCR PDF · jusqu’à 3 premières pages · à contrôler"
                if text
                else "PDF image : aucun texte OCR détecté",
            )
        text = ocr(data)
        return text, "OCR image · à contrôler" if text.strip() else "aucun texte détecté"
    except (OSError, subprocess.SubprocessError):
        return "", "extraction indisponible, échouée ou délai dépassé"
    finally:
        EXTRACTION_SLOT.release()


def parse_upload(body):
    name = body.get("name")
    if (
        not isinstance(name, str)
        or not re.fullmatch(r"[^/\\\x00-\x1f\x7f]{1,180}", name)
        or name in (".", "..")
    ):
        raise ValueError("nom")
    encoded = body.get("data")
    if not isinstance(encoded, str) or len(encoded) > ((MAX_FILE + 2) // 3) * 4:
        raise ValueError("taille")
    data = base64.b64decode(encoded, validate=True)
    if not data or len(data) > MAX_FILE:
        raise ValueError("taille")
    return name, data


def contacts_csv(text):
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")), delimiter=";")
    allowed = {"Nom", "Organisme", "Courriel", "Téléphone"}
    if (
        not reader.fieldnames
        or "Nom" not in reader.fieldnames
        or len(set(reader.fieldnames)) != len(reader.fieldnames)
        or not set(reader.fieldnames) <= allowed
    ):
        raise ValueError("en-têtes")
    out = []
    for i, row in enumerate(reader):
        if i >= 200 or None in row or any(v is None for v in row.values()):
            raise ValueError("lignes CSV")
        if not any(row.values()):
            continue
        out.append(
            {
                "kind": "contact",
                "title": row["Nom"],
                "organisation": row.get("Organisme", ""),
                "email": row.get("Courriel", ""),
                "phone": row.get("Téléphone", ""),
            }
        )
    return out


def unfold(text):
    return re.sub(r"\r?\n[ \t]", "", text).replace("\r\n", "\n").split("\n")


def unescape(s):
    return re.sub(r"\\([nN,;\\])", lambda m: "\n" if m[1].lower() == "n" else m[1], s)


def ics_date(key, value):
    if key not in ("DTSTART", "DTEND", "DTSTART;TZID=Europe/Paris", "DTEND;TZID=Europe/Paris"):
        raise ValueError("fuseau")
    if not re.fullmatch(r"\d{8}T\d{6}Z?", value):
        raise ValueError("date")
    time = dt.datetime.strptime(value.rstrip("Z"), "%Y%m%dT%H%M%S")
    if value.endswith("Z"):
        time = time.replace(tzinfo=dt.timezone.utc).astimezone(PARIS)
    if time.second:
        raise ValueError("secondes")
    return time.date().isoformat(), time.strftime("%H:%M")


def ics_events(text):
    """Strict limited subset: standalone, nonrecurring single-day timed VEVENT."""
    out = []
    item = None
    calendar = False
    for line in unfold(text):
        if line == "BEGIN:VCALENDAR":
            calendar = True
        elif line == "BEGIN:VEVENT":
            if item is not None or not calendar:
                raise ValueError("structure")
            item = {}
        elif line == "END:VEVENT":
            if item is None or not all(k in item for k in ("SUMMARY", "DTSTART", "DTEND")):
                raise ValueError("champs")
            a, b = item["DTSTART"], item["DTEND"]
            if a[0] != b[0] or a[1] >= b[1]:
                raise ValueError("événement multijour")
            out.append(
                {
                    "kind": "event",
                    "title": item["SUMMARY"],
                    "date": a[0],
                    "start": a[1],
                    "end": b[1],
                    "body": item.get("DESCRIPTION", ""),
                }
            )
            item = None
            if len(out) > 200:
                raise ValueError("limite")
        elif item is not None:
            key, sep, val = line.partition(":")
            base = key.split(";")[0]
            if not sep or base in (
                "RRULE",
                "RDATE",
                "EXDATE",
                "RECURRENCE-ID",
                "DURATION",
                "STATUS",
                "TRANSP",
            ):
                raise ValueError("événement non pris en charge")
            if base in ("DTSTART", "DTEND", "SUMMARY", "DESCRIPTION"):
                if base in item:
                    raise ValueError("doublon")
                item[base] = ics_date(key, val) if base in ("DTSTART", "DTEND") else unescape(val)
    if item is not None or not calendar or "END:VCALENDAR" not in unfold(text):
        raise ValueError("structure")
    return out


def ics_export(records):
    def esc(s):
        return (
            s.replace("\\", "\\\\")
            .replace("\n", "\\n")
            .replace("\r", "")
            .replace(",", "\\,")
            .replace(";", "\\;")
        )

    def fold(s):
        lines = []
        line = ""
        for ch in s:
            if len((line + ch).encode()) > 75:
                lines.append(line)
                line = " "
            line += ch
        return "\r\n".join(lines + [line])

    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Operis//FR", "CALSCALE:GREGORIAN"]
    for r in records:
        if r["kind"] != "event" or r["archived"]:
            continue

        # UTC preserves actual local time, including DST on ordinary days.
        def stamp(h):
            d = dt.datetime.fromisoformat(r["date"] + "T" + h).replace(tzinfo=PARIS)
            return d.astimezone(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")

        lines += [
            "BEGIN:VEVENT",
            "UID:" + r["id"] + "@operis.local",
            "DTSTAMP:" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
            ("DTSTART;VALUE=DATE:" + r["date"].replace("-", "")) if r.get("all_day") else "DTSTART:" + stamp(r["start"]),
            ("DTEND;VALUE=DATE:" + (dt.date.fromisoformat(r.get("end_date", r["date"])) + dt.timedelta(days=1)).strftime("%Y%m%d")) if r.get("all_day") else "DTEND:" + stamp(r["end"]),
            "SUMMARY:" + esc(r["title"]),
            "DESCRIPTION:" + esc(r["body"]),
            "END:VEVENT",
        ]
    return ("\r\n".join(fold(l) for l in lines + ["END:VCALENDAR"]) + "\r\n").encode()


def contact_export(records):
    stream = io.StringIO()
    w = csv.writer(stream, delimiter=";")
    w.writerow(["Nom", "Organisme", "Courriel", "Téléphone"])

    def safe(s):
        return (
            "'" + s
            if s.lstrip().startswith(("=", "+", "-", "@")) or s.startswith(("\r", "\n", "\t"))
            else s
        )

    for r in records:
        if r["kind"] == "contact" and not r["archived"]:
            w.writerow([safe(r.get(k, "")) for k in ("title", "organisation", "email", "phone")])
    return stream.getvalue().encode("utf-8-sig")


# Classification conservatrice, déterministe, modifiable par l'utilisateur.
CLASSIFICATION_RULES = {
    "Comptes rendus": (
        "compte rendu",
        "proces verbal",
        "releve de decisions",
        "reunion cr",
        "meeting minutes",
        "minutes of meeting",
    ),
    "Courriers": ("courrier", "lettre", "correspondance", "letter", "correspondence", "relance"),
    "Conventions": ("convention", "avenant", "agreement", "amendment"),
    "Marchés": (
        "marche public",
        "dce",
        "cctp",
        "ccap",
        "bpu",
        "dpgf",
        "acte engagement",
        "tender",
        "procurement",
    ),
    "Finances": (
        "facture",
        "devis",
        "mandat",
        "redevance",
        "subvention paiement",
        "bon de commande",
        "invoice",
        "quotation",
        "purchase order",
    ),
    "Études": (
        "etude",
        "diagnostic",
        "expertise",
        "rapport technique",
        "technical report",
        "study",
    ),
    "Plans et cartes": (
        "plan cadastral",
        "carte",
        "plan masse",
        "plan situation",
        "site plan",
        "map",
    ),
    "Photos": ("photo", "photographie", "photograph"),
}


def phrase(s):
    return " " + re.sub(r"[^a-z0-9]+", " ", normalize(s)).strip() + " "


def validate_rules(raw):
    if not isinstance(raw, dict) or len(raw) > 30:
        raise ValueError("30 catégories maximum")
    result = {}
    for label, terms in raw.items():
        if (
            not isinstance(label, str)
            or not label.strip()
            or len(label) > 100
            or label.strip() == "À classer"
            or not isinstance(terms, list)
            or not 1 <= len(terms) <= 20
        ):
            raise ValueError("Règle invalide")
        if any(not isinstance(t, str) or not 2 <= len(phrase(t).strip()) <= 100 for t in terms):
            raise ValueError("Mot-clé invalide")
        result[label.strip()] = list(dict.fromkeys(phrase(t).strip() for t in terms))
    return result


def classify(title, name, text="", custom=None):
    primary = phrase(title + " " + PurePath(name).stem)
    secondary = phrase(text[:4000])
    rules = {**CLASSIFICATION_RULES, **(custom or {})}

    def matches(s, rules):
        return {k for k, terms in rules.items() if any(" " + term + " " in s for term in terms)}

    for content, reason in ((primary, "titre/nom"), (secondary, "extrait")):
        groups = matches(content, custom or {}) or matches(content, rules)
        if len(groups) == 1:
            return next(iter(groups)), "automatique (" + reason + ")"
        if groups:
            break
    return "À classer", "automatique (ambigu ou inconnu)"


def suggest_project(records, title, name, text=""):
    projects = [
        p
        for p in records
        if p["kind"] == "project" and not p["archived"] and p.get("status") != "done"
    ]
    for value in (phrase(title + " " + PurePath(name).stem), phrase(text[:4000])):
        matches = []
        for p in projects:
            aliases = [
                phrase(t).strip()
                for t in [p["title"]] + p.get("document_aliases", "").split(";")
                if len(phrase(t).strip()) >= 4
            ]
            if any(" " + t + " " in value for t in aliases):
                matches.append(p["id"])
        if matches:
            return matches[0] if len(matches) == 1 else ""
    return ""


def folder_segment(name, fallback="Sans classement"):
    # Windows/SMB-compatible names, no separators or control characters.
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]', "_", str(name)).strip(" .")
    s = s[:80].rstrip(" .") or fallback
    if re.fullmatch(r"(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", s):
        s = "_" + s
    return s
