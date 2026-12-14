# 🧊 SoftHier-3D-ICE

SoftHier-3D-ICE couples a simulator power provider to a local 3D-ICE thermal
workflow. SoftHier is the default provider, while geometry generation and the
3D-ICE hook consume a simulator-neutral JSON contract.

For a GVSoC installation with optional thermal simulation, see
[Run 3D-ICE as a GVSoC plugin](GVSOC_PLUGIN.md). The plugin uses a separate
Python installation step and keeps solver dependencies outside GVSoC.

Unless noted otherwise, run commands from the repository root.

## OS Requirements

The supported setup is a 64-bit Linux host with Bash, GNU Make, a C/C++
compiler with C++17 support, OpenBLAS, and Python 3.12. The automatic
native-dependency bootstrap currently downloads an x86-64 CMake binary. On
another CPU architecture, install CMake 3.25 or newer and pass its executable
with `SOFTHIER_DRAMSYS_CMAKE=/path/to/cmake`.

On Debian or Ubuntu, install the host packages with:

```bash
sudo apt-get update
sudo apt-get install -y \
  build-essential cmake bison flex libopenblas-dev csh unzip \
  git curl wget ca-certificates pkg-config ripgrep \
  python3 python3-pip python3-venv \
  libsndfile1-dev libsdl2-dev libsdl2-ttf-dev \
  rsync autoconf automake texinfo libtool
```

