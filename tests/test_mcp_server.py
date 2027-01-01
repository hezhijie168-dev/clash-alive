import base64
import json
import os
import socket
import subprocess
import sys
import threading
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import mcp_server


class HandleTest(unittest.TestCase):
    def test_initialize_and_tools_list(self):
        resp = mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                  "params": {"protocolVersion": "2024-11-05"}})
        self.assertEqual(resp["result"]["serverInfo"]["name"], "clash-alive")
        resp = mcp_server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        names = [t["name"] for t in resp["result"]["tools"]]
        self.assertEqual(names, ["probe_subscription", "parse_subscription"])
        self.assertIsNone(mcp_server.handle(
            {"jsonrpc": "2.0", "method": "notifications/initialized"}))

    def test_tools_declare_annotations(self):
        resp = mcp_server.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})
        tools = {t["name"]: t for t in resp["result"]["tools"]}
        probe = tools["probe_subscription"]["annotations"]
        self.assertEqual(probe["title"], "Probe subscription nodes")
        self.assertTrue(probe["readOnlyHint"])
        self.assertFalse(probe["destructiveHint"])
        # Latency/aliveness vary between runs; probing reaches external servers.
        self.assertFalse(probe["idempotentHint"])
        self.assertTrue(probe["openWorldHint"])
        parse = tools["parse_subscription"]["annotations"]
        self.assertEqual(parse["title"], "Parse subscription")
        self.assertTrue(parse["readOnlyHint"])
        self.assertFalse(parse["destructiveHint"])
        self.assertTrue(parse["idempotentHint"])
        # input_url fetches an external subscription URL.
        self.assertTrue(parse["openWorldHint"])

    def test_probe_tool_alive_and_dead(self):
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        port = srv.getsockname()[1]
        threading.Thread(target=lambda: srv.accept(), daemon=True).start()
        cred = base64.b64encode(b"aes-128-gcm:secret").decode()
        text = (f"ss://{cred}@127.0.0.1:{port}#local-alive\n"
                f"ss://{cred}@127.0.0.1:1#local-dead\n")
        out = mcp_server.call_tool("probe_subscription",
                                   {"input_text": text, "timeout": 2})
        srv.close()
        self.assertIn("1/2 alive", out)
        self.assertIn("local-alive", out)
        self.assertIn("proxies:", out)

    def test_stdio_roundtrip(self):
        root = os.path.join(os.path.dirname(__file__), "..")
        proc = subprocess.run(
            [sys.executable, os.path.join(root, "mcp_server.py")],
            input="\n".join(json.dumps(m) for m in [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            ]) + "\n",
            capture_output=True, text=True, timeout=20)
        lines = [json.loads(l) for l in proc.stdout.splitlines() if l.strip()]
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[1]["result"]["tools"][0]["name"], "probe_subscription")


if __name__ == "__main__":
    unittest.main()
