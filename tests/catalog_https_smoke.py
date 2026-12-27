"""Exercise the real HTTPS stack offline with a short-lived synthetic certificate."""
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import queue
import re
import socket
import ssl
import sys
import tempfile
import threading
import time
from unittest.mock import patch

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.sources.config import Site, preview
from app.sources.provider import Provider
from app.sources.search import Search
from app.sources.stream import prepare
from app.sources.transport import Cancellation, Cancelled, SourceError, Transport, _TimedSocket
from source_samples import make_samples

HOST = "media.example.invalid"


def contexts(root):
    key = ec.generate_private_key(ec.SECP256R1())
    now = datetime.now(timezone.utc)
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, HOST)])
    cert = (x509.CertificateBuilder()
            .subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(minutes=5))
            .not_valid_after(now + timedelta(hours=1))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(HOST)]), critical=False)
            .sign(key, hashes.SHA256()))
    pem = cert.public_bytes(serialization.Encoding.PEM)
    chain = root / "ephemeral.pem"
    chain.write_bytes(pem + key.private_bytes(serialization.Encoding.PEM,
                                             serialization.PrivateFormat.PKCS8,
                                             serialization.NoEncryption()))
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(str(chain))
    client = ssl.create_default_context(cadata=pem.decode("ascii"))
    client.sslsocket_class = _TimedSocket
    return server, client


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def handle(self):
        try:
            super().handle()
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, ssl.SSLEOFError):
            # Switching episodes cancels any in-flight requests for the previous one.
            pass

    def do_GET(self):
        target = self.path.partition("?")[0]
        self.server.visited.append((self.path, self.headers))
        if target == "/slow":
            self.server.slow.set()
            self.server.done.wait(4)
            return
        if target in ("/redirect", "/private"):
            self.send_response(302)
            self.send_header("Set-Cookie", "test=private")
            self.send_header("Location", "/config" if target == "/redirect" else "https://127.0.0.1/blocked")
            self.end_headers()
            return
        data = self.server.items[target.lstrip("/")]
        byte_range = self.headers.get("Range")
        if byte_range:
            match = re.fullmatch(r"bytes=(\d+)-(\d+)", byte_range)
            start, end = int(match[1]), min(int(match[2]), len(data) - 1)
            self.send_response(206)
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, len(data)))
            data = data[start:end + 1]
        else:
            self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def playback(root):
    """Take the entire client route with the local server as the only origin."""
    from catalog_smoke import (MainWindow, SourceDialog, ImportPreview, QDialog, QApplication,
                               mpv, config, null_player, wait)
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    with tempfile.TemporaryDirectory() as folder, patch.object(mpv.MPV, "__init__", null_player):
        config.CONFIG_PATH = str(Path(folder) / "config.json")
        window = MainWindow()
        window.show()
        window._switch_page(1)
        window._empty_catalog.click()
        catalog = window._catalog
        panel = catalog.panel
        dialog = SourceDialog(catalog.store, catalog.provider, window)
        dialog.sites_changed.connect(catalog._sites_changed)
        try:
            dialog.address.setText(root + "redirect")
            with patch.object(ImportPreview, "exec", return_value=QDialog.Accepted):
                dialog.fetch.click()
                wait(lambda: catalog.store.sites)
            saved = Path(config.CONFIG_PATH).read_bytes()
            dialog.address.setText(root + "private")
            dialog.fetch.click()
            wait(lambda: not dialog.jobs.token)
            assert saved == Path(config.CONFIG_PATH).read_bytes()
            dialog.reject()
            panel.keyword.setText("样片")
            panel.search.click()
            wait(lambda: panel.results.count() == 1)
            panel.results.setCurrentRow(0)
            for index in range(3):
                previous = window._media.gateway
                panel.episode.setCurrentIndex(index)
                panel.play.click()
                wait(lambda: catalog.playback.loaded and window._media.gateway is not previous)
                assert not catalog.playback.attempts.reason
                window._player.pause()
                window._player.seek(6)
                wait(lambda: abs(window._player.position - 6) < .3)
                assert not window._media.gateway.failed.is_set()
            assert b"$token" not in Path(config.CONFIG_PATH).read_bytes()
            print("PASS: subscription preview and rollback, Qt search, libmpv MP4/TS/fMP4 playback over TLS")
        finally:
            window.close()
            wait(lambda: window._shutdown_complete)


