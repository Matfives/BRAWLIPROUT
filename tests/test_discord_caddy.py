"""Exercise the actual route blocks on loopback with an isolated ephemeral CA."""

import http.client
import os
import shutil
import socket
import ssl
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest


def test_caddy_live(tmp_path):
    binary = os.getenv("CADDY_BIN") or shutil.which("caddy")
    if not binary:
        pytest.skip("Caddy absent")
    seen = []

    class Echo(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.path, self.headers.get_all("X-BSTracker-Internal")))
            self.send_response(200)
            self.end_headers()

        do_HEAD = do_GET
        do_POST = do_GET

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Echo) as upstream, socket.socket() as a, socket.socket() as b:
        threading.Thread(target=upstream.serve_forever, daemon=True).start()
        for sock in (a, b):
            sock.bind(("127.0.0.1", 0))
        clear, tls = a.getsockname()[1], b.getsockname()[1]
        source = (Path(__file__).resolve().parents[1] / "Caddyfile").read_text(encoding="utf-8-sig")
        config = source.replace("auto_https disable_redirects", f"""auto_https disable_redirects
    admin off
    default_bind 127.0.0.1
    skip_install_trust
    local_certs
    http_port {clear}
    https_port {tls}""").replace(":80 {", f"http://:{clear} {{").replace(
            "https://{$BRAWL_HOSTNAME}", "https://{$BRAWL_HOSTNAME}:" + str(tls)
        ).replace("app:8000", f"127.0.0.1:{upstream.server_port}")
        (tmp_path / "Caddyfile").write_text(config, encoding="utf-8")
        env = {k: str(tmp_path) for k in ("HOME", "APPDATA", "LOCALAPPDATA", "XDG_DATA_HOME", "XDG_CONFIG_HOME")}
        env.update(BRAWL_HOSTNAME="127.0.0.1", BRAWL_CADDY_ALIASES="")
        a.close()
        b.close()
        with subprocess.Popen(
            [str(Path(binary).resolve()), "run", "--config", "Caddyfile"],
            cwd=tmp_path, env={**os.environ, **env}, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as process:
            try:
                for _ in range(150):
                    assert process.poll() is None
                    roots = list(tmp_path.rglob("root.crt"))
                    if roots and list(tmp_path.rglob("127.0.0.1.crt")):
                        break
                    time.sleep(0.05)
                context = ssl.create_default_context(cafile=str(roots[0]))

                def check(port, path, method="GET", auth=True):
                    args = ("127.0.0.1", port)
                    conn = (http.client.HTTPSConnection(*args, context=context, timeout=4)
                            if port == tls else http.client.HTTPConnection(*args, timeout=4))
                    try:
                        conn.putrequest(method, path)
                        conn.putheader("X-BSTracker-Internal", "discord-v1")
                        conn.putheader("x-bstracker-internal", "duplicate")
                        if auth:
                            conn.putheader("Authorization", "Bearer invalid")
                        conn.endheaders()
                        response = conn.getresponse()
                        response.read()
                        return response.status
                    finally:
                        conn.close()

                assert check(clear, "/public", auth=False) == 308
                assert check(clear, "/public") == 403
                assert check(tls, "/public") == 200
                assert seen == [("/public", None)]
                for port in (clear, tls):
                    for method in ("GET", "HEAD", "POST"):
                        for prefix in ("/internal/", "/INTERNAL/", "//internal/", "/%69nternal/",
                                       "/tmp/../internal/", "/internal%2F", "/internal//", "/./internal/"):
                            status = check(port, prefix + "discord/v1/profil?tag=TEST", method)
                            if prefix == "/internal/":
                                assert status == 404
                            assert status in {400, 403, 404}
                assert seen == [("/public", None)]
            finally:
                process.terminate()
                upstream.shutdown()
