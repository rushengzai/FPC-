@echo off
rem 一键构建入口：测试 -> 绿色版 -> 安装包。
rem 具体流程在 build\build.py，参数会原样透传（如 --skip-tests / --green-only / --iscc "..."）。
setlocal
chcp 65001 >nul
cd /d "%~dp0.."

set "PY=%~dp0..\.venv38\Scripts\python.exe"
if not exist "%PY%" (
  echo [build] 未找到 .venv38\Scripts\python.exe，改用 PATH 中的 python。
  set "PY=python"
)

echo [build] 使用解释器：%PY%
"%PY%" "%~dp0build.py" %*
if errorlevel 1 (
  echo.
  echo [X] 构建失败，详见 dist\build.log
  exit /b 1
)

echo.
echo [OK] 构建完成
exit /b 0
