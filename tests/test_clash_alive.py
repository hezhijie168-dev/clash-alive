import base64
import contextlib
import io
import json
import os
import socket
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import clash_alive as ca


class ParseTest(unittest.TestCase):
    def test_clash_block_yaml(self):
        text = """
proxies:
  - name: "HK-01"
    type: vless
    server: hk.example.com
    port: 443
    uuid: 11111111-2222-3333-4444-555555555555
    tls: true
  - name: JP-01
    type: ss
    server: 203.0.113.8
    port: 8388
    cipher: aes-128-gcm
    password: secret
proxy-groups:
  - name: PROXY
"""
        nodes = ca.parse_input(text)
        self.assertEqual(len(nodes), 2)
        self.assertEqual(nodes[0].name, "HK-01")
        self.assertEqual(nodes[0].port, 443)
        self.assertEqual(nodes[1].type, "ss")

    def test_clash_flow_yaml(self):
        text = "proxies:\n  - {name: A, type: trojan, server: a.example.com, port: 443, password: pw}\n"
        nodes = ca.parse_input(text)
        self.assertEqual(len(nodes), 1)
        self.assertEqual(nodes[0].server, "a.example.com")

    def test_share_links(self):
        links = "\n".join([
            "vless://11111111-2222-3333-4444-555555555555@hk.example.com:443?security=tls&sni=hk.example.com#HK-vless",
            "trojan://pw@jp.example.com:443#JP-trojan",
            "ss://" + base64.b64encode(b"aes-128-gcm:secret").decode() + "@203.0.113.8:8388#SS-01",
            "hysteria2://pw@kr.example.com:443#KR-hy2",
        ])
        nodes = ca.parse_input(links)
        self.assertEqual([n.type for n in nodes], ["vless", "trojan", "ss", "hysteria2"])
        self.assertEqual(nodes[0].raw["sni"], "hk.example.com")

    def test_vmess_and_base64_subscription(self):
        vmess = "vmess://" + base64.b64encode(json.dumps(
            {"ps": "VM-01", "add": "vm.example.com", "port": "443", "id": "uuid-1", "aid": "0"}
        ).encode()).decode()
        sub = base64.b64encode((vmess + "\ntrojan://pw@t.example.com:443#T-01\n").encode()).decode()
        nodes = ca.parse_input(sub)
        self.assertEqual([n.name for n in nodes], ["VM-01", "T-01"])


class DedupeTest(unittest.TestCase):
    def test_duplicates_dropped_and_names_uniqued(self):
        links = "\n".join([
            "trojan://pw@a.example.com:443#HK",
            "trojan://pw@a.example.com:443#HK-copy",
            "trojan://pw@b.example.com:443#HK",
            "vless://11111111-2222-3333-4444-555555555555@a.example.com:443#HK",
        ])
        nodes = ca.parse_input(links)
        self.assertEqual([(n.type, n.server) for n in nodes],
                         [("trojan", "a.example.com"), ("trojan", "b.example.com"),
                          ("vless", "a.example.com")])
        self.assertEqual([n.name for n in nodes], ["HK", "HK-2", "HK-3"])
        self.assertEqual(nodes[1].raw["name"], "HK-2")


class ProbeTest(unittest.TestCase):
    def test_alive_and_dead(self):
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        port = srv.getsockname()[1]
        threading.Thread(target=lambda: srv.accept(), daemon=True).start()
        alive = ca.probe(ca.Node("local", "ss", "127.0.0.1", port), 2, False)
        dead = ca.probe(ca.Node("dead", "ss", "127.0.0.1", 1), 2, False)
        srv.close()
        self.assertTrue(alive.alive)
        self.assertIsNotNone(alive.latency_ms)
        self.assertFalse(dead.alive)

    def test_output_yaml_roundtrip(self):
        node = ca.Node("HK-01", "vless", "hk.example.com", 443,
                       {"name": "HK-01", "type": "vless", "server": "hk.example.com",
                        "port": 443, "uuid": "u-1", "tls": True})
        node.alive, node.latency_ms = True, 12.3
        out = ca.to_clash_yaml([node])
        again = ca.parse_input(out)
        self.assertEqual(len(again), 1)
        self.assertEqual(again[0].name, "HK-01")
        self.assertIn("12.3", ca.to_markdown([node]))