Install a Conda distribution if `conda --version` is not available; the
[official Conda Linux installation guide](https://docs.conda.io/projects/conda/en/latest/user-guide/install/linux.html)
describes the available installers. The default SoftHier provider expects an
existing environment named `py312`. It activates that environment for provider
commands, but it does not create the environment or install its Python
packages.

Initialize the requirement-bearing submodules, create the environment, and
install the required Python packages:

```bash
git submodule update --init --recursive

conda create -y -n py312 python=3.12 pip
conda activate py312

python -m pip install --upgrade pip setuptools wheel
python -m pip install \
  -r SoftHier/requirements.txt \
  -r SoftHier/core/requirements.txt \
  -r SoftHier/gapy/requirements.txt \
  -r SoftHier/gvrun/requirements.txt \
  -r 3D-ICE/requirements.txt

python --version
python -m pip check
```

Keep `py312` active while running the root `make` commands because the generic
geometry and co-simulation scripts use the active `python3`. To use a
differently named Python 3.12 environment, activate it and export its name:

```bash
conda activate my-softhier-env
export SOFTHIER_CONDA_ENV=my-softhier-env
```

The bootstrap also needs outbound HTTPS access for native dependencies and
GitHub SSH access for the default SoftHier SDK URL.

## Recommended Co-Simulation Flow

For the current root-level SoftHier + 3D-ICE coupled flow, start with:

```bash
make bootstrap
make coupled-run RUN_NAME=default_app
```

For one-command first setup and run:

```bash
make co-simulation RUN_NAME=default_app
```

Select the SoftHier component leakage model with
`SOFTHIER_POWER_PROFILE=constant|temperature_aware`. For example:

```bash
make co-simulation RUN_NAME=temperature_aware \
  SOFTHIER_POWER_PROFILE=temperature_aware
```

The controlled two-run leakage/temperature study, academic report generator,
and slide-ready figure pipeline are documented in
[`experiments/leakage_temperature/`](experiments/leakage_temperature/README.md).

The expanded scalar-core, Spatz, iDMA and NoC models, implementation-kernel
experiments, updated floorplan, and reused thermal animations are documented in
[`experiments/component_power/`](experiments/component_power/README.md).
Generated reports, figures and CSVs under `experiments/component_power/results/`
are local-only and excluded from Git. Use the experiment guide to generate
the four implementation-kernel profile pairs with `square_bands`. Optional
power-estimate sensitivity studies are described in the
[experiment reference](experiments/component_power/REFERENCE.md).

The [LLM decode experiment](experiments/llm_decode/README.md) runs the SDK's
`gpt-oss-120b` decoder layer with untimed ELF preload, configurable
`--llm_model` and `--decode_batch`, a default 20 µs thermal interval, paired
leakage profiles, numerical validation, and thermal GIFs.

Select cluster placement independently with
`SOFTHIER_FLOORPLAN=redmule_strip|square_bands` (default: `redmule_strip`).
The [floorplan-rule directory](Interface_scripts/providers/softhier/floorplans/README.md)
documents the original layout and the new square, three-band layout.

See [co-simulation.md](co-simulation.md) for the detailed tutorial, run directory layout,
alternate config/app examples, and cleanup targets.
See [Interface_scripts/README.md](Interface_scripts/README.md) for the provider
API and instructions for changing or replacing the SoftHier submodule.

## Continuous Integration

The GitHub Actions workflow in
[`.github/workflows/ubuntu-ci.yml`](.github/workflows/ubuntu-ci.yml) runs on an
Ubuntu 24.04 hosted runner for pushes, pull requests, and manual dispatches. It
installs the documented host and Python requirements, tests the neutral
interfaces, bootstraps both simulators, and runs the normal coupled simulation.

The coupled job intentionally leaves the simulation controls at their
repository defaults:

- architecture: `arch_NoC1024.py`;
- application: the provider default `soft_hier_sdk/runtime/app_example`, which
  executes a one-cluster RedMule GEMM;
- power interval: `100000000` ps;
- target top-die discretization: `65536` thermal cells.

There is no reduced CI-only architecture, workload, coupling interval, or
thermal mesh. The job also verifies successful simulator and 3D-ICE exits and
the `init`, periodic `update`, and final power-hook exchanges. Its summary,
manifest, logs, traces, generated coupling inputs, and floorplan-average
temperature output are retained as workflow artifacts.

## 🚀 Setup

After installing the OS and Python requirements above, initialize and build
the complete SoftHier and 3D-ICE environment:

```bash
conda activate py312
make bootstrap
```


## 🧩 Generate 3D-ICE Inputs

For run-local generated files, use the root target:

```bash
make ice-inputs RUN_NAME=default_app POWER_INTERVAL_PS=100000000
```

This writes timestamped files under:

```text
runs/default_app/<timestamp>/generated/
  system_config.json
  geo.json
  3dice/
    floorplan_nopower.flp
    ice.stk
```

The selected provider first exports `system_config.json`. The generic geometry,
floorplan, and stack generators consume that file; they do not import SoftHier
or call SoftHier's `ice_prepare` target.

Equivalent direct command:

```bash
SYSTEM_CONFIG_FILE=$PWD/runs/manual/generated/system_config.json \
  Interface_scripts/providers/softhier/provider.sh export-system

python Interface_scripts/geometry_generator/generate_3dice_inputs.py \
  --system-config runs/manual/generated/system_config.json \
  --geo runs/manual/generated/geo.json \
  --floorplan runs/manual/generated/3dice/floorplan_nopower.flp \
  --stk runs/manual/generated/3dice/ice.stk \
  --power-interval-ps 100000000
```

The stack slot duration is generated from `POWER_INTERVAL_PS * 1e-12` by default,
so one provider power row corresponds to one 3D-ICE thermal slot. The transient
solver step defaults to one tenth of that slot.

The default thermal stack has 11 layers, ordered top to bottom:

| Layer | Material | Thickness |
| --- | --- | --- |
| `HEATSINK` | Copper | 50 µm |
| `TIM_1`–`TIM_4` | TIM | 4 × 7.5 µm |
| `TOP_DIE` | Active silicon | 50 µm |
| `BUMP` | Anisotropic bump material | 50 µm |
| `PCB_1`–`PCB_4` | Silicon | 4 × 250 µm |

The total thickness is 1,180 µm. All layers cover the same length
and width derived from the generated die floorplan; the thicknesses stay fixed.
The layer sequence, thicknesses, and material properties match the prepared
B1/B8 thermal replay recordings: the four layers named PCB use silicon
properties. The bump material has conductivity `(5.5, 5.5, 113) W/(m·K)` along
the x, y, and z axes.
`TOP_DIE` is the only powered die and remains the temperature-feedback target,
even though it now sits inside the stack. The other ten layers are passive
and require no additional floorplan files or power-trace columns.

The top copper surface uses a heat-transfer coefficient of `1.5e-8 W/(µm²·K)`
(**15,000 W/(m²·K)**), matching the prepared B1/B8 replay recordings.
Its ambient temperature and the initial stack temperature come from the
existing initial-temperature setting (300 K by default).
These defaults are embedded in the generator and apply to newly generated
inputs; existing experiment files are not rewritten.
New `llm_decode` runs use this stack. Replay inherits the physical stack and
cooling coefficient archived by `capture` or `record`, so recordings made from
new source runs use these defaults unless a cooling override is supplied.
When using a copied generator through `GEOMETRY_SCRIPT_DIR`, select
`$PWD/Interface_scripts/geometry_generator` to use these repository defaults.


## 🧩 Build 3D-ICE

Install the Python requirements:

```bash
python -m pip install -r 3D-ICE/requirements.txt
```

Build 3D-ICE:

```bash
cd 3D-ICE
bash install-superlumt.sh
make
cd ..
```

## 🧩 Run the Simulation

For normal co-simulation, use the root target:

```bash
make co-simulation RUN_NAME=default_app
```

The default `constant` profile uses the new 25 °C reference leakage without
temperature scaling. Select either profile without changing the architecture
or application:

```bash
make co-simulation RUN_NAME=leakage_constant \
  SOFTHIER_POWER_PROFILE=constant

make co-simulation RUN_NAME=leakage_temperature_aware \
  SOFTHIER_POWER_PROFILE=temperature_aware
```

Or, after `make bootstrap` has completed:

```bash
make coupled-run RUN_NAME=default_app
```

The root runner generates run-local 3D-ICE inputs, starts the 3D-ICE server in
`DICE_RUN_MODE=local-server`, then runs the provider. GVSoC directly invokes
the versioned hook after each complete interval: the hook appends one 3D-ICE
power slot, waits for `Tflp`, converts Kelvin to component temperatures in
Celsius, and returns them to GVSoC. The final partial power interval is recorded
and advances one full thermal slot; no feedback update is applied to GVSoC
after execution finishes. Results are written under `runs/<run-name>/<timestamp>/`.

In local-server mode no 3D-ICE client is started. The server reads
`traces/3dice_power_traces.txt` with `--follow --until-minus-one`.


During the simulator phase, the terminal shows a green framed live window with
the latest 5 provider log lines. Change the window size with
`SIMULATOR_LOG_TAIL_LINES=10`, or disable it with
`SIMULATOR_LOG_TAIL_LINES=0`.

For isolated 3D-ICE debugging, use the generated stack file from a run directory
with the binaries in `3D-ICE/bin/` and a compatible 3D-ICE power trace.

Example:

```bash
REPO_ROOT=$PWD
RUN_DIR=$PWD/runs/manual make ice-inputs POWER_INTERVAL_PS=100000000
```

Then run `3D-ICE/bin/3D-ICE-Server` with the generated stack and a compatible
power trace:

```bash
cd runs/manual/generated/3dice
"$REPO_ROOT/3D-ICE/bin/3D-ICE-Server" ice.stk   --power-trace ../../traces/3dice_power_traces.txt   --follow   --until-minus-one
```

### Optional: Plot Runtime Temperature and GIF

For SSH/headless runs, write a self-contained HTML dashboard from the full
Tmap output. The page embeds all complete slots currently present in
`output_top_die.txt`, opens at the latest slot by default, and provides a slot
slider plus `Previous`, `Next`, and `Latest` buttons:

```bash
python Interface_scripts/plot_runtime_temperature_map/plot_runtime_tmap.py   --coords runs/<run-name>/latest/results/3dice/xyaxis_TOP_DIE.txt   --map runs/<run-name>/latest/results/3dice/output_top_die.txt   --html runs/<run-name>/latest/results/3dice/temperature_map.html   --follow   --poll 2
```

Open `runs/<run-name>/latest/results/3dice/temperature_map.html` with a browser.
In `--follow` mode, the script rewrites the HTML when complete Tmap slots are
appended, and the page refreshes at the `--poll` interval. Manual slot selection
is preserved across refreshes; click `Latest` to resume following the newest
slot. 

To generate a dashboard-style animated GIF after the run finishes, enable the
end-of-run export:

```bash
make coupled-run RUN_NAME=default_app ICE_GENERATE_GIF=1
```

The GIF is written to `runs/<run-name>/latest/results/3dice/temperature_map.gif`
by default. It uses the same `xyaxis_TOP_DIE.txt` and `output_top_die.txt`
source files as the HTML dashboard. 

You can also generate the GIF manually after a run:

```bash
python Interface_scripts/plot_runtime_temperature_map/plot_runtime_tmap.py   --coords runs/<run-name>/latest/results/3dice/xyaxis_TOP_DIE.txt   --map runs/<run-name>/latest/results/3dice/output_top_die.txt   --gif runs/<run-name>/latest/results/3dice/temperature_map.gif   --once
```

### Repeated-Layer Thermal Replay

For long heating experiments with the same layer and input, capture a
constant-profile block of layers once, then replay its activity through one
persistent 3D-ICE process. This preserves the cold-start heating curve and
temperature-dependent leakage while avoiding repeated GVSoC execution and
per-interval file polling. Separate recordings are required for each batch/input.
Replay defaults to one thermal step per power slot (20 µs for the saved decode
recordings) and a 1-second simulated-time cap. The B1/B8 examples use local
ten-layer recordings at h = 15000 W/(m²·K); recordings and generated results
are not included in Git. `--thermal-step 2e-06` restores the finer archived step
for validation.

See [the thermal replay workflow](experiments/thermal_replay/README.md) for
capture/replay commands, explicit run limits, output files, and validation
against the saved ten-repeat experiments.
