# SPDX-License-Identifier: Apache-2.0
"""GVSoC thermal plugin for the 3D-ICE local power trace server."""

from contextlib import contextmanager
import json
import math
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import time

SCRIPTS = Path(__file__).resolve().parent
COUPLING = SCRIPTS / "co-simulation"


def hook_main():
    """Keep the executable protocol shared with the stand-alone workflow."""
    return runpy.run_path(str(COUPLING / "3dice_power_hook.py"))["main"]()


def _contract(target, settings, base):
    if "system_config" in settings:
        if "floorplan" in settings:
            raise ValueError("An explicit system_config already defines its floorplan")
        return json.loads((base / settings["system_config"]).read_text())

    if not hasattr(target, "get_power_inventory"):
        raise ValueError("Provide system_config for a target without a SoftHier architecture")
    arch, arch_file, power_models, domains = target.get_power_inventory()
    if getattr(arch, "dram3d_enable", False):
        raise ValueError("The GVSoC plugin currently supports single-die SoftHier only")

    # The standalone exporter imports sibling scripts by name. Keep that
    # search path local to its import when used inside the GVSoC launcher.
    saved_path = sys.path[:]
    try:
        from .providers.softhier import export_system_config as exporter
    finally:
        sys.path[:] = saved_path

    return exporter.build_contract(
        arch, Path(arch_file), default_power_w=0.0, domains=domains,
        power_profile=arch.power_profile, models=power_models,
        floorplan_rule=settings.get("floorplan", exporter.floorplans.DEFAULT_RULE),
    )


def _check_interval(interval_ps):
    # The local trace server parses the two 15-digit stack literals by
    # repeatedly multiplying both by ten, then divides two uint32_t values.
    # Binary rounding can overflow those integers even for short slots.
    # Detect that *before* launching a server that cannot finish a slot.
    seconds = interval_ps * 1e-12
    slot, step = (float(f"{v:.15g}") for v in (seconds, seconds / 10))
    while 0 < step <= slot < 2**32:
        if slot.is_integer() and step.is_integer():
            if slot == 10 * step:
                return
            break
        slot *= 10
        step *= 10
    raise ValueError(f"3D-ICE cannot represent {interval_ps} ps as ten steps safely. "
                     "Choose a supported --thermal-interval-ps such as 100000000.")


def _wait_ready(server, log, timeout):
    deadline = time.monotonic() + timeout
    with log.open(errors="replace") as stream:
        while server.poll() is None:
            if "Running local power trace mode." in stream.read():
                return
            if time.monotonic() >= deadline:
                raise TimeoutError(f"3D-ICE startup timed out, see {log}")
            time.sleep(0.02)
    raise RuntimeError(f"3D-ICE exited during startup, see {log}")


@contextmanager
def session(*, config, work_dir, interval_ps, target):
    """Generate fresh solver inputs and own one server for the duration of a run."""
    _check_interval(interval_ps)
    settings = json.loads(config.read_text())
    if not isinstance(settings, dict) or not isinstance(settings.get("server"), str):
        raise ValueError("3D-ICE configuration requires a server executable path")
    unknown = settings.keys() - {"server", "system_config", "floorplan", "target_cells", "timeout_seconds"}
    if unknown:
        raise ValueError(f"Unknown 3D-ICE options: {sorted(unknown)}")
    timeout = settings.get("timeout_seconds", 120)
    if type(timeout) not in (int, float) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout_seconds must be positive and finite")
    cells = settings.get("target_cells", 65536)
    if type(cells) is not int or cells <= 0:
        raise ValueError("target_cells must be a positive integer")
    server_bin = (config.parent / settings["server"]).resolve(strict=True)
    if not server_bin.is_file() or not os.access(server_bin, os.X_OK):
        raise ValueError(f"3D-ICE server is not executable: {server_bin}")
    hook = shutil.which("gvsoc-3dice-hook")
    if not hook:
        raise RuntimeError("The installed gvsoc-3dice-hook must be on PATH")

    contract = _contract(target, settings, config.parent)
    if contract.get("contract", {}).get("version") != 1:
        raise ValueError("The GVSoC plugin currently requires a single-die v1 system contract")
    run = Path(tempfile.mkdtemp(prefix="3dice-", dir=work_dir))
    system = run / "system.json"
    system.write_text(json.dumps(contract, indent=2, allow_nan=False) + "\n")
    trace = run / "power.txt"
    trace.touch()
    hook_config = run / "hook.json"
    subprocess.run([
        sys.executable, SCRIPTS / "geometry_generator" / "generate_3dice_inputs.py",
        "--system-config", system, "--geo", run / "geometry.json",
        "--floorplan", run / "floorplan_nopower.flp", "--stk", run / "ice.stk",
        "--power-interval-ps", str(interval_ps), "--target-top-die-cells", str(cells),
    ], cwd=run, check=True, timeout=timeout)
    subprocess.run([
        sys.executable, COUPLING / "generate_power_hook_config.py",
        "--output", hook_config, "--system-config", system,
        "--thermal-manifest", run / "thermal_manifest.json", "--power-trace", trace,
        "--temperature-history", run / "temperatures.csv", "--timeout-seconds", str(timeout),
    ], cwd=run, check=True, timeout=timeout)

    log = run / "server.log"
    with log.open("w") as output:
        server = subprocess.Popen([
            server_bin, "ice.stk", "--power-trace", trace, "--follow", "--until-minus-one",
        ], cwd=run, stdout=output, stderr=subprocess.STDOUT)
        try:
            _wait_ready(server, log, timeout)
            yield Path(hook).resolve(), hook_config
            # The final hook writes the trace sentinel, allowing normal exit.
            if server.wait(timeout=timeout):
                raise RuntimeError(f"3D-ICE failed, see {log}")
        finally:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()
