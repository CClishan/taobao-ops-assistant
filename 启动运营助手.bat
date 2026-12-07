@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"
if errorlevel 1 (
  echo 打不开运营助手文件夹。请把工具包完整解压后再双击。
  pause
  exit /b 1
)
call scripts\tb.cmd web %*
set "status=%errorlevel%"
if not "%status%"=="0" (
  echo 运营助手未能启动。请保留上方提示，确认已完整解压并准备好 Python 或 uv，再重试。
  pause
)
exit /b %status%
