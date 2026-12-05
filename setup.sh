#!/usr/bin/env bash
# =============================================================================
# APM Research Project Setup Script
# =============================================================================
# Run from project root:
#   bash setup.sh             # RCA and anomaly detection (Python 3.12)
#   bash setup.sh --rcaeval   # Legacy RCAEval research environment
#   bash setup.sh --rcd-mode  # Legacy RCD/HT/E-Diagnosis environment
#
# What the legacy RCAEval setup does:
#   1. Creates dependencies/ folder (if not exists)
#   2. Clones/updates RCAEval repository into dependencies/rcaeval
#   3. Creates Python 3.12 venv at .venv (reuses if exists)
#   5. Registers Jupyter kernel "Python 3.12 (APM Research)"
#   6. Creates .idea/python.xml for IDEA project-wide interpreter
#
# RCD Mode (Linux/WSL only):
#   - Creates Python 3.8 venv at dependencies/env-rcd
#   - Installs RCAEval[rcd] for RCD, HT, E-Diagnosis methods
#   - Runs script/link.sh for POSIX symlinks
#   - Registers Jupyter kernel "Python 3.8 (APM RCD)"
#
# Idempotent: safe to re-run anytime to refresh dependencies and kernel.
# =============================================================================
set -euo pipefail

# The standalone pipeline uses local datasets and does not import RCAEval.
if [[ $# -eq 0 ]]; then
    venv_dir="${VENV_DIR:-.venv-rca}"
    case "${OSTYPE:-}" in
        msys*|cygwin*|win32) venv_python="$venv_dir/Scripts/python.exe" ;;
        *) venv_python="$venv_dir/bin/python" ;;
    esac

    # A venv copied from a different machine may have a missing base Python.
    if ! "$venv_python" -c 'import sys; sys.exit(sys.version_info[:2] != (3, 12))' 2>/dev/null; then
        if command -v py >/dev/null && py -3.12 --version >/dev/null 2>&1; then
            python312=(py -3.12)
        elif command -v python3.12 >/dev/null; then
            python312=(python3.12)
        elif command -v python >/dev/null && python -c 'import sys; sys.exit(sys.version_info[:2] != (3, 12))' 2>/dev/null; then
            python312=(python)
        else
            echo 'Python 3.12 is required. Install it and make it available on PATH.' >&2
            exit 1
        fi
        "${python312[@]}" -m venv "$venv_dir"
    fi

    "$venv_python" -m pip install \
        'numpy==1.26.4' 'pandas==2.3.3' 'networkx==3.4.2' 'PyYAML==6.0.3' \
        'matplotlib==3.10.9' 'notebook==7.4.7' 'ipykernel==6.30.1' \
        'scipy==1.15.3' 'scikit-learn==1.7.2' 'statsmodels==0.14.5'
    "$venv_python" -m pip check
    "$venv_python" -m ipykernel install --sys-prefix --name rca-engine \
        --display-name 'Python 3.12 (RCA Engine)'

    for dataset in basic-latency basic-outage; do
        if [[ ! -f "data/sample-data/$dataset/config.yaml" ]]; then
            "$venv_python" code/rca/engine/utils/gen-basic-datasets.py "$dataset"
        fi
    done
    exit 0
fi

# --- Configuration ---
REPO_URL="${REPO_URL:-https://github.com/phamquiluan/RCAEval.git}"
RCAEval_DIR="${RCAEval_DIR:-dependencies/rcaeval}"
VENV_DIR="${VENV_DIR:-.venv}"
KERNEL_NAME="${KERNEL_NAME:-apm-research}"
KERNEL_DISPLAY="${KERNEL_DISPLAY:-Python 3.12 (APM Research)}"
PROJECT_ROOT="$(pwd)"
PROJECT_NAME="APM Research"

# RCD mode configuration
RCD_MODE="${RCD_MODE:-false}"
RCD_VENV_DIR="${RCD_VENV_DIR:-dependencies/env-rcd}"
RCD_KERNEL_NAME="${RCD_KERNEL_NAME:-apm-rcd}"
RCD_KERNEL_DISPLAY="${RCD_KERNEL_DISPLAY:-Python 3.8 (APM RCD)}"

# Parse arguments
while [[ $# -gt 0 ]]; do
    case "$1" in
        --rcaeval)
            shift
            ;;
        --rcd-mode)
            RCD_MODE="true"
            shift
            ;;
        *)
            echo "Unknown option: $1"
            echo "Usage: bash setup.sh [--rcaeval | --rcd-mode]"
            echo "  --rcd-mode  Enable RCD mode (Linux/WSL only, Python 3.8)"
            exit 1
            ;;
    esac
