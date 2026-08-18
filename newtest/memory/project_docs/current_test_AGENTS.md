# AGENTS.md

This file provides guidance to AI coding agents when working with code in this repository.

## Project Overview

HarmonyOS memory performance testing framework (ModelCase_ResourceUsage_OHOS). Built on the Hypium test framework (v5.1.3.17), it automates memory profiling of third-party apps on HarmonyOS devices — covering dynamic memory, static memory, camera memory, and heavy-load stress scenarios. Tests run on real devices via `hdc` (HarmonyOS Device Connector) and produce Excel reports with per-app memory breakdowns (anon, file, GPU, DMA, heap, stack, shared).

## Running Tests

All tests require a connected HarmonyOS device with `hdc` available in PATH.

```bash
# Dynamic memory test (third-party app scenarios)
python main_dynamicMem.py

# Memory test with test case list from testcase.txt
python main_mem.py

# Heavy-load stress test
python main_heavy_load.py

# Static memory test
python main_staticMem.py

# CPU test
python main_cpu.py

# Camera-specific memory test
python main_camera.py

# Single test case via xdevice
python -m xdevice run -l PerformanceDynamic_Douyin_0010.py -rp ./reports/
```

Test cases are defined in `perfModel/ResourceUsageCase/offload/changjing/` and discovered by xdevice via `config/user_config.xml`'s `<testcases><dir>` path.

## Architecture

### Entry Points (`main_*.py`)

Each entry point sets up `global_init.task_id`, creates a timestamped report directory under `reports/`, and loops through case names invoking `xdevice.__main__.main_process("run -l <case> -rp <output>")`. Some entry points (e.g. `main_mem.py`) also handle zip compression and result upload to the internal test platform.

### Test Case Model (`perfModel/ResourceUsageCase/`)

- Each app has a parent module (e.g. `PerformanceDynamic_Douyin.py`) and numbered sub-cases (`PerformanceDynamic_Douyin_0010.py` + `.json`).
- Sub-cases inherit from `ModelBase` (Hypium) and implement `setup()` / `execute()`.
- The `@ModelBase.scene_recover` decorator handles pre/post-scene recovery.
- Sub-case `.json` files define test parameters (package name, scenario config).
- Variants: `base/`, `base_0104/`, `base_1204/`, `double_base/` hold baseline configurations for different HarmonyOS versions or dual-framework scenarios.

### Core Libraries (`aw/`)

| Path | Purpose |
|------|---------|
| `aw/common/CommonUtils.py` | Device SN lookup (`hdc list targets`), shell exec, JSON/XLSX parsing, config manipulation |
| `aw/meminfo/catch_mem_tools/` | Real-time app memory collection via `hidumper`, system mem info via `catch_sys_mem_info`, command thread for device shell commands |
| `aw/meminfo/dynamicMemParse*.py` | Parse dynamic memory results from `hidumper` output (prune, camera-specific, HarmonyOS variants) |
| `aw/meminfo/MemCollect.py` | Background thread for periodic memory sampling |
| `aw/meminfo/DMA.py` | DMA memory data extraction and parsing |
| `aw/meminfo/camera_record/` | Camera control (open/close specific modes) and video recording during tests |
| `aw/meminfo/heavy_load/` | Heavy-load test parsing and competitor comparison |
| `aw/meminfo/global_init.py` | Global task ID and shared state across modules |
| `aw/meminfo/mem_upload.py` | Upload results to internal test platform |
| `aw/Scebarios/` | App-specific UI automation helpers (TikTok, WeChat, Launcher, Settings) |
| `aw/utils/` | System memory info (`getmeninfo.py`), simpleperf analysis, frequency distribution |

### Configuration (`config/`)

| File | Purpose |
|------|---------|
| `user_config.xml` | Device SN, test case directory, log level, hilog settings |
| `ResourceCase.json` | Feature toggles (CPU/MEMINFO/TRACE/upload), simpleperf black_list, debug tools |
| `package_name.json` | Maps test case names to app package names (single vs dual-framework) |
| `testCaseList.xlsx` / `.json` | Defines which test cases to run, with run flags and app versions |
| `heavy_load_config.json` | Heavy-load test parameters (video recording, log backup) |
| `MemDataList.json` | Memory baseline data list |

### Key Data Flow

1. Entry point reads case list (hardcoded or from `testcase.txt` / xlsx)
2. For each case, `xdevice` discovers and runs the corresponding `.py` in `perfModel/`
3. During test, `catch_mem_tools` spawns background threads collecting `hidumper` memory data from device via `hdc`
4. After test, memory data is parsed (`dynamicMemParse*`), aggregated, and written to `app_memview_out.xlsx`
5. Results are optionally zipped and uploaded to the internal platform

## Conventions

- **Language**: All code comments, variable names, and log messages are in Chinese.
- **Test case naming**: `PerformanceDynamic_<AppName>_<NNNN>.py` where NNNN is a zero-padded scenario number. Each `.py` has a matching `.json`.
- **Adding a new app test**: Create `PerformanceDynamic_<AppName>.py` (parent) and `PerformanceDynamic_<AppName>_0010.py/.json` (sub-case) in `perfModel/ResourceUsageCase/offload/changjing/`. Add package name mapping in `config/package_name.json`. Add app-specific UI helpers in `aw/Scebarios/`.
- **Device commands**: All device interaction uses `hdc` shell commands (HarmonyOS equivalent of `adb`). The `hdc2adb` wrapper in `config/` provides adb-compatible aliases.
- **Memory collection**: Uses `hidumper --mem <pid>` as the primary data source, supplemented by `/proc/meminfo`, `smaps`, and DMA/GPU-specific interfaces.
- **Framework dependency**: Tests depend on `hypium` (UI automation) and `xdevice` (test runner). These are expected to be installed in the Python environment.

## CodeGraph

CodeGraph is installed at `C:\Users\X50060692\AppData\Local\codegraph\current\bin\codegraph.cmd` and has an index for this project. Use it for symbol search, caller/callee analysis, and impact analysis (full path required as it's not in shell PATH).
