# ARX5 SDK Build & Upgrade Report

**Date:** 2026-04-08
**Branch:** `feat/change-read-timeout`
**Goal:** Get arx5-sdk working with Python 3.12 (for lerobot compatibility) while maintaining Python 3.11 support.

---

## Summary of Issues

Attempting to upgrade the arx5-sdk from Python 3.11 to 3.12 triggered a cascade of build failures, segfaults, and EtherCAT communication errors. The root causes were:

1. **Conda package version incompatibilities** with the CMake build
2. **ABI mismatch** between conda's cross-compiler/libstdc++ and the prebuilt binaries (`libhardware.so`, `libsolver.so`) which were compiled with system GCC
3. **Stale RPATH** in prebuilt binaries pointing to the original developer's machine
4. **EtherCAT timing** differences between `origin/main` and `feat/change-read-timeout`

---

## Issue 1: CMake can't find `kdl_parser`

**Error:**
```
Could not find a package configuration file provided by "kdl_parser"
```

**Cause:** The conda environment wasn't activated when running cmake, so `CMAKE_PREFIX_PATH` didn't include the conda env's package configs.

**Fix:** Always run cmake from within an activated conda environment:
```bash
conda activate <env-name>
cmake ..
```

---

## Issue 2: Eigen3 version check failure

**Error:**
```
Could NOT find Eigen3 (missing: EIGEN3_VERSION_OK) (Required is at least version "2.91.0")
```

**Cause:** conda-forge updated the `eigen` package from 3.4.x to **5.0.1**. Eigen 5.0's `Eigen3ConfigVersion.cmake` uses strict major-version matching, so a request for `>= 2.91.0` is rejected because 5.0.1 falls outside the `[2.91.0, 2.92.0)` compatibility window.

**Fix:** Pin eigen to 3.4.x in the conda environment yaml:
```yaml
- eigen=3.4.*
```

---

## Issue 3: Missing `ament_cmake_libraries` (Python 3.12 only)

**Error:**
```
Could not find a package configuration file provided by "ament_cmake_libraries"
```

**Cause:** The `ros-jazzy-kdl-parser` package (used for Python 3.12 via robostack-jazzy) depends on ROS 2 ament build system components that weren't installed.

**Fix:** Add `ros-jazzy-ament-cmake` to the py312 environment yaml:
```yaml
- ros-jazzy-ament-cmake
```

---

## Issue 4: Segfault after URDF parsing

**Symptom:**
```
Parsed 6 non-fixed joints and 7 segments. Base link: base_link...
Segmentation fault (core dumped)
```

**Cause:** The conda-forge `cxx-compiler` package provides a cross-compiler (`x86_64-conda-linux-gnu-c++`) that links against **conda's `libstdc++.so.6`**. The prebuilt `libhardware.so` and `libsolver.so` were compiled with **system GCC** and expect the **system `libstdc++.so.6`**. When both are loaded in the same process with conda's older/different libstdc++, C++ objects passed across shared library boundaries cause memory corruption.

