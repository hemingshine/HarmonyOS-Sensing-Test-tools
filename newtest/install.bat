@echo off
REM newtest 工程安装脚本（原 ui-test-generate）
REM 安装核心包和可选包到当前Python环境（editable模式）

REM 检查 Python 版本 >= 3.10
python -c "import sys; exit(0 if sys.version_info >= (3,10) else 1)" 2>nul
if %ERRORLEVEL% neq 0 (
    echo ERROR: Python 3.10+ required. Current version:
    python --version
    exit /b 1
)

echo Installing core (ui_tree_helper)...
pip install -e ./ui_tree_helper
if %ERRORLEVEL% neq 0 (
    echo ERROR: ui_tree_helper install failed. Ensure hmdriver2 is available.
    echo   hmdriver2 is a Huawei internal package - configure internal PyPI or install manually.
    exit /b 1
)
echo Installing debu (optional, perception-driven debug)...
pip install -e ./debu
REM testgen 未实现，跳过
echo.
echo Done. Set UI_TEST_SN=^<device_sn^> to use device commands.
echo Note: hmdriver2 (Huawei internal) must be available for ui_tree_helper to work.
