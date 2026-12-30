"""Start two real server processes consecutively against one temp database."""

from pathlib import Path
import tempfile, subprocess, sys, time, socket, urllib.request, json, base64

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import Store

root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as d:
    db = Path(d) / "persist.sqlite3"
    Store(db).add_user("test", "fictional-password-restart")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    auth = "Basic " + base64.b64encode(b"test:fictional-password-restart").decode()

    def request(path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        h = {"Authorization": auth, "Content-Type": "application/json", "X-Operis-Request": "1"}
        with urllib.request.urlopen(
            urllib.request.Request(url + path, data=data, headers=h), timeout=3
        ) as r:
            return json.load(r)

    def start():
        process = subprocess.Popen(
            [
                sys.executable,
                str(root / "server.py"),
                "--db",
                str(db),
                "serve",
                "--port",
                str(port),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        for _ in range(60):
            try:
                request("/health")
                return process
            except OSError:
                time.sleep(0.05)
        process.terminate()
        raise RuntimeError("Server startup failed")

    p = start()
    try:
        i = request("/api/spaces")["spaces"][0]["id"]
        request(
            f"/api/spaces/{i}/mutate",
            {
                "rev": 0,
                "action": "upsert",
                "record": {"kind": "task", "title": "Persistance fictive"},
            },
        )
    finally:
        p.terminate()
        p.wait(timeout=5)
    p = start()
    try:
        state = request(f"/api/spaces/{i}")
        assert state["records"][0]["title"] == "Persistance fictive" and state["rev"] == 1
    finally:
        p.terminate()
        p.wait(timeout=5)
    print("PASS : données conservées après arrêt et redémarrage de deux processus serveur.")
