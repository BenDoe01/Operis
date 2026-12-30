"""Explicit cleartext filesystem snapshot, never modifies source files. AGPL-3.0."""

import base64, csv, hashlib, os, re
from pathlib import Path
from advanced import folder_segment
from vault import VaultError


def export_tree(store, owner, space, destination, vault, expected_rev=None):
    from sys import modules

    require = modules[store.__class__.__module__].require
    target = Path(destination)
    require(
        target.is_absolute() and target.parent.is_dir(),
        "Choisir un nouveau dossier absolu sous un répertoire existant.",
    )
    require(not target.exists() and not target.is_symlink(), "La destination existe déjà.")
    # Exclusive creation; any interrupted snapshot remains marked INCOMPLETE; never overwrite.
    state = store.fetch(owner, space)
    require(
        expected_rev is None or expected_rev == state["rev"],
        "Espace modifié ; relancer l’export.",
        409,
    )
    os.mkdir(target, 0o700)
    incomplete = target / ".INCOMPLETE"
    incomplete.write_text("Export non terminé. Ne pas utiliser.\n", encoding="utf-8")
    assignments = {}
    used = {}
    rows = []

    def unique(parent, label, key):
        pair = (str(parent), key)
        if pair in assignments:
            return assignments[pair]
        p = folder_segment(label)
        seen = used.setdefault(str(parent), set())
        name = p
        if name.casefold() in seen:
            name = p + " [" + hashlib.sha256(key.encode()).hexdigest()[:8] + "]"
        require(name.casefold() not in seen, "Collision de classement.")
        seen.add(name.casefold())
        assignments[pair] = name
        return name

    def textfile(path, content):
        with path.open("x", encoding="utf-8") as f:
            f.write(content)

    def safe_csv(s):
        s = str(s or "")
        return "'" + s if s.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")) else s

    try:
        # Capture state and documents under one read transaction; revision must match initial authorization.
        with store.db() as c:
            c.execute("BEGIN")
            row = c.execute(
                "SELECT rev,state FROM spaces WHERE id=? AND owner=?", (space, owner)
            ).fetchone()
            require(row and row["rev"] == state["rev"], "Espace modifié ; relancer l'export.", 409)
            projects = {
                r["id"]: r for r in state["records"] if r["kind"] == "project" and not r["archived"]
            }
            paths = {}
            for pid, p in sorted(projects.items(), key=lambda x: x[1]["title"].casefold()):
                act = p.get("activity") or "Activités"
                base = target / unique(target, act, "activity:" + act)
                folder = base / unique(base, p["title"], pid)
                folder.mkdir(parents=True, exist_ok=True)
                paths[pid] = folder
                # Metadata summary, without making task export mandatory.
                textfile(folder / "Projet.txt", p["title"] + "\n" + p.get("body", "") + "\n")
            for r in sorted(state["records"], key=lambda x: x["title"].casefold()):
                if r["kind"] != "document" or r["archived"]:
                    continue
                parent = paths.get(r.get("project"))
                if parent is None:
                    base = target / unique(target, "Activités", "activity:Activités")
                    parent = base / unique(base, "Hors projet", "unassigned")
                cat = r.get("category") or "À classer"
                folder = parent / unique(parent, cat, "category:" + cat)
                folder.mkdir(parents=True, exist_ok=True)
                name = folder_segment(r["title"]) + " [" + r["id"][:8] + "]"
                version = ""
                sha = ""
                kind = "référence"
                if r.get("location") == "operis:local":
                    b = c.execute(
                        "SELECT * FROM document_versions WHERE space=? AND record=? ORDER BY version DESC LIMIT 1",
                        (space, r["id"]),
                    ).fetchone()
                    require(b, "Version manquante.")
                    version = b["version"]
                    context = f"doc:{space}:{r['id']}:{version}"
                    content = vault.open(b["content"], context)
                    data = base64.b64decode(content, validate=True)
                    require(
                        len(data) == b["size"] and vault.fingerprint(content) == b["fingerprint"],
                        "Version altérée.",
                    )
                    ext = Path(b["name"]).suffix
                    ext = ext if re.fullmatch(r"\.[A-Za-z0-9]{1,15}", ext) else ""
                    path = folder / (name + ext)
                    with path.open("xb") as f:
                        f.write(data)
                    sha = hashlib.sha256(data).hexdigest()
                    kind = "copie de la version actuelle"
                else:
                    path = folder / (
                        name
                        + (".attendue.txt" if r.get("check") == "expected" else ".reference.txt")
                    )
                    textfile(
                        path,
                        "Titre : "
                        + r["title"]
                        + "\nSource : "
                        + r.get("location", "")
                        + "\nÉtat : "
                        + r.get("check", "")
                        + "\n"
                        + r.get("body", "")
                        + "\n",
                    )
                rows.append(
                    [
                        r["id"],
                        r["title"],
                        projects.get(r.get("project"), {}).get("title", ""),
                        cat,
                        kind,
                        version,
                        str(path.relative_to(target)),
                        sha,
                    ]
                )
        with (target / "Inventaire.csv").open("x", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(
                [
                    "ID Operis",
                    "Titre",
                    "Projet",
                    "Catégorie",
                    "Type",
                    "Version",
                    "Chemin relatif",
                    "SHA256",
                ]
            )
            w.writerows([[safe_csv(x) for x in r] for r in rows])
        textfile(
            target / "Lisez-moi.txt",
            "Copie de consultation en clair · espace "
            + state["name"]
            + " · révision "
            + str(state["rev"])
            + "\n"
            "Activité / Projet / Catégorie / Fichier. Les versions antérieures et les secrets restent dans la sauvegarde SQLite + clé. "
            "Les références externes sont des fiches de lien, non des copies. Les modifications de ces fichiers ne sont pas resynchronisées.\n",
        )
        incomplete.unlink()
        return {"documents": len(rows), "projects": len(paths), "revision": state["rev"]}
    except BaseException:
        # Preserve evidence that this is not a usable snapshot. Do not remove any user-selected directory.
        raise
