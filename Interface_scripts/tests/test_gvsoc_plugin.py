# SPDX-License-Identifier: Apache-2.0
"""Plugin lifecycle tests, including an optional installed solver test."""

from importlib.metadata import entry_points
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from plugin import _check_interval, session
from test_interfaces import fixture_contract


class PluginTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        (self.work / "system.json").write_text(json.dumps(fixture_contract()))
        self.config = self.work / "plugin.json"
        self.server = self.work / "mock server"
        self.server.write_text("""#!/usr/bin/env python3
import os, time
from pathlib import Path
Path('pid').write_text(str(os.getpid()))
print('Running local power trace mode.', flush=True)
time.sleep(20)
""")
        self.server.chmod(0o755)
        self.configure(self.server.name)

    def configure(self, server):
        self.config.write_text(json.dumps({
            "server": server, "system_config": "system.json",
            "target_cells": 256, "timeout_seconds": 10,
        }))

    def launch(self, factory=session):
        return factory(config=self.config, work_dir=self.work, interval_ps=1_000_000,
                       target=object())

    def test_interval(self):
        for period in [1_000_000, 3_906_250, 100_000_000]:
            _check_interval(period)
        with self.assertRaisesRegex(ValueError, "ten steps"):
            _check_interval(5_000_500)

    def test_session_isolation_and_cleanup(self):
        runs = set()
        with patch("plugin.shutil.which", return_value=sys.executable):
            for _ in range(2):
                with self.assertRaisesRegex(RuntimeError, "interrupted"):
                    with self.launch() as (_, config):
                        runs.add(config.parent)
                        pid = int((config.parent / "pid").read_text())
                        self.assertTrue((config.parent / "thermal_manifest.json").is_file())
                        raise RuntimeError("interrupted")
                with self.assertRaises(ProcessLookupError):
                    os.kill(pid, 0)
        self.assertEqual(len(runs), 2)

    def test_early_exit(self):
        self.server.write_text("#!/usr/bin/env python3\nraise SystemExit(2)\n")
        with patch("plugin.shutil.which", return_value=sys.executable):
            with self.assertRaisesRegex(RuntimeError, "server.log"), self.launch():
                self.fail()

    @unittest.skipUnless(os.environ.get("GVSOC_3DICE_SERVER"), "set GVSOC_3DICE_SERVER for the real solver")
    def test_installed_plugin(self):
        self.configure(str(Path(os.environ["GVSOC_3DICE_SERVER"]).resolve()))
        (entry,) = entry_points(group="gvsoc.thermal", name="3dice")
        with self.launch(entry.load()) as (hook, config):
            request = self.work / "in.json"
            response = self.work / "out.json"
            for phase, start, end in [("init", 0, 0), ("update", 0, 1_000_000),
                                      ("final", 1_000_000, 1_000_000)]:
                samples = []
                if end > start:
                    for item in fixture_contract()["thermal_feedback"]["components"]:
                        samples.append(dict(path=item["path"], scope="subtree", dynamic_w=0.01,
                                            leakage_w=0.001, total_w=0.011, temperature_c=26.85))
                request.write_text(json.dumps(dict(
                    protocol=dict(name="gvsoc-power-hook", version=1), phase=phase,
                    temperature_unit="celsius", window=dict(start_ps=start, end_ps=end),
                    components=samples, config_file=str(config))))
                subprocess.run([hook, "--config", config, "--phase", phase, "--request", request,
                                "--response", response], cwd=self.work, timeout=15, check=True)
                reply = json.loads(response.read_text())
                self.assertEqual(reply["phase"], phase)
                self.assertEqual(len(reply["temperatures"]), 0 if phase == "final" else 2)
        rows = (config.parent / "power.txt").read_text().splitlines()
        self.assertEqual(len(rows), 2)
        self.assertEqual(list(map(float, rows[-1].split())), [-1.0] * 3)


if __name__ == "__main__":
    unittest.main()
