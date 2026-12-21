"""DNS rebinding: the token and the Origin==Host check do not stop a page whose
own domain was turned to this server's address.

evil.example's page re-points evil.example at 192.168.1.200. The browser
counts this server as evil.example -- the same origin -- so that page could
read GET /api/token and POST /api/library/delete with Origin
http://evil.example and Host evil.example: the Origin matched the Host and
the token was right, so library folders were deleted. Such a request always
names the attacker's domain in Host; an IP address, a LAN name or a name in
WEBUI_ALLOWED_HOSTS is the only Host a real visit uses."""

import json
import logging
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import webui  # noqa: E402
from tests.test_webui import _Server  # noqa: E402


class HostAllowed(unittest.TestCase):
    def test_lan_addresses_and_names_pass(self):
        for h in ("192.168.1.200:8830", "192.168.1.200", "[fd00::5]:8830",
                  "127.0.0.1:8830", "park:8830", "localhost:8830",
                  "park.local", "park.lan:8830", "park.home.arpa",
                  "park.tail1234.ts.net", "PARK.LOCAL.", "", None):
            self.assertTrue(webui._host_allowed(h), h)

    def test_public_names_are_refused(self):
        for h in ("evil.example:8830", "evil.example", "a.b.attacker.com",
                  "192.168.1.200.nip.io:8830", "[bad"):
            self.assertFalse(webui._host_allowed(h), h)

    def test_allowlist_names_pass(self):
        self.assertTrue(webui._host_allowed(
            "cue.example.com:443", [" cue.example.com ", ""]))
        self.assertFalse(webui._host_allowed(
            "evil.example", ["cue.example.com"]))


class RebindingRequests(unittest.TestCase):
    def setUp(self):
        self.s = _Server()
        self.addCleanup(self.s.close)
        lg = logging.getLogger("webui")
        self.addCleanup(lg.setLevel, lg.level)
        lg.setLevel(logging.CRITICAL)

    def test_the_token_is_not_served_to_a_rebound_name(self):
        for path in ("/api/token", "/", "/index.html", "/api/log",
                     "/api/library/ls?path=", "/api/held"):
            status, hdrs, body = self.s.request(
                "GET", path, headers={"Host": "evil.example:8830"})
            self.assertEqual(status, 403, path)
            self.assertEqual(hdrs.get("X-CUE-Refused"), "host")
            self.assertNotIn(b"CUE_TOKEN='", body)

    def test_a_rebound_post_deletes_nothing_even_with_the_token(self):
        tok = self.s.page_token()
        self.assertTrue(tok)
        status, hdrs, _b = self.s.request(
            "POST", "/api/library/delete",
            body=json.dumps({"paths": ["Some Artist"]}),
            headers={"Host": "evil.example:8830",
                     "Origin": "http://evil.example:8830",
                     "Content-Type": "application/json", "X-CUE-Token": tok})
        self.assertEqual((status, hdrs.get("X-CUE-Refused")), (403, "host"))
        self.assertEqual(self.s.actions.library_tree.deleted, [])

    def test_a_lan_name_still_works(self):
        tok = self.s.page_token()
        status, _h, body = self.s.request(
            "POST", "/api/library/delete",
            body=json.dumps({"paths": ["Some Artist"]}),
            headers={"Host": "park:8830", "Origin": "http://park:8830",
                     "Content-Type": "application/json", "X-CUE-Token": tok})
        self.assertEqual(status, 200, body)
        self.assertEqual(self.s.actions.library_tree.deleted, ["Some Artist"])

    def test_the_allowlist_env_admits_a_proxy_name(self):
        with mock.patch.dict(os.environ,
                             {"WEBUI_ALLOWED_HOSTS": "cue.example.com"}):
            s = _Server()
        self.addCleanup(s.close)
        status, _h, body = s.request(
            "GET", "/api/token", headers={"Host": "cue.example.com"})
        self.assertEqual(status, 200, body)
        status, _h, _b = s.request(
            "GET", "/api/token", headers={"Host": "evil.example"})
        self.assertEqual(status, 403)

    def test_one_warning_per_refused_name(self):
        lg = logging.getLogger("webui")
        lg.setLevel(logging.WARNING)
        with self.assertLogs("webui", "WARNING") as cm:
            for _ in range(3):
                self.s.request("GET", "/api/token",
                               headers={"Host": "evil.example"})
        self.assertEqual(sum("DNS rebinding guard" in ln for ln in cm.output),
                         1, cm.output)


if __name__ == "__main__":
    unittest.main()
