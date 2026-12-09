import json
import threading
import unittest
from urllib.request import Request, urlopen

from teleprompter_app.bridge import TeleprompterIpcServer


class IpcServerTests(unittest.TestCase):
    def test_health_state_and_command(self):
        commands = []
        server = TeleprompterIpcServer(
            snapshot=lambda: {"status": "ready"},
            command=lambda name, args: commands.append((name, args)),
            port=0,
        )
        server.start()
        try:
            base = f"http://127.0.0.1:{server.address[1]}"
            with urlopen(base + "/health") as response:
                health = json.load(response)
                self.assertTrue(health["ok"])
                self.assertEqual(health["protocol"], 1)
            with urlopen(base + "/state") as response:
                self.assertEqual(json.load(response), {"status": "ready"})
            request = Request(
                base + "/command",
                data=json.dumps({"name": "start_listening", "args": {"x": 1}}).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(request) as response:
                self.assertEqual(response.status, 202)
                accepted = json.load(response)
                self.assertTrue(accepted["accepted"])
                self.assertTrue(accepted["request_id"])
                self.assertEqual(accepted["protocol"], 1)
            load_request = Request(
                base + "/command",
                data=json.dumps({
                    "name": "load_script",
                    "args": {"path": "C:/scripts/demo.md", "input_mode": "markdown"},
                }).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(load_request) as response:
                self.assertEqual(response.status, 202)
            self.assertEqual(commands, [
                ("start_listening", {"x": 1}),
                ("load_script", {"path": "C:/scripts/demo.md", "input_mode": "markdown"}),
            ])

            invalid = Request(
                base + "/command",
                data=json.dumps({"args": {}}).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(Exception):
                urlopen(invalid)
        finally:
            server.close()


if __name__ == "__main__":
    unittest.main()
