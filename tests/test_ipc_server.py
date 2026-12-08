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
                self.assertTrue(json.load(response)["ok"])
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
            self.assertEqual(commands, [("start_listening", {"x": 1})])
        finally:
            server.close()


if __name__ == "__main__":
    unittest.main()