def exercise(server, tls):
    root = "https://%s:%d/" % (HOST, server.server_port)
    server.items["config"] = json.dumps({"sites": [{"api": root + "api?custom=1", "type": 1,
                                                   "key": "test", "name": "临时站点"}]}).encode()
    urls = ["sample.mp4?a=$token", "sample.m3u8", "fragmented.m3u8"]
    episodes = "#".join("%d$%s%s" % (i, root, name) for i, name in enumerate(urls, 1))
    server.items["api"] = json.dumps({"list": [{"vod_id": 1, "vod_name": "样片",
                                               "vod_play_url": episodes}]}).encode()
    transport = Transport()
    provider = Provider(transport)
    cancel = Cancellation()
    # The only test substitution is the DNS result and its local CA. The URL,
    # HTTP parsing, TLS handshake, SNI, timeout, cancellation and redirects are real.
    addresses = socket.getaddrinfo("127.0.0.1", server.server_port, type=socket.SOCK_STREAM)
    with patch("app.sources.transport._addresses", return_value=addresses), \
            patch("app.sources.transport._tls", return_value=tls):
        config = provider.subscription(root + "redirect", cancel)
        site, = preview(config).sites
        result, = provider.search(site, "样片", 1, cancel)
        one, two = result.lines[0].episodes[:2]
        mp4 = prepare(transport, one.url, 5, cancel)
        hls = prepare(transport, two.url, 5, cancel)
        assert mp4.size == len(server.items["sample.mp4"])
        assert b"".join(mp4.pieces(mp4.first, 123, mp4.size - 1, cancel)) == server.items["sample.mp4"][123:]
        assert hls.segment("part0.ts", cancel) == server.items["sample0.ts"]
        assert any(path == "/sample.mp4?a=$token" for path, _ in server.visited)
        assert all("Cookie" not in headers and "Authorization" not in headers for _, headers in server.visited)
        assert all(headers["Host"] == "%s:%d" % (HOST, server.server_port) for _, headers in server.visited)
        print("PASS: certificate-verified subscription redirect, search, MP4 ranges, HLS segments and no cookies")
        for url in (root + "private", root.replace(HOST, "wrong.invalid") + "config"):
            try:
                transport.get(url, 3, cancel, 500)
            except SourceError as exc:
                assert "https" not in str(exc) and HOST not in str(exc)
            else:
                raise AssertionError("Unsafe redirect or wrong certificate accepted")
        begin = time.monotonic()
        try:
            transport.get(root + "slow", .25, cancel, 10)
        except SourceError:
            assert time.monotonic() - begin < 1.5
        else:
            raise AssertionError("Time limit ignored")
        server.slow.clear()
        stopped = threading.Event()

        def operation():
            try:
                transport.get(root + "slow", 5, cancel, 10)
            except Cancelled:
                stopped.set()

        worker = threading.Thread(target=operation)
        worker.start()
        assert server.slow.wait(2)
        cancel.cancel()
        worker.join(1)
        assert stopped.is_set() and not worker.is_alive()
        print("PASS: invalid certificate, unsafe redirect, per-request deadline and cancellation during I/O")
        search = Search(provider)
        results = queue.Queue()
        stalled = [Site(str(i), "slow", root + "slow?index=%d" % i) for i in range(4)]
        try:
            search.start(stalled, "old", 1, results.put)
            end = time.monotonic() + 3
            while sum("index=" in path for path, _ in server.visited) < 4:
                assert time.monotonic() < end
                time.sleep(.01)
            search.start([site], "new", 1, results.put)
            latest = results.get(timeout=1.5)
            assert latest.item is site and not latest.error and latest.value[0].title == "样片"
            assert results.empty()
            print("PASS: cancelling four stalled HTTPS searches frees the pool for a new result")
        finally:
            search.close()
        server.done.set()
        if "--playback" in sys.argv:
            playback(root)
            assert any(path.endswith(".m4s") for path, _ in server.visited)
            assert all("Cookie" not in headers and "Authorization" not in headers for _, headers in server.visited)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder, ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as httpd:
        httpd.items = make_samples(folder)
        httpd.slow = threading.Event()
        httpd.done = threading.Event()
        httpd.visited = []
        server_context, client_context = contexts(Path(folder))
        httpd.socket = server_context.wrap_socket(httpd.socket, server_side=True)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            exercise(httpd, client_context)
        finally:
            httpd.done.set()
            httpd.shutdown()
            thread.join(2)
