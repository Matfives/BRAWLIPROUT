"""Serveur S3 minimal pour contrôler les requêtes réelles du SDK sur la boucle locale."""

import base64
import hashlib
import shutil
import ssl
import subprocess
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock, Thread
from urllib.parse import parse_qs, unquote, urlsplit
from xml.etree import ElementTree as XML


IDENTITY = {"access_key_id": "test-invalide-identity", "secret_access_key": "test-invalide-secret"}
READER = {"access_key_id": "test-invalide-lecteur", "secret_access_key": "test-invalide-lecture"}


def certificate(directory):
    openssl = shutil.which("openssl")
    if openssl is None:
        raise FileNotFoundError("OpenSSL est nécessaire au simulateur TLS.")
    cert, key = directory / "cert.pem", directory / "temporary-key.pem"
    subprocess.run(
        [openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
         "-subj", "/CN=offsite-s3-test", "-addext", "subjectAltName=IP:127.0.0.1,IP:10.0.2.2",
         "-keyout", str(key), "-out", str(cert)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30,
    )
    return cert, key


class Simulator(ThreadingHTTPServer):
    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.lock = Lock()
        self.objects = {}
        self.versions = {}
        self.calls = []
        self.redirect = False

    def store(self, path, body):
        versions = self.versions.setdefault(path, [])
        version = f"fixture-{len(versions) + 1}"
        versions.append((version, body, datetime.now(timezone.utc).isoformat()))
        self.objects[path] = body
        return version


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, _format, *_args):
        pass

    def answer(self, status, code="", *, body=b"", **headers):
        if code:
            body = f"<Error><Code>{code}</Code></Error>".encode()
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
                self.server.store(self.path, body)
                self.answer(200, ETag='"autre-valeur"', **{"x-amz-checksum-sha256": checksum})

    def do_GET(self):
        target = urlsplit(self.path)
        query = parse_qs(target.query, keep_blank_values=True)
        path = unquote(target.path)
        with self.server.lock:
            self.server.calls.append(("GET", self.path))
            if self.server.redirect:
                self.answer(307, "TemporaryRedirect", Location="https://127.0.0.1:1/")
            elif f"Credential={READER['access_key_id']}/" not in self.headers.get("Authorization", ""):
                self.answer(403, "AccessDenied")
            elif "list-type" in query or "versions" in query:
                self.list_bucket(path.rstrip("/") + "/", query.get("prefix", [""])[0], "versions" in query)
            elif "versionId" in query:
                wanted = query["versionId"][0]
                for version, data, _ in self.server.versions.get(path, []):
                    if version == wanted:
                        self.answer(200, body=data, **{"x-amz-version-id": version})
                        break
                else:
                    self.answer(404, "NoSuchVersion")
            elif path in self.server.objects:
                self.answer(200, body=self.server.objects[path])
            else:
                self.answer(404, "NoSuchKey")

    def list_bucket(self, bucket, prefix, versions):
        result = XML.Element("ListVersionsResult" if versions else "ListBucketResult")
        XML.SubElement(result, "IsTruncated").text = "false"
        for path, current in sorted(self.server.objects.items()):
            if not path.startswith(bucket + prefix):
                continue
            key = path[len(bucket):]
            history = self.server.versions.get(path, [])
            entries = list(reversed(history)) if versions else [(None, current, history[-1][2] if history else None)]
            for index, (version, data, modified) in enumerate(entries):
                element = XML.SubElement(result, "Version" if versions else "Contents")
                XML.SubElement(element, "Key").text = key
                XML.SubElement(element, "Size").text = str(len(data))
                if modified:
                    XML.SubElement(element, "LastModified").text = modified
                if versions:
                    XML.SubElement(element, "VersionId").text = version
                    XML.SubElement(element, "IsLatest").text = "true" if index == 0 else "false"
        self.answer(200, body=XML.tostring(result, encoding="utf-8"), **{"Content-Type": "application/xml"})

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
