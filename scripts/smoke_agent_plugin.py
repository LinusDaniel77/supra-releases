"""The Supra plugin, the way an AI app uses it, on a clean Windows or Mac runner.

Installs a published release (as verify_installed_release.py does), opens it the
way a person does, and then starts this repository's plugin launcher
(plugins/supra-cad/server/launch.sh or launch.cmd) and speaks MCP to it over
stdio, as Claude Code, Claude Desktop or Codex would. Through it:

  - the four product tools are listed, and a call made before the app is open
    says to open Supra (no crash, no tool missing);
  - a two-part stand is planned into work packages, both parts are built at
    once, checked with their joint (verdict pass), and released;
  - the check's 3D view reads back as a page and as a PNG;
  - a single spacer is built with no plan;
  - a part that asks for far more memory than a part may use is stopped and
    the answer says memory: the sandbox's limit holds on this operating system.

No model is called and no key is set: the parts' code is fixed below
(agent_plugin_scenario.json), as a host model would send it. What it does not
check: the AI apps themselves (Claude, Codex), how they show the view, or the
"Add to ChatGPT and Codex" button.

No em-dashes in this file (house rule).
"""
import base64
import hashlib
import json
import os
from pathlib import Path
import platform
import queue
import subprocess
import tempfile
import threading
import time

import verify_installed_release as installed

HERE = Path(__file__).resolve().parent
PLUGIN = HERE.parent / "plugins" / "supra-cad"
SCENARIO = HERE / "agent_plugin_scenario.json"
PRODUCT_TOOLS = ("supra.plan_product", "supra.build_product_part", "supra.check_assembly",
                 "supra.release_product")
PNG = b"\x89PNG\r\n\x1a\n"


