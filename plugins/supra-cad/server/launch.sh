#!/bin/sh
# Start Supra's MCP relay for an AI agent (Claude Code, Claude Desktop, Codex),
# on macOS and Linux, with no source checkout and no Python of the person's own.
#
# The Supra app writes ~/.supra/runtime.json on every launch: the Python it
# ships and the relay's arguments (desktop/connect-file.js). This reads it and
# starts that Python. Without it, it looks where the installer puts Supra.
# SUPRA_PYTHON names a Python by hand. SUPRA_MCP_PROFILE picks the tools.
#
# What is said on failure goes to stderr, which the agent app shows in its
# MCP log; stdout stays free for the protocol. No em-dashes (house rule).

profile="${SUPRA_MCP_PROFILE:-product,core}"
python="${SUPRA_PYTHON:-}"
runtime="${HOME}/.supra/runtime.json"

if [ -z "$python" ] && [ -f "$runtime" ]; then
  # The file is written by Supra as one key per line: "python": "/path",
  python=$(sed -n 's/^[[:space:]]*"python":[[:space:]]*"\(.*\)",\{0,1\}[[:space:]]*$/\1/p' "$runtime" | head -n 1)
  python=$(printf '%s' "$python" | sed 's/\\"/"/g; s/\\\\/\\/g')
fi
if [ -z "$python" ] || [ ! -x "$python" ]; then
  for candidate in \
    "/Applications/Supra.app/Contents/Resources/runtime/python/bin/python3" \
    "${HOME}/Applications/Supra.app/Contents/Resources/runtime/python/bin/python3" \
    "/opt/Supra/resources/runtime/python/bin/python3"; do
    if [ -x "$candidate" ]; then python="$candidate"; break; fi
  done
fi
if [ -z "$python" ] || [ ! -x "$python" ]; then
  echo "Supra is not installed on this computer, or has not been opened since it was installed." >&2
  echo "Install it free from https://github.com/LinusDaniel77/supra-releases/releases/latest," >&2
  echo "open it once, then start this agent again." >&2
  exit 1
fi
exec "$python" -I -B -m silvia.mcp_server --attach --profile "$profile"
