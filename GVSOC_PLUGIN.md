# Run 3D-ICE as a GVSoC thermal plugin

Use this integration with a GVSoC checkout that supports ``gvsoc.thermal``
entry points and the external ``ThermalModel`` backend. It uses the existing
executable power hook and the local file-trace server. The research scripts
in ``Interface_scripts/co-simulation`` remain available independently.

## Install once

In this repository, initialize the solver submodule and follow the
[3D-ICE build instructions](README.md#-build-3d-ice). Use the pinned server
with ``--power-trace``, ``--follow`` and ``--until-minus-one`` support. A server
with only the socket interface cannot run this plugin.

Activate the Python environment that runs GVSoC, then install the adapter.

```bash
git submodule update --init 3D-ICE
# Build the server as described in the README.
python -m pip install .
command -v gvsoc-3dice-hook
```

The wheel supplies the ``3dice`` entry point, executable hook, stack
generator, floorplan rules and contract utilities. It does not include
the server, SDK, compiler or any GVSoC sources.

## Configure the solver

Save the following example as ``thermal.json`` in this repository. All input
paths are relative to that file unless absolute.

```json
{
  "server": "3D-ICE/bin/3D-ICE-Server",
  "floorplan": "redmule_strip",
  "target_cells": 1024,
  "timeout_seconds": 120
}
```

| Key | Meaning |
| --- | --- |
| ``server`` | Required path to the local trace server executable. |
| ``floorplan`` | Automatic SoftHier placement uses ``redmule_strip`` by default or ``square_bands``. |
| ``system_config`` | Path to an existing single-die v1 system contract. Omit ``floorplan`` when providing this. It can describe another GVSoC target with one thermal component. |
| ``target_cells`` | Positive target mesh cell count. The default is 65536. The example uses a coarse mesh for a small smoke test. |
| ``timeout_seconds`` | Host-time limit for generation, startup, a temperature row and shutdown. Default 120 seconds. |

## Run a SoftHier workload

Use the same architecture file when building and running. The example
assumes the SoftHier SDK test architecture with no edge HBM and an ELF
built for that architecture. Set ``SDK``, ``GVSOC`` and ``ELF`` to absolute
paths. Run from the plugin repository after saving ``thermal.json``.

```bash
CONFIG="$PWD/thermal.json"
export SOFTHIER_ARCH_FILE="$SDK/examples/SoftHier/config/arch_test.py"
TARGET=pulp.chips.soft_hier_old.flex_cluster:power_profile=temperature_aware
cd "$GVSOC"
source sourceme.sh
make build TARGETS="$TARGET"

gvsoc --target="$TARGET" --binary="$ELF" --work-dir=work/off run
gvsoc --target="$TARGET" --binary="$ELF" --work-dir=work/on \
    --thermal=3dice --thermal-config="$CONFIG" --thermal-interval-ps=5000000 run
```

Omitting ``--thermal`` and choosing ``--thermal=off`` both leave the plugin
inactive. Standalone ``--power`` reports work independently. Use
``:power_profile=constant`` to keep leakage fixed at its reference value
while temperatures evolve. Each profile is compiled into a platform tree.
Build both target strings in one ``TARGETS`` list if both profiles are needed.
Changing the architecture requires a matching rebuild.

The automatic mapping supports the fast cores in the single-die
``soft_hier_old`` hierarchy. It consumes the board's resolved inventory and
power parameters. The target separates scalar and Spatz energy, and
includes memories, RedMulE, DMA, transpose, mesh routers and interfaces.
HBM and PHY power are outside this model. Stacked DRAM requires the
separate research workflow. The power estimates are intended for comparisons.

## Timing and outputs

A positive interval in picoseconds defines one solver slot. The default
is 100000000 ps. The plugin uses ten transient steps per slot. Some
decimal slot lengths overflow the pinned parser's 32-bit integer
conversion. The adapter rejects those settings before starting the
server. Use a representable period such as 5000000 ps.

The hook exchanges watts and degrees Celsius. The adapter converts
3D-ICE Kelvin results, verifies the floorplan order and returns one
temperature per domain. The first window uses 26.85 °C for the automatic
mapping. A partial final window uses the actual elapsed GVSoC time for
averaging and advances 3D-ICE by one full slot. An empty final window
only terminates the server. Compare simulated time and solver time
separately.

Use a different ``--work-dir`` for each concurrent run. Its
``power_hook_trace.jsonl`` records every request. The fresh ``3dice-*``
subdirectory contains ``system.json``, ``geometry.json``, the floorplan,
``ice.stk``, ``thermal_manifest.json``, ``hook.json``, ``power.txt``,
``temperatures.csv``, ``output_top_die_flp_avg.txt`` and ``server.log``.
The final row of ``power.txt`` contains only minus ones. The launcher waits
up to 180 host seconds per hook by default. Increase ``--power-hook-timeout``
if the adapter's row timeout is longer.

## Test the installation

Run these commands from this repository after installing the plugin.

```bash
export GVSOC_3DICE_SERVER="$PWD/3D-ICE/bin/3D-ICE-Server"
python -m unittest discover -s Interface_scripts/tests -p test_gvsoc_plugin.py
```

Without ``GVSOC_3DICE_SERVER`` the lifecycle tests use a local test process
and skip the installed solver exchange.
