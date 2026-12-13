"""Serveur S3 minimal pour contrôler les requêtes réelles du SDK sur la boucle locale."""

import base64
import hashlib
import shutil
import ssl
import subprocess
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock, Thread


IDENTITY = {"access_key_id": "test-invalide-identity", "secret_access_key": "test-invalide-secret"}


def certificate(directory):
    openssl = shutil.which("openssl")
    if openssl is None:
        raise FileNotFoundError("OpenSSL est nécessaire au simulateur TLS.")
    cert, key = directory / "cert.pem", directory / "temporary-key.pem"
    subprocess.run(
        [openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
         "-subj", "/CN=offsite-s3-test", "-addext", "subjectAltName=IP:127.0.0.1",
         "-keyout", str(key), "-out", str(cert)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30,
    )
    return cert, key


class Simulator(ThreadingHTTPServer):
    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.lock = Lock()
        self.objects = {}
        self.calls = []
        self.redirect = False


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, _format, *_args):
        pass

    def answer(self, status, code="", **headers):
        body = f"<Error><Code>{code}</Code></Error>".encode() if code else b""
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_PUT(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        checksum = base64.b64encode(hashlib.sha256(body).digest()).decode()
        with self.server.lock:
            self.server.calls.append(("PUT", self.path))
            if self.server.redirect:
                self.answer(307, "TemporaryRedirect", Location="https://127.0.0.1:1/")
            elif f"Credential={IDENTITY['access_key_id']}/" not in self.headers.get("Authorization", ""):
                self.answer(403, "InvalidAccessKeyId")
            elif self.headers.get("If-None-Match") != "*":
                self.answer(403, "AccessDenied")
            elif self.headers.get("x-amz-checksum-sha256") != checksum:
                self.answer(400, "BadDigest")
            elif self.path in self.server.objects:
                self.answer(412, "PreconditionFailed")
            else:
                self.server.objects[self.path] = body
                self.answer(200, ETag='"autre-valeur"', **{"x-amz-checksum-sha256": checksum})

    def do_HEAD(self):
        self.server.calls.append(("HEAD", self.path))
        self.answer(403)


@contextmanager
def serve_s3(cert, key):
    with Simulator() as server:
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(cert, key)
        server.socket = tls.wrap_socket(server.socket, server_side=True)
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield server, f"https://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            worker.join()
