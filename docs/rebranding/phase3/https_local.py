"""Recette locale autonome. Exécuter dans un processus Python neuf depuis le dépôt."""

import os
import socket
import subprocess
import sys
import time
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

import uvicorn

from scripts.https_test_fixture import FIXTURE_BEARER, FixtureTLSConnection, check_archive, check_origins, seed_archive

LOCAL = "127.0.0.1"
NEW = "bstracker.fr"
OLD = "brawliprout.fr"
HOSTS = [NEW, "www." + NEW, OLD, "www." + OLD]


def inspect(host, path, status, *, method="GET", headers=None, location=None, port, ca=None):
    client = FixtureTLSConnection(host, LOCAL, ca, port) if ca else HTTPConnection(LOCAL, port, timeout=5)
    with closing(client):
        client.request(method, path, headers={"Host": host, **(headers or {})})
        with client.getresponse() as r:
            assert (r.status, r.getheader("Location")) == (status, location), (host, path, r.status)
            return r.headers, r.read()


def exercise(http, https, ca):
    from app import main, brand
    from app.seo import PUBLIC_PAGES

    tls = dict(port=https, ca=ca)
    for host in HOSTS:
        inspect(host, "/", 308, port=http, location=f"https://{host}/")
        inspect(host, "/overlay/state", 403, port=http)
        inspect(host, "/", 403, port=http, method="POST")
        inspect(host, "/", 403, port=http, headers={"Authorization": "Bearer invalid"})
        headers, _ = inspect(host, "/connexion", 200, **tls)
        assert any("__Host-" in c and "Secure" in c and "Domain=" not in c
                   for c in headers.get_all("Set-Cookie", []))
    for primary, redirect, sitemap in [(OLD, "0", "0"), (NEW, "1", "0"), (NEW, "1", "1"), (OLD, "0", "0")]:
        os.environ.update(BRAWL_HOSTNAME=primary, BRAWL_PUBLIC_REDIRECTS=redirect, BRAWL_SITEMAP_ENABLED=sitemap)
        main.templates.env.globals["site_brand"] = brand.load_brand()
        check_origins(ca, https, *HOSTS)
        for host in HOSTS:
            headers, shell = inspect(host, "/overlay", 200, **tls)
            assert "connect-src 'self'" in headers["Content-Security-Policy"] and b"analytics" not in shell
            inspect(host, "/overlay/state", 404, **tls)
            if sitemap == "1":
                inspect(host, "/overlay/state", 404, headers={"Authorization": "Bearer invalid"}, **tls)
            for path in ("/static/overlay.js", "/static/overlay.css", "/static/brand/logo-96.webp"):
                inspect(host, path, 200, **tls)
            enabled = host == NEW and sitemap == "1"
            _, xml = inspect(host, "/sitemap.xml", 200 if enabled else 404, **tls)
            _, robots = inspect(host, "/robots.txt", 200, **tls)
            assert (b"Sitemap:" in robots) == enabled
            if enabled:
                assert xml.count(b"<loc>") == 8
            for path in PUBLIC_PAGES:
                if redirect == "1" and host != NEW:
                    for method in ("GET", "HEAD"):
                        inspect(host, path, 301, method=method, location=f"https://{NEW}{path}", **tls)
                else:
                    _, html = inspect(host, path, 200, **tls)
                    assert f'rel="canonical" href="https://{primary}{path}"'.encode() in html
        check_archive()
        print("OK", primary, redirect, sitemap)


def run(directory, binary):
    for key in list(os.environ):
        if key.startswith(("BRAWL_", "RESEND_", "FORWARDED_ALLOW_IPS")):
            del os.environ[key]
    os.environ.update(BRAWL_DB_PATH=str(directory / "isolated.sqlite3"), BRAWL_HOSTNAME=NEW,
                      BRAWL_CADDY_ALIASES=" ".join(HOSTS[1:]), BRAWL_SECURE_COOKIES="1")
    from app import config
    config.ENV_FILE = directory / "unused.env"
    from app import main
    assert main.app.state.collector.archive_path == directory / "isolated.sqlite3"
    seed_archive()
    with socket.socket() as listener:
        listener.bind((LOCAL, 0))
        backend = listener.getsockname()[1]
        with socket.socket() as a, socket.socket() as b:
            a.bind((LOCAL, 0))
            b.bind((LOCAL, 0))
            http, https = a.getsockname()[1], b.getsockname()[1]
        settings = f"""local_certs
    skip_install_trust
    admin off
    persist_config off
    default_bind {LOCAL}
    http_port {http}
    https_port {https}
"""
        source = Path("Caddyfile").read_text(encoding="utf-8")
        assert source.startswith("{\n") and ":80 {" in source and "app:8000" in source
        isolated = source.replace("{\n", "{\n    " + settings, 1).replace(":80 {", f":{http} {{")
        path = directory / "Caddyfile"
        path.write_text(isolated.replace("app:8000", f"{LOCAL}:{backend}"), encoding="utf-8")
        env = os.environ.copy()
        for key in ("APPDATA", "LOCALAPPDATA", "XDG_DATA_HOME", "XDG_CONFIG_HOME", "HOME"):
            env[key] = str(directory)
        server = uvicorn.Server(uvicorn.Config(main.app, lifespan="off", access_log=False,
                                               forwarded_allow_ips=LOCAL, log_level="warning"))
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        log = directory / "caddy.log"
        with log.open("wb") as stream, subprocess.Popen(
            [binary, "run", "--adapter", "caddyfile", "--config", path], cwd=directory, env=env,
            stdout=stream, stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
        ) as process:
            thread.start()
            try:
                for _ in range(150):
                    if process.poll() is not None:
                        raise RuntimeError(log.read_text(encoding="utf-8")[-900:])
                    ca = next(directory.rglob("root.crt"), None)
                    if ca and server.started:
                        try:
                            inspect(NEW, "/robots.txt", 200, port=https, ca=ca)
                            break
                        except OSError:
                            pass
                    time.sleep(.1)
                else:
                    raise RuntimeError("Démarrage local impossible")
                exercise(http, https, ca)
            finally:
                process.terminate()
                process.wait(timeout=10)
                server.should_exit = True
                thread.join(timeout=10)
        assert all(witness not in log.read_bytes() for witness in (FIXTURE_BEARER.encode(), b"TemoinHTTPSStudio"))
        print("OK TLS, OBS, archives et journal Caddy")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions requises")
    with TemporaryDirectory() as tmp:
        run(Path(tmp), Path(sys.argv[1]).resolve(strict=True))
