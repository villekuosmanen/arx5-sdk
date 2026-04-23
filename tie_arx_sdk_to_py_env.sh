#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LIB_DIR="$SCRIPT_DIR/lib/x86_64"
PY_DIR="$SCRIPT_DIR/python"

usage() {
    echo "Usage: $0 <conda-env-name>"
    echo ""
    echo "Builds arx5_interface for the given conda environment and wires up"
    echo "LD_PRELOAD and LD_LIBRARY_PATH so everything Just Works."
    echo ""
    echo "What it does:"
    echo "  1. Pins eigen=3.4.* in the target env"
    echo "  2. Rebuilds arx5_interface with the system compiler (not conda's)"
    echo "  3. Renames any other arx5_interface.*.so → .so.bak  (keeps the active one)"
    echo "  4. Installs conda activate/deactivate hooks for LD_PRELOAD + LD_LIBRARY_PATH"
    echo ""
    echo "The prebuilt libhardware.so / libsolver.so ship with no RPATH, so they"
    echo "find their deps (libsoem, liborocos-kdl, etc.) via LD_LIBRARY_PATH which"
    echo "the activation hook sets to \$CONDA_PREFIX/lib."
    echo ""
    echo "Example:"
    echo "  ./tie_arx_sdk_to_py_env.sh alpha-robotics-312"
    exit 1
}

[[ $# -lt 1 ]] && usage
ENV_NAME="$1"

CONDA_BASE="$(conda info --base 2>/dev/null)"
ENV_PREFIX="$CONDA_BASE/envs/$ENV_NAME"

if [[ ! -d "$ENV_PREFIX" ]]; then
    echo "ERROR: conda environment '$ENV_NAME' not found at $ENV_PREFIX"
    exit 1
fi

PY_VER=$("$ENV_PREFIX/bin/python3" -c "import sys; print(f'{sys.version_info.major}{sys.version_info.minor}')")
echo "==> Target env: $ENV_NAME  (Python ${PY_VER:0:1}.${PY_VER:1})  prefix: $ENV_PREFIX"

# ── 1. Ensure eigen is pinned ───────────────────────────────────────────────
echo ""
echo "==> [1/4] Pinning eigen=3.4.*..."
conda install -n "$ENV_NAME" -c conda-forge "eigen=3.4.*" -y -q

# ── 2. Rebuild with system compiler ─────────────────────────────────────────
echo ""
echo "==> [2/4] Building arx5_interface with system GCC..."
rm -rf "$SCRIPT_DIR/build"
mkdir "$SCRIPT_DIR/build"
cd "$SCRIPT_DIR/build"
conda run -n "$ENV_NAME" bash -c \
    'CC=/usr/bin/gcc CXX=/usr/bin/g++ cmake -DCMAKE_BUILD_TYPE=Debug .. && make -j$(nproc)'

BUILT_SO="$PY_DIR/arx5_interface.cpython-${PY_VER}-x86_64-linux-gnu.so"
if [[ ! -f "$BUILT_SO" ]]; then
    echo "ERROR: expected output not found: $BUILT_SO"
    exit 1
fi
echo "    Built: $BUILT_SO"

# ── 3. Manage .so files: keep active one, back up the rest ──────────────────
echo ""
echo "==> [3/4] Managing arx5_interface .so files..."
for f in "$PY_DIR"/arx5_interface.cpython-*-x86_64-linux-gnu.so; do
    [[ ! -f "$f" ]] && continue
    if [[ "$f" == "$BUILT_SO" ]]; then
        echo "    ACTIVE: $(basename "$f")"
    else
        mv "$f" "${f}.bak"
        echo "    BACKED UP: $(basename "$f") → $(basename "${f}.bak")"
    fi
done
for f in "$PY_DIR"/arx5_interface.cpython-*-x86_64-linux-gnu.so.bak; do
    [[ -f "$f" ]] && echo "    (backup) $(basename "$f")"
done

# ── 4. Install conda activate/deactivate hooks ─────────────────────────────
echo ""
echo "==> [4/4] Installing conda activation hooks..."

ACTIVATE_DIR="$ENV_PREFIX/etc/conda/activate.d"
DEACTIVATE_DIR="$ENV_PREFIX/etc/conda/deactivate.d"
mkdir -p "$ACTIVATE_DIR" "$DEACTIVATE_DIR"

cat > "$ACTIVATE_DIR/arx5-libstdcxx-fix.sh" << 'ACTIVATE_EOF'
#!/bin/bash
# Force system libstdc++ to avoid ABI mismatch between conda-compiled code
# and the prebuilt libhardware.so/libsolver.so which were compiled with system GCC.
export LD_PRELOAD=/lib/x86_64-linux-gnu/libstdc++.so.6${LD_PRELOAD:+:$LD_PRELOAD}

# Ensure conda libs (soem, orocos-kdl, kdl_parser, spdlog, fmt, etc.) are
# findable at runtime. The prebuilt .so files ship with no RPATH, so they
# rely entirely on this.
export LD_LIBRARY_PATH="${CONDA_PREFIX}/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
ACTIVATE_EOF

cat > "$DEACTIVATE_DIR/arx5-libstdcxx-fix.sh" << 'DEACTIVATE_EOF'
#!/bin/bash
unset LD_PRELOAD
unset LD_LIBRARY_PATH
DEACTIVATE_EOF

echo "    Wrote: $ACTIVATE_DIR/arx5-libstdcxx-fix.sh"
echo "    Wrote: $DEACTIVATE_DIR/arx5-libstdcxx-fix.sh"

# ── Done ────────────────────────────────────────────────────────────────────
echo ""
echo "════════════════════════════════════════════════════════════════════"
echo "  Done! arx5-sdk is now tied to conda env: $ENV_NAME"
echo ""
echo "  To use:"
echo "    conda activate $ENV_NAME"
echo "    cd $PY_DIR"
echo "    python examples/test_joint_control.py L5 <interface>"
echo ""
echo "  To switch to a different env later, re-run:"
echo "    ./tie_arx_sdk_to_py_env.sh <other-env-name>"
echo "════════════════════════════════════════════════════════════════════"
