"""Exercise the real request and read path over a local socket pair, never the internet."""
from concurrent.futures import CancelledError
from http.client import HTTPSConnection
import socket
from threading import Event, Thread
import unittest
from unittest.mock import patch
from urllib.request import Request

from app.ai_http import RequestControl, open_api_request
from app.ai_search import search


class RequestCancellationTests(unittest.TestCase):
    def test_cancel_before_start_does_not_open_connection(self):
        control = RequestControl()
        control.cancel()
        with patch('app.ai_http.request.build_opener') as factory:
            with self.assertRaises(CancelledError):
                open_api_request(Request('https://example.invalid'), 2, control=control)
            factory.assert_not_called()

    def test_cancel_while_connecting_never_sends_body(self):
        control = RequestControl()
        client, server = socket.socketpair()
        with client, server:
            def connect(connection):
                control.cancel()
                connection.sock = client

            with patch.object(HTTPSConnection, 'connect', connect), patch('urllib.request.getproxies', return_value={}):
                with self.assertRaises(CancelledError):
                    open_api_request(Request('https://example.invalid', b'private'), 2, control=control)
            server.settimeout(1)
            self.assertEqual(server.recv(32), b'')

    def test_cancel_wakes_blocked_read_without_waiting_for_timeout(self):
        control = RequestControl()
        opened = Event()
        errors = []
        client, server = socket.socketpair()
        client.settimeout(10)
        with client, server:
            def connect(connection):
                connection.sock = client

            def read_reply():
                try:
                    with open_api_request(Request('https://example.invalid'), 10, control=control) as response:
                        opened.set()
                        response.read()
                except Exception as exc:
                    errors.append(exc)

            # Hold the connection open after only part of a response body.
            server.sendall(b'HTTP/1.1 200 OK\r\nContent-Length: 300\r\nConnection: close\r\n\r\nabc')
            with patch.object(HTTPSConnection, 'connect', connect), patch('urllib.request.getproxies', return_value={}):
                thread = Thread(target=read_reply, daemon=True)
                thread.start()
                try:
                    self.assertTrue(opened.wait(3), errors)
                    control.cancel()
                    thread.join(2)
                    self.assertFalse(thread.is_alive())
                    self.assertEqual(len(errors), 1)
                    self.assertIsInstance(errors[0], CancelledError)
                    control.cancel()
                finally:
                    server.close()
                    thread.join(2)

    def test_slow_chunked_body_survives_polling_intervals(self):
        client, server = socket.socketpair()
        client.settimeout(4)
        release = Event()

        def connect(connection):
            connection.sock = client

        def send_chunks():
            server.sendall(b'HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n3\r\nabc\r\n')
            if not release.wait(.55):
                server.sendall(b'3\r\ndef\r\n0\r\n\r\n')

        with client, server, patch.object(HTTPSConnection, 'connect', connect), \
                patch('urllib.request.getproxies', return_value={}):
            thread = Thread(target=send_chunks, daemon=True)
            thread.start()
            try:
                with open_api_request(Request('https://example.invalid'), 4, control=RequestControl()) as response:
                    self.assertEqual(response.read(), b'abcdef')
            finally:
                release.set()
                thread.join(2)

    def test_cancellable_path_still_refuses_redirects(self):
        from urllib.error import HTTPError
        client, server = socket.socketpair()
        client.settimeout(2)
        def connect(connection):
            connection.sock = client

        with client, server, patch.object(HTTPSConnection, 'connect', connect), \
                patch('urllib.request.getproxies', return_value={}):
            server.sendall(b'HTTP/1.1 302 Found\r\nLocation: https://other.invalid/\r\nContent-Length: 0\r\n\r\n')
            with self.assertRaises(HTTPError) as error:
                open_api_request(Request('https://example.invalid'), 2, control=RequestControl())
            self.assertEqual(error.exception.code, 302)
            error.exception.close()

    def test_cancel_between_search_phases_skips_generation(self):
        control = RequestControl()
        prefs = dict(endpoint='https://api.deepseek.com/chat/completions',
                     model='deepseek-flash', api_key='dummy')

        def retrieved(*args, **kwargs):
            self.assertIs(kwargs['control'], control)
            control.cancel()
            return {'results': [{'title': '片方资料', 'url': 'https://example.org', 'snippet': '公开资料'}]}

        with patch('app.ai_search._post', side_effect=retrieved) as post:
            with self.assertRaises(CancelledError):
                search('影片时长', prefs, control=control)
            post.assert_called_once()