done

log() { printf '\n=== %s\n' "$*"; }

# --- Platform check ---
IS_WINDOWS=false
IS_LINUX=false
case "${OSTYPE:-}" in
    msys*|cygwin*|win32)
        IS_WINDOWS=true
        ;;
    linux-gnu)
        IS_LINUX=true
        ;;
    *)
        echo "ERROR: Unsupported OS. Detected OSTYPE='${OSTYPE:-?}'." >&2
        exit 1
        ;;
esac

# RCD mode is Linux/WSL only
if [[ "$RCD_MODE" == "true" ]] && [[ "$IS_WINDOWS" == "true" ]]; then
    echo "ERROR: RCD mode is Linux/WSL only (requires POSIX symlinks)." >&2
    echo "Run under WSL or native Linux: wsl bash setup.sh --rcd-mode" >&2
    exit 1
fi

command -v git >/dev/null || { echo "ERROR: git not on PATH" >&2; exit 1; }

# --- Windows MAX_PATH guard ---
CWD_WIN="$(pwd -W 2>/dev/null || pwd)"
CWD_LEN=${#CWD_WIN}
LONGPATH_ON=0
if reg query 'HKLM\SYSTEM\CurrentControlSet\Control\FileSystem' /v LongPathsEnabled 2>/dev/null \
        | grep -qi '0x1'; then
    LONGPATH_ON=1
fi
if (( CWD_LEN > 60 )) && (( LONGPATH_ON == 0 )) && [[ -z "${ALLOW_LONG_PATH:-}" ]]; then
    cat >&2 <<EOF
ERROR: current folder path is $CWD_LEN characters:
  $CWD_WIN
Windows MAX_PATH (260) will be exceeded by deeply-nested package files inside
the venv (torch, sympy, ...). Either:
  1. Re-run the script from a folder near a drive root, or
  2. Enable Win32 long paths (admin):
       New-ItemProperty -Path 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\FileSystem' \\
           -Name LongPathsEnabled -PropertyType DWORD -Value 1 -Force
       git config --global core.longpaths true
  3. Or set ALLOW_LONG_PATH=1 to bypass this guard at your own risk.
EOF
    exit 1
fi

# --- Step 1: Create dependencies folder ---
log "Step 1: Ensuring dependencies/ folder exists"
mkdir -p dependencies

# --- Step 2: Clone or update RCAEval ---
log "Step 2: RCAEval repository"
if [[ -d "$RCAEval_DIR/.git" ]]; then
    log "Updating existing $RCAEval_DIR"
    git -C "$RCAEval_DIR" pull --ff-only || true
else
    log "Cloning $REPO_URL -> $RCAEval_DIR"
    git clone "$REPO_URL" "$RCAEval_DIR"
fi

# --- Step 3: Locate Python 3.12 and create venv ---
log "Step 3: Python 3.12 and virtual environment"
PYTHON_CMD=()
find_python312() {
    if command -v py >/dev/null && py -3.12 --version >/dev/null 2>&1; then
        PYTHON_CMD=(py -3.12)
    elif command -v python >/dev/null && python -c 'import sys; sys.exit(sys.version_info[:2] != (3, 12))' 2>/dev/null; then
        PYTHON_CMD=(python)
    else
        return 1
    fi
}

if ! find_python312; then
    log "Python 3.12 not found; installing via winget (user scope)"
    command -v winget >/dev/null || { echo "ERROR: winget unavailable; install Python 3.12 manually from python.org" >&2; exit 1; }
    winget install --id Python.Python.3.12 --source winget --scope user \
        --accept-source-agreements --accept-package-agreements --silent
    find_python312 || { echo "ERROR: open a new shell to pick up Python 3.12, then rerun setup" >&2; exit 1; }
fi
log "Python: $("${PYTHON_CMD[@]}" --version)"

if [[ ! -x "$VENV_DIR/Scripts/python.exe" ]]; then
    log "Creating venv at $VENV_DIR"
    "${PYTHON_CMD[@]}" -m venv "$VENV_DIR"
else
    log "Reusing existing venv at $VENV_DIR"
fi
VENV_PY="$VENV_DIR/Scripts/python.exe"

log "Upgrading pip / setuptools / wheel"
"$VENV_PY" -m pip install --upgrade pip setuptools wheel

# --- Step 4: Install RCAEval and dependencies ---
log "Step 4: Installing RCAEval and dependencies"

log "Writing Windows constraints + filtered requirements"
cat > "$RCAEval_DIR/constraints-win.txt" <<'EOF'
# Override RCAEval requirements.txt pins that lack py3.12 wheels on Windows
# (would otherwise require MSVC Build Tools).
cffi>=1.17
cryptography>=43
pyzmq>=26
debugpy>=1.8
pillow>=10.4
contourpy>=1.2
kiwisolver>=1.4.5
fonttools>=4.53
scipy>=1.13
numpy<2
yarl>=1.13
orjson>=3.10
packaging>=24
EOF

"$VENV_PY" - "$RCAEval_DIR" <<'PY'
import re, sys
from pathlib import Path
repo = Path(sys.argv[1])
req = (repo / "requirements.txt").read_text(encoding="utf-8").splitlines()
con = (repo / "constraints-win.txt").read_text(encoding="utf-8").splitlines()
def pkg(line):
    s = line.strip()
    if not s or s.startswith("#"):
        return None
    m = re.match(r"^([A-Za-z0-9_.\-]+)", s)
    return m.group(1).lower().replace("_", "-") if m else None
override = {p for p in (pkg(l) for l in con) if p}
out = []
for l in req:
    n = pkg(l)
    out.append(f"# overridden by constraints-win.txt: {l}" if n and n in override else l)
out += ["", "# --- Windows overrides ---", *[l for l in con if pkg(l)]]
(repo / "requirements-win.txt").write_text("\n".join(out) + "\n", encoding="utf-8")
print(f"merged: {len(req)} req lines, {len(override)} overrides -> requirements-win.txt")
PY

log "Installing RCAEval (editable, --no-deps)"
"$VENV_PY" -m pip install -e "$RCAEval_DIR" --no-deps

log "Installing dependencies (heavy: torch / numba / tigramite — several minutes on first run)"
"$VENV_PY" -m pip install -r "$RCAEval_DIR/requirements-win.txt" ipykernel

log "Installing sknetwork API shim (sitecustomize.py)"
SITE_PKGS="$VENV_DIR/Lib/site-packages"
cat > "$SITE_PKGS/sitecustomize.py" <<'EOF'
"""Auto-loaded by Python at startup. Restores RCAEval / sknetwork API compat."""
try:
    from sknetwork.ranking import PageRank
    if not hasattr(PageRank, "fit_transform") and hasattr(PageRank, "fit_predict"):
        PageRank.fit_transform = PageRank.fit_predict
except ImportError:
    pass
EOF

log "Smoke-testing notebook imports + PageRank API"
"$VENV_PY" -c "
from RCAEval.utility import download_multi_source_sample
from RCAEval.io.time_series import preprocess
from RCAEval.e2e import baro, mmbaro
from sknetwork.ranking import PageRank
assert hasattr(PageRank, 'fit_transform'), 'sitecustomize alias not active'
print('imports OK; PageRank.fit_transform alias OK')
"


# --- Step 5: Register Jupyter kernel ---
log "Step 5: Registering Jupyter kernel"
"$VENV_PY" -m ipykernel install --user --name "$KERNEL_NAME" --display-name "$KERNEL_DISPLAY"
log "Kernel '$KERNEL_DISPLAY' registered"

# --- Step 6: Configure IDEA project interpreter ---
log "Step 6: Configuring IntelliJ IDEA project interpreter"
IDEA_DIR=".idea"
mkdir -p "$IDEA_DIR"

VENV_ABS="$(cd "$VENV_DIR" && pwd -W)"
cat > "$IDEA_DIR/python.xml" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<project version="4">
  <component name="PythonCompatibilityInspection" version="1">
    <option name="minimumVersion" value="3.12" />
  </component>
  <component name="ProjectRootManager" version="2" project-jdk-name="$KERNEL_DISPLAY" project-jdk-type="Python SDK">
    <output url="file://\$PROJECT_DIR\$/out" />
  </component>
</project>
EOF

cat > "$IDEA_DIR/misc.xml" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<project version="4">
  <component name="ProjectRootManager" version="2" languageLevel="JDK_17" default="true" project-jdk-name="17" project-jdk-type="JavaSDK">
    <output url="file://\$PROJECT_DIR\$/out" />
  </component>
</project>
EOF

log "IDEA configuration written to $IDEA_DIR/"

# =============================================================================
# RCD MODE (Python 3.8, Linux/WSL only)
# =============================================================================
if [[ "$RCD_MODE" == "true" ]]; then
    log "=== RCD MODE: Setting up Python 3.8 environment ==="
    
    # Locate Python 3.8
    log "Locating python3.8"
    PY38_EXE=""
    if command -v python3.8 >/dev/null 2>&1; then
        PY38_EXE="$(command -v python3.8)"
    elif command -v python3 >/dev/null 2>&1; then
        # Check if default python3 is 3.8
        PY3_VERSION="$(python3 --version 2>&1)"
        if echo "$PY3_VERSION" | grep -q "Python 3\.8"; then
            PY38_EXE="$(command -v python3)"
        fi
    fi
    
    if [[ -z "$PY38_EXE" ]]; then
        cat >&2 <<EOF
ERROR: python3.8 not found. Install it first:
  Ubuntu/Debian:
    sudo add-apt-repository ppa:deadsnakes/ppa
    sudo apt update
    sudo apt install -y python3.8 python3.8-dev python3.8-venv \\
        build-essential libxml2 libxml2-dev zlib1g-dev python3-tk graphviz
EOF
        exit 1
    fi
    log "Python 3.8: $("$PY38_EXE" --version)"
    
    # Create RCD venv
    if [[ ! -x "$RCD_VENV_DIR/bin/python" ]]; then
        log "Creating Python 3.8 venv at $RCD_VENV_DIR"
        "$PY38_EXE" -m venv "$RCD_VENV_DIR"
    else
        log "Reusing existing venv at $RCD_VENV_DIR"
    fi
    RCD_PY="$RCD_VENV_DIR/bin/python"
    
    # Pin pip version for compatibility
    log "Pinning pip==20.0.2 (per upstream docs/SETUP.md)"
    "$RCD_PY" -m pip install --upgrade "pip==20.0.2"
    "$RCD_PY" -m pip install wheel
    
    # Install RCAEval with RCD extras
    log "Installing RCAEval[rcd] (editable)"
    "$RCD_PY" -m pip install -e "$RCAEval_DIR[rcd]"
    
    # Run link.sh for POSIX symlinks
    if [[ -x "$RCAEval_DIR/script/link.sh" ]]; then
        log "Running script/link.sh for POSIX symlinks"
        bash "$RCAEval_DIR/script/link.sh"
    else
        log "WARNING: script/link.sh not found, skipping"
    fi
    
    # Install Jupyter kernel deps
    log "Installing Jupyter kernel deps (ipykernel)"
    "$RCD_PY" -m pip install ipykernel
    
    # Smoke test RCD imports
    log "Smoke-testing RCD imports"
    "$RCD_PY" -c "from RCAEval.e2e import rcd, mmrcd, torai; print('RCD imports OK')"
    
    # Register Jupyter kernel for RCD
    log "Registering Jupyter kernel '$RCD_KERNEL_NAME'"
    "$RCD_PY" -m ipykernel install --user --name "$RCD_KERNEL_NAME" --display-name "$RCD_KERNEL_DISPLAY"
    log "RCD kernel '$RCD_KERNEL_DISPLAY' registered"
fi

# --- Done ---
VENV_WIN="$VENV_ABS"
cat <<EOF

============================================================
$PROJECT_NAME setup complete.

DEFAULT MODE (Python 3.12):
  Virtual environment: $VENV_WIN
  Jupyter kernel: $KERNEL_DISPLAY
  RCAEval location: $RCAEval_DIR

EOF

if [[ "$RCD_MODE" == "true" ]]; then
cat <<EOF
RCD MODE (Python 3.8, Linux/WSL):
  Virtual environment: $RCD_VENV_DIR
  Jupyter kernel: $RCD_KERNEL_DISPLAY
  Methods enabled: RCD, HT, E-Diagnosis

  Note: PyRCA (required for HT and E-Diagnosis) must be installed separately:
    git clone https://github.com/salesforce/PyRCA.git dependencies/pyrca
    $RCD_VENV_DIR/bin/pip install -e dependencies/pyrca

EOF
fi

cat <<EOF
Next steps:

1. In IntelliJ IDEA:
   - File -> Invalidate Caches... -> Invalidate and Restart
   - After restart: Settings -> Project -> Python Interpreter
   - If needed, select: "$KERNEL_DISPLAY" (or "$RCD_KERNEL_DISPLAY" for RCD)

2. Open the upstream RCAEval notebooks and select the matching research kernel.

3. Re-run this script anytime to refresh:
   bash setup.sh --rcaeval    # RCAEval mode (Python 3.12)
   bash setup.sh --rcd-mode   # RCD mode (Python 3.8, Linux/WSL only)

============================================================
EOF