class Mcp:
    """A minimal MCP client over stdio: one JSON message per line."""

    def __init__(self, command, env, log):
        options = ({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt"
                   else {"start_new_session": True})
        self.log = open(log, "w", encoding="utf-8")
        self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=self.log, env=env, **options)
        self.answers = {}
        self.timings = []
        self.arrived = threading.Condition()
        self.next_id = 0
        self.lock = threading.Lock()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.process.stdout:
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if "id" in message and ("result" in message or "error" in message):
                with self.arrived:
                    self.answers[message["id"]] = message
                    self.arrived.notify_all()

    def send(self, message):
        with self.lock:
            self.process.stdin.write((json.dumps(message) + "\n").encode("utf-8"))
            self.process.stdin.flush()

    def request(self, method, params=None, timeout=300):
        with self.lock:
            self.next_id += 1
            ident = self.next_id
        self.send({"jsonrpc": "2.0", "id": ident, "method": method, "params": params or {}})
        deadline = time.monotonic() + timeout
        with self.arrived:
            while ident not in self.answers:
                left = deadline - time.monotonic()
                if left <= 0 or self.process.poll() is not None:
                    raise RuntimeError(f"{method}: no answer from the plugin's server in {timeout} s "
                                       f"(exit code {self.process.poll()}); see its log")
                self.arrived.wait(min(left, 5))
            answer = self.answers.pop(ident)
        if "error" in answer:
            raise RuntimeError(f"{method}: {answer['error']}")
        return answer["result"]

    def call(self, name, arguments, timeout=1200):
        started = time.monotonic()
        try:
            return self._call(name, arguments, timeout)
        finally:
            self.timings.append({"tool": name, "seconds": round(time.monotonic() - started, 1),
                                 "at": time.strftime("%H:%M:%S")})

    def _call(self, name, arguments, timeout):
        result = self.request("tools/call", {"name": name, "arguments": arguments}, timeout)
        payload = result.get("structuredContent")
        if payload is None:
            payload = json.loads(result["content"][0]["text"])
        # A long call answers with a job id; follow it with supra.job_status,
        # as the server's instructions tell an agent to.
        deadline = time.monotonic() + timeout
        while payload.get("job_id") and payload.get("status") in ("queued", "running"):
            if time.monotonic() > deadline:
                raise RuntimeError(f"{name}: job {payload['job_id']} still {payload['status']} after {timeout} s")
            time.sleep(3)
            payload = self._call("supra.job_status", {"job_id": payload["job_id"]}, 120)
            if payload.get("status") == "completed":
                return payload["result"]
        return payload

    def start(self):
        self.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                    "clientInfo": {"name": "supra-plugin-smoke", "version": "1"}}, 120)
        self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def close(self):
        try:
            self.process.stdin.close()
            self.process.wait(timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            installed.stop_tree(self.process)
        self.log.close()


def ok(payload, what):
    if not payload.get("ok"):
        raise RuntimeError(f"{what} was refused: {payload.get('error') or payload}")
    return payload.get("result", payload)


def launcher():
    if os.name == "nt":
        return ["cmd.exe", "/d", "/c", str(PLUGIN / "server" / "launch.cmd")]
    return ["/bin/sh", str(PLUGIN / "server" / "launch.sh")]


def agent_env():
    env = dict(os.environ)
    for key in list(env):
        if key.endswith("API_KEY") or key in ("GH_TOKEN", "GITHUB_TOKEN", "ELECTRON_RUN_AS_NODE"):
            env.pop(key)
    return env


def not_open_is_said(env, evidence, report):
    """Before the app is open the tools are listed and a call says to open Supra."""
    client = Mcp(launcher(), env, evidence / "plugin-before-open.log")
    try:
        client.start()
        names = {tool["name"] for tool in client.request("tools/list", timeout=180)["tools"]}
        missing = [name for name in PRODUCT_TOOLS if name not in names]
        if missing:
            raise RuntimeError(f"before Supra is open the plugin does not list {missing}")
        answer = client.call("supra.plan_product", {"brief": {"request": "a spacer"}}, timeout=120)
        if answer.get("ok") or "open" not in str(answer.get("error", "")).lower():
            raise RuntimeError(f"a call before Supra is open did not say to open it: {answer}")
    finally:
        client.close()
    report["checks"].append("plugin-lists-tools-and-says-open-supra-before-the-app-is-open")


def packages_by_part(plan):
    return {part: package["package_id"] for package in plan["work_packages"]
            if package["kind"] != "integration" for part in package["parts"]}


def drive(env, evidence, report, scenario=None):
    """The product through the plugin, with the app open."""
    scenario = scenario or json.loads(SCENARIO.read_text(encoding="utf-8"))
    client = Mcp(launcher(), env, evidence / "plugin.log")
    try:
        started = time.monotonic()
        client.start()
        answered = time.monotonic()
        names = {tool["name"] for tool in client.request("tools/list", timeout=180)["tools"]}
        # An agent works without the tools until both have answered.
        report["connect_seconds"] = {"initialize": round(answered - started, 2),
                                     "tools_list": round(time.monotonic() - answered, 2)}
        missing = [name for name in PRODUCT_TOOLS if name not in names]
        if missing:
            raise RuntimeError(f"the plugin does not list {missing}")
        report["checks"].append("plugin-lists-the-four-product-tools")

        brief = scenario["brief"]
        plan = ok(client.call("supra.plan_product", {"brief": brief, "product_plan": scenario["product_plan"]}),
                  "plan_product")
        package_of = packages_by_part(plan)
        if len(set(package_of.values())) < 2:
            raise RuntimeError(f"the stand was not split into a package per part: {package_of}")
        report["checks"].append("plan-split-into-work-packages")

        built, errors = {}, queue.Queue()

        def build(name):
            try:
                part = scenario["parts"][name]
                built[name] = ok(client.call("supra.build_product_part", {
                    "name": name, "source": part["source"], "material": "PETG",
                    "parameters": part["parameters"], "plan_hash": plan["plan_hash"],
                    "package_id": package_of[name]}), f"build_product_part {name}")
            except Exception as error:  # noqa: BLE001 - reported below
                errors.put(error)

        threads = [threading.Thread(target=build, args=(name,)) for name in ("base", "block")]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(900)
        if not errors.empty():
            raise errors.get()
        report["checks"].append("two-parts-built-at-once-in-their-packages")

        check = ok(client.call("supra.check_assembly", {
            "brief": brief, "plan_hash": plan["plan_hash"], "joints": scenario["joints"],
            "parts": [{"part_id": built["base"]["part_id"], "role": "base", "material": "PETG"},
                      {"part_id": built["block"]["part_id"], "role": "block", "material": "PETG"}]}),
            "check_assembly")
        (evidence / "check.json").write_text(json.dumps(check, indent=1)[:200000], encoding="utf-8")
        if check.get("verdict") != "pass":
            raise RuntimeError(f"the stand's check did not pass: {check.get('hard_failures')}")
        report["checks"].append("assembly-check-passes-with-its-joint")

        failures = []

        def view():
            uri = check["viewer"]["resource_uri"]
            page = client.request("resources/read", {"uri": uri}, 300)["contents"][0]
            if "<canvas" not in page.get("text", ""):
                raise RuntimeError(f"the check's view {uri} is not a page")
            picture = client.request("resources/read", {"uri": uri + "?image=png"}, 300)["contents"][0]
            if not base64.b64decode(picture.get("blob", "")).startswith(PNG):
                raise RuntimeError(f"the check's still picture {uri}?image=png is not a PNG")
            return "check-view-reads-as-page-and-png"

        def release():
            released = ok(client.call("supra.release_product", {"check_id": check["check_id"]}), "release_product")
            asked = (released.get("release") or {}).get("open_questions") or []
            if asked:
                # What the brief states and nothing measures is asked first;
                # this script stands in for the person and accepts each by id.
                report["asked_before_release"] = [q.get("criterion") for q in asked]
                again = ok(client.call("supra.release_product", {
                    "check_id": check["check_id"], "accept_open_questions": [q["id"] for q in asked]}),
                    "release_product with the questions accepted")
                if again.get("project_id") != released.get("project_id"):
                    raise RuntimeError("answering the release's questions saved a second copy of the product")
                released = again
            (evidence / "release.json").write_text(json.dumps(released, indent=1)[:200000], encoding="utf-8")
            if not (released.get("release") or {}).get("release_id"):
                raise RuntimeError(f"the release was not written: {released.get('release')}")
            return "product-released" + (" after its questions were accepted" if asked else "")

        def spacer():
            built_spacer = ok(client.call("supra.build_product_part", {
                "name": "spacer", "source": scenario["spacer"]["source"], "material": "PETG",
                "parameters": scenario["spacer"]["parameters"]}), "build_product_part spacer")
            height = built_spacer["measured"]["bbox_mm"][2]
            if abs(height - 12.0) > 0.01:
                raise RuntimeError(f"the spacer measured {height} mm tall, not 12")
            return "spacer-built-with-no-plan"

        def memory():
            started = time.monotonic()
            greedy = client.call("supra.build_product_part", {
                "name": "greedy", "source": scenario["greedy"]["source"],
                "parameters": scenario["greedy"]["parameters"]}, timeout=900)
            took = round(time.monotonic() - started, 1)
            (evidence / "greedy.json").write_text(json.dumps(greedy, indent=1), encoding="utf-8")
            if greedy.get("ok") or "memory" not in str(greedy.get("error", "")).lower():
                raise RuntimeError(f"a part asking for far too much memory was not stopped for memory "
                                   f"on {platform.system()} (took {took} s): {str(greedy)[:2000]}")
            return f"memory-limit-stops-a-greedy-part ({took} s)"

        # Each of these stands on its own, so one failing does not hide the rest.
        for step in (view, release, spacer, memory):
            try:
                report["checks"].append(step())
            except Exception as error:  # noqa: BLE001 - every failure is reported below
                failures.append(f"{step.__name__}: {error}")
        if failures:
            report["failed_checks"] = failures
            raise RuntimeError("; ".join(failures))
    finally:
        report["call_seconds"] = client.timings
        client.close()


def sandbox_probe(executable, evidence, report):
    """Time a limited build's steps with the installed Python (sandbox_probe.py).
    Every limited build on Windows ran its whole 180 s with no output, so this
    says which step stalls: the interpreter, Supra's imports, the job object,
    or the build. Its findings are reported, never a failure on their own."""
    python = executable.parent / "resources" / "runtime" / "python" / "python.exe"
    log = evidence / "sandbox-probe.log"
    try:
        # stdin is a pipe that stays open and is never written to, as the app
        # gives its engine.
        held_read, held_write = os.pipe()
        try:
            done = subprocess.run([str(python), "-I", "-B", str(Path(__file__).with_name("sandbox_probe.py"))],
                                  stdin=held_read, capture_output=True, text=True, timeout=1200,
                                  env=agent_env(),
                                  # No console, as the app starts its engine (windowsHide).
                                  creationflags=subprocess.CREATE_NO_WINDOW)
        finally:
            os.close(held_read)
            os.close(held_write)
        lines, err = done.stdout.splitlines(), done.stderr
    except subprocess.TimeoutExpired as stopped:
        lines = (stopped.stdout or b"").decode("utf-8", "replace").splitlines() if isinstance(
            stopped.stdout, bytes) else (stopped.stdout or "").splitlines()
        err = "probe timed out after 1200 s"
    log.write_text("\n".join(lines) + "\n--- stderr\n" + (err or ""), encoding="utf-8")
    report["sandbox_probe"] = [json.loads(line) if line.startswith("{") else line for line in lines]
    report["sandbox_probe_stderr"] = (err or "")[-3000:]


def open_app(executable, user_data, home, wait=300):
    """Start the installed app the way a person does and wait until it has
    written ~/.supra/connect.json (its engine is up) and runtime.json."""
    installed.accept_terms(user_data)
    connect, runtime = home / ".supra" / "connect.json", home / ".supra" / "runtime.json"
    options = ({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt"
               else {"start_new_session": True})
    process = subprocess.Popen([str(executable)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               env=agent_env(), **options)
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        if connect.is_file() and runtime.is_file():
            return process
        if process.poll() is not None:
            raise RuntimeError(f"Supra exited ({process.returncode}) before it was ready for agents")
        time.sleep(3)
    installed.stop_tree(process)
    raise RuntimeError(f"Supra did not write {connect.name} and {runtime.name} within {wait} s")


def tail(path, lines=60):
    try:
        return path.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:]
    except OSError as error:
        return [f"(not readable: {error})"]


def diagnose(app, evidence, data):
    """What a failed run needs to be understood without the machine: whether
    the app still ran, what it advertised to agents (never its token), and the
    ends of the plugin's and the engine's logs. Printed into the job log,
    because artifacts are not always reachable."""
    out = {"app_running": app is not None and app.poll() is None,
           "app_exit_code": None if app is None else app.poll()}
    connect = Path.home() / ".supra" / "connect.json"
    try:
        found = json.loads(connect.read_text(encoding="utf-8"))
        out["connect_json"] = {k: v for k, v in found.items() if k != "token"}
    except (OSError, ValueError) as error:
        out["connect_json"] = f"(not readable: {error})"
    out["plugin_log_tail"] = tail(evidence / "plugin.log")
    if data is not None:
        for name in ("backend.log", "backend.log.1"):
            found = Path(data).parent / "logs" / name
            if found.is_file():
                out[f"engine_{name}_tail"] = [line for line in tail(found, 400)
                                              if "/api/mcp/activity" not in line and "/api/health" not in line][-120:]
                out[f"engine_{name}_warnings"] = [
                    line for line in tail(found, 20000)
                    if any(word in line for word in ("WARNING", "ERROR", "Traceback", "limited", "stall"))][-150:]
    secret = token if isinstance(token := (found_token(connect)), str) and len(token) > 8 else None
    return json.loads(json.dumps(out).replace(secret, "***")) if secret else out


def found_token(connect):
    try:
        return json.loads(connect.read_text(encoding="utf-8")).get("token")
    except (OSError, ValueError, AttributeError):
        return None


def use_unpublished(directory, report):
    """Install the installer an unpublished build left (INSTALLER_DIR) in
    place of a release asset, checked against its own .sha256 file, so a fix
    is tried on these machines before anything is published."""
    directory = Path(directory)

    def download(tag, name, root, report_, prerelease_ok=False):
        path = next(directory.rglob(name), None)
        if path is None:
            raise RuntimeError(f"the unpublished build left no {name} in {directory}")
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        sidecar = path.with_name(name + ".sha256")
        if sidecar.is_file() and sha not in sidecar.read_text(encoding="utf-8"):
            raise RuntimeError(f"{name} does not match its .sha256 file")
        report_["artifacts"].append({"tag": tag, "name": name, "sha256": sha, "bytes": path.stat().st_size,
                                     "unpublished_build": True})
        return path

    installed.download = download
    report["limitations"].append("Installed from an unpublished build, not a release asset")


def main():
    installed.require_hosted_runner(os.environ)
    tag = os.environ["RELEASE_TAG"]
    installed.version(tag)
    evidence = Path("plugin-evidence")
    evidence.mkdir(exist_ok=True)
    report = {"release": tag, "platform": platform.platform(), "status": "failed", "checks": [],
              "artifacts": [],
              "limitations": ["No AI app (Claude, Codex) in the loop: a scripted MCP client",
                              "No model call; the parts' code is fixed",
                              "How an AI app shows the 3D view is not checked"]}
    app = data = None
    try:
        if os.environ.get("INSTALLER_DIR"):
            use_unpublished(os.environ["INSTALLER_DIR"], report)
        root = Path(tempfile.mkdtemp(prefix="supra-plugin-", dir=os.environ["RUNNER_TEMP"]))
        install = installed.install_windows if os.name == "nt" else installed.install_mac
        executable, output = install(tag, root, evidence, report,
                                     prerelease_ok=os.environ.get("PRERELEASE_OK") == "true")
        data = installed.reported_data_dir(output, installed.user_data_root())
        env = agent_env()
        home = Path.home()
        runtime = home / ".supra" / "runtime.json"
        if not runtime.is_file():
            # The app writes runtime.json on a normal launch; the launcher then
            # finds its Python. Before that, point it at the installed Python
            # the way a developer would, to show the not-open answer.
            python = (executable.parent / "resources" / "runtime" / "python" / "python.exe" if os.name == "nt"
                      else executable.parents[1] / "Resources" / "runtime" / "python" / "bin" / "python3")
            if python.is_file():
                not_open_is_said({**env, "SUPRA_PYTHON": str(python)}, evidence, report)
            else:
                report["warnings"] = [f"no bundled Python at {python}; the not-open check was skipped"]
        if os.name == "nt":
            sandbox_probe(executable, evidence, report)
        app = open_app(executable, data.parent, home)
        report["checks"].append("app-open-writes-connect-and-runtime-files")
        drive(env, evidence, report)
        report["status"] = "passed"
    except Exception as error:
        report["error"] = str(error)
        report["diagnosis"] = diagnose(app, evidence, data)
        raise
    finally:
        if app is not None:
            installed.stop_tree(app)
        rendered = json.dumps(report, indent=2)
        (evidence / "plugin-smoke.json").write_text(rendered + "\n", encoding="utf-8")
        print(rendered, flush=True)
        if os.environ.get("GITHUB_STEP_SUMMARY"):
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
                summary.write("### Supra plugin through MCP\n\n```json\n" + rendered + "\n```\n")


if __name__ == "__main__":
    main()