**Evidence:**
- The pip-installed `arx5-interface` wheel (which bundles all libs and uses system libstdc++) did NOT segfault
- The locally-built module (using conda's compiler/libstdc++) segfaulted consistently across py310, py311, and py312

**Fix — two parts:**

### Part A: Build with system compiler
```bash
CC=/usr/bin/gcc CXX=/usr/bin/g++ cmake -DCMAKE_BUILD_TYPE=Debug ..
make -j
```

### Part B: Force system libstdc++ at runtime
Set `LD_PRELOAD` to ensure system libstdc++ is loaded before conda's:
```bash
export LD_PRELOAD=/lib/x86_64-linux-gnu/libstdc++.so.6
```

For VSCode launch configs:
```json
"LD_PRELOAD": "/lib/x86_64-linux-gnu/libstdc++.so.6"
```

For conda environments, create an activation script at
`$CONDA_PREFIX/etc/conda/activate.d/arx5-libstdcxx-fix.sh`:
```bash
#!/bin/bash
export LD_PRELOAD=/lib/x86_64-linux-gnu/libstdc++.so.6${LD_PRELOAD:+:$LD_PRELOAD}
```

---

## Issue 5: EtherCAT "Sync manager watchdog" error

**Error:**
```
Slave 1 State=0x14 StatusCode=0x001b: Sync manager watchdog
EtherCAT slave not operational
```

**Cause:** The `origin/main` branch uses `communicate_sleep_us = 150` in `send_recv_()`, which is too fast for USB-to-Ethernet adapters (e.g., `enxa0cec881b947`). The `feat/change-read-timeout` branch uses `communicate_sleep_us = 300` which gives the USB-Ethernet adapter enough time.

**Fix:** Use the `feat/change-read-timeout` branch which has the adjusted timing. The relevant change is in `src/app/controller_base.cpp`:
```cpp
int communicate_sleep_us = 300; // was 150 on origin/main
```

---

## Issue 6: Prebuilt `.so` files have stale RPATH

**Symptom:**
```
libsoem.so: cannot open shared object file: No such file or directory
```

**Cause:** The prebuilt `libhardware.so` and `libsolver.so` have a hardcoded `DT_RPATH` pointing to the original developer's conda env (`/home/yihuai/miniforge3/envs/arx-src/lib`) which doesn't exist on this machine. Transitive dependencies (`libsoem.so`, `libkdl_parser.so`) can't be resolved.

**Fix:** Patch the RPATH with `patchelf`:
```bash
patchelf --set-rpath "$CONDA_PREFIX/lib" lib/x86_64/libhardware.so
patchelf --set-rpath "$CONDA_PREFIX/lib" lib/x86_64/libsolver.so
```

**Note:** This modifies git-tracked binaries. The patchelf step must be repeated after any `git checkout` that restores the original prebuilt libs.

---

## Issue 7: RUNPATH vs RPATH (transitive dependency resolution)

**Cause:** `patchelf` converts `DT_RPATH` to `DT_RUNPATH`. The difference:
- `DT_RPATH`: propagates to all transitive dependencies (older behavior)
- `DT_RUNPATH`: only applies to the library that defines it (newer behavior)

This means patching the Python module's RUNPATH doesn't help the prebuilt libs find *their* dependencies. Each prebuilt lib needs its own RPATH patched.

**Fix:** Patch the prebuilt libs directly (Issue 6 fix), not just the Python module.

---

## Complete Build Recipe

### For arx-py311 (Python 3.11)

```bash
# 1. Create/activate environment
conda env create -f conda_environments/py311_environment.yaml
conda activate arx-py311

# 2. Build with system compiler
cd /path/to/arx5-sdk
rm -rf build && mkdir build && cd build
CC=/usr/bin/gcc CXX=/usr/bin/g++ cmake -DCMAKE_BUILD_TYPE=Debug ..
make -j

# 3. Patch RPATHs
patchelf --set-rpath "$CONDA_PREFIX/lib" ../lib/x86_64/libhardware.so
patchelf --set-rpath "$CONDA_PREFIX/lib" ../lib/x86_64/libsolver.so

# 4. Run with LD_PRELOAD
LD_PRELOAD=/lib/x86_64-linux-gnu/libstdc++.so.6 python ../python/examples/test_joint_control.py L5 enxa0cec881b947
```

### For alpha-robotics-312 (Python 3.12)

```bash
# 1. Ensure deps are installed (eigen pinned, ament added)
conda install -n alpha-robotics-312 -c robostack-jazzy -c conda-forge \
    "eigen=3.4.*" ros-jazzy-ament-cmake ros-jazzy-kdl-parser patchelf

# 2. Build with system compiler
conda activate alpha-robotics-312
cd /path/to/arx5-sdk
rm -rf build && mkdir build && cd build
CC=/usr/bin/gcc CXX=/usr/bin/g++ cmake -DCMAKE_BUILD_TYPE=Debug ..
make -j

# 3. Patch RPATHs
patchelf --set-rpath "$CONDA_PREFIX/lib" ../lib/x86_64/libhardware.so
patchelf --set-rpath "$CONDA_PREFIX/lib" ../lib/x86_64/libsolver.so

# 4. Run with LD_PRELOAD
LD_PRELOAD=/lib/x86_64-linux-gnu/libstdc++.so.6 python ../python/examples/test_joint_control.py L5 enxa0cec881b947
```

### VSCode launch.json env block

```json
"env": {
    "LD_LIBRARY_PATH": "/path/to/arx5-sdk/lib/x86_64",
    "LD_PRELOAD": "/lib/x86_64-linux-gnu/libstdc++.so.6",
    "AMENT_PREFIX_PATH": "/home/ville/miniforge3/envs/alpha-robotics-312"
}
```

---

## Key Takeaways

1. **Never use conda's cross-compiler for code that links against prebuilt system-GCC binaries.** Always pass `CC=/usr/bin/gcc CXX=/usr/bin/g++` to cmake.

2. **Conda's `libstdc++.so.6` can differ from the system's** in subtle ABI ways, even when both provide the required GLIBCXX symbol versions. Use `LD_PRELOAD` to force the system version.

3. **Prebuilt `.so` files with hardcoded RPATHs** need to be patched with `patchelf` for each deployment environment.

4. **`DT_RUNPATH` does not propagate** to transitive dependencies. If library A loads library B which needs library C, patching A's RUNPATH won't help B find C. Patch B directly.

5. **Pin `eigen` to `3.4.*`** in conda environments. Eigen 5.0 breaks the version compatibility check used by orocos-kdl and other ROS packages.
