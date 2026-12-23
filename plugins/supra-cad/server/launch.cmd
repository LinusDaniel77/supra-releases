@echo off
rem Start Supra's MCP relay for an AI agent (Claude Code, Claude Desktop, Codex)
rem on Windows, with no source checkout and no Python of the person's own.
rem
rem The Supra app writes %USERPROFILE%\.supra\runtime.json on every launch: the
rem Python it ships (desktop/connect-file.js). This reads it and starts that
rem Python. Without it, it looks where the installer puts Supra. SUPRA_PYTHON
rem names a Python by hand; SUPRA_MCP_PROFILE picks the tools.
rem
rem What is said on failure goes to stderr; stdout stays free for the protocol.
setlocal EnableExtensions DisableDelayedExpansion
set "PROFILE=%SUPRA_MCP_PROFILE%"
if not defined PROFILE set "PROFILE=all"
set "PY=%SUPRA_PYTHON%"
set "RUNTIME=%USERPROFILE%\.supra\runtime.json"
rem Supra writes the file with one key per line, so cmd reads it itself:
rem starting PowerShell only for this made the agent wait before it saw any tool.
rem PowerShell still reads a path cmd cannot, such as one with accented letters.
set "FOUND="
if not defined PY if exist "%RUNTIME%" (
  for /f usebackq^ tokens^=2^,4^ delims^=^" %%A in ("%RUNTIME%") do if "%%A"=="python" set "FOUND=%%B"
)
if defined FOUND set "FOUND=%FOUND:\\=\%"
if defined FOUND if exist "%FOUND%" set "PY=%FOUND%"
if not defined PY if exist "%RUNTIME%" (
  for /f "usebackq delims=" %%P in (`powershell -NoProfile -NonInteractive -Command "try { (Get-Content -Raw -Encoding UTF8 -LiteralPath $env:RUNTIME | ConvertFrom-Json).python } catch { }"`) do set "PY=%%P"
)
if defined PY if not exist "%PY%" set "PY="
if not defined PY if exist "%LOCALAPPDATA%\Programs\Supra\resources\runtime\python\python.exe" set "PY=%LOCALAPPDATA%\Programs\Supra\resources\runtime\python\python.exe"
if not defined PY if exist "%LOCALAPPDATA%\Programs\supra-desktop\resources\runtime\python\python.exe" set "PY=%LOCALAPPDATA%\Programs\supra-desktop\resources\runtime\python\python.exe"
if not defined PY if exist "%ProgramFiles%\Supra\resources\runtime\python\python.exe" set "PY=%ProgramFiles%\Supra\resources\runtime\python\python.exe"
if not defined PY (
  echo Supra is not installed on this computer, or has not been opened since it was installed. 1>&2
  echo Install it free from https://github.com/LinusDaniel77/supra-releases/releases/latest, 1>&2
  echo open it once, then start this agent again. 1>&2
  exit /b 1
)
"%PY%" -I -B -m silvia.mcp_server --attach --profile "%PROFILE%"
exit /b %ERRORLEVEL%