class FilterTest(unittest.TestCase):
    def setUp(self):
        self.nodes = [ca.Node(name, "vless", "s.example.com", 443)
                      for name in ("HK-01", "jp-02", "剩余流量 100GB", "到期时间")]

    def test_exclude_info_nodes(self):
        kept = ca.filter_nodes(self.nodes, exclude="剩余|到期")
        self.assertEqual([n.name for n in kept], ["HK-01", "jp-02"])

    def test_include_case_insensitive_and_combined(self):
        kept = ca.filter_nodes(self.nodes, include="hk|jp")
        self.assertEqual([n.name for n in kept], ["HK-01", "jp-02"])
        kept = ca.filter_nodes(self.nodes, include="-0", exclude="jp")
        self.assertEqual([n.name for n in kept], ["HK-01"])

    def test_no_filters_keeps_all_and_bad_regex_raises(self):
        self.assertEqual(len(ca.filter_nodes(self.nodes)), 4)
        with self.assertRaises(Exception):
            ca.filter_nodes(self.nodes, exclude="[unclosed")


class SelectAliveTest(unittest.TestCase):
    def setUp(self):
        def node(name, latency):
            n = ca.Node(name, "vless", "s.example.com", 443)
            n.alive, n.latency_ms = latency is not None, latency
            return n
        self.nodes = [node("slow", 900.0), node("fast", 80.0),
                      node("mid", 300.0), node("dead", None)]

    def test_sorted_and_capped(self):
        self.assertEqual([n.name for n in ca.select_alive(self.nodes)],
                         ["fast", "mid", "slow"])
        self.assertEqual(
            [n.name for n in ca.select_alive(self.nodes, max_latency_ms=300)],
            ["fast", "mid"])
        self.assertEqual(
            [n.name for n in ca.select_alive(self.nodes, limit=2)],
            ["fast", "mid"])
        self.assertEqual(
            [n.name for n in ca.select_alive(self.nodes, 1000, 1)], ["fast"])

    def test_invalid_caps_raise(self):
        with self.assertRaises(ValueError):
            ca.select_alive(self.nodes, max_latency_ms=0)
        with self.assertRaises(ValueError):
            ca.select_alive(self.nodes, limit=0)


class StdinInputTest(unittest.TestCase):
    def test_load_input_dash_reads_stdin(self):
        text = "trojan://pw@a.example.com:443#HK\n"
        self.assertEqual(ca.load_input("-", stdin=io.StringIO(text)), text)

    def test_cli_dash_probes_piped_nodes(self):
        # 127.0.0.1:1 refuses instantly: exit 1 (all dead), output still written
        old_stdin = sys.stdin
        sys.stdin = io.StringIO("trojan://pw@127.0.0.1:1#dead\n")
        try:
            with tempfile.TemporaryDirectory() as tmp:
                out = os.path.join(tmp, "alive.yaml")
                code = ca.main(["-", "-o", out, "--timeout", "1"])
                self.assertEqual(code, 1)
                with open(out, encoding="utf-8") as fh:
                    self.assertIn("proxies:", fh.read())
        finally:
            sys.stdin = old_stdin


class StdoutOutputTest(unittest.TestCase):
    def test_out_dash_writes_yaml_to_stdout(self):
        buf = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "links.txt")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write("trojan://pw@127.0.0.1:1#dead\n")
            old_cwd = os.getcwd()
            os.chdir(tmp)
            try:
                with contextlib.redirect_stdout(buf):
                    code = ca.main([src, "-o", "-", "--timeout", "1"])
            finally:
                os.chdir(old_cwd)
            # no literal file named "-" may be created
            self.assertFalse(os.path.exists(os.path.join(tmp, "-")))
        self.assertEqual(code, 1)  # all dead, YAML still emitted
        self.assertIn("proxies:", buf.getvalue())

    def test_conflicting_stdout_outputs_rejected(self):
        # -o - plus --json would interleave YAML and JSON on stdout
        self.assertEqual(ca.main(["-", "-o", "-", "--json"]), 2)
        self.assertEqual(ca.main(["-", "--report", "-", "--json"]), 2)


if __name__ == "__main__":
    unittest.main()
