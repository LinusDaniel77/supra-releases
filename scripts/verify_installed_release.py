"""Install public releases ONLY on disposable GitHub-hosted Windows/Mac runners.

No source checkout, signing secrets, provider credentials or application rebuild.
This checks installed backend startup, that upgrading (the Windows installer
over the old one, or the new Mac app bundle over the old one) keeps the user's
data, and that the previous release's own in-app updater finds the new one on
the live feed. It does NOT check interactive UI behavior, Gatekeeper/SmartScreen
approval, or the updater's download and restart handoff.
"""
import hashlib
import json
import os
from pathlib import Path
import platform
import plistlib
import re
import shutil
import signal
import subprocess
import tempfile
import time

REPO = "LinusDaniel77/supra-releases"


def version(tag):
    if not re.fullmatch(r"v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", tag):
        raise ValueError("Only stable vMAJOR.MINOR.PATCH tags are allowed")
    return tag[1:]


def version_key(tag):
    return tuple(map(int, version(tag).split(".")))


def require_stable(tag, metadata, prerelease_ok=False):
    """A draft is never installed. A pre-release is installed only when it is
    the release being checked before promotion (prerelease_ok): that is the
    one moment it can still be stopped before every update check offers it."""
    if metadata["tagName"] != tag:
        raise ValueError(f"Asked for {tag}, but GitHub returned {metadata['tagName']}")
    if metadata["isDraft"]:
        raise ValueError(f"{tag} is a draft; only published releases may be installed")
    if metadata["isPrerelease"] and not prerelease_ok:
        raise ValueError(f"{tag} is a pre-release; only published stable releases may be installed "
                         "(a release is checked as a pre-release only before promotion)")


def require_updater_after_promotion(before_promotion, updater):
    """The in-app updater test asks the live feed, which offers only the
    latest release, so it can only run once the release is promoted."""
    if before_promotion and updater:
        raise ValueError("The in-app updater test runs after promotion: before it, the feed "
                         "still offers the previous release")


def previous_stable(tag, releases):
    """The newest published stable release strictly older than tag.

    The upgrade test installs this first and then the new release over it. A
    pre-release or a draft cannot be installed (require_stable), so it is never
    chosen, and the listing's order is not trusted: versions are compared.
    """
    newest = None
    for release in releases:
        name = release.get("tagName", "")
        if release.get("isDraft") or release.get("isPrerelease"):
            continue
        try:
            key = version_key(name)
        except ValueError:
            continue
        if key < version_key(tag) and (newest is None or key > version_key(newest)):
            newest = name
    if newest is None:
        raise ValueError(f"No published stable release older than {tag} to upgrade from")
    return newest


def require_upgrade_platform(system, previous, tag):
    if system not in ("Windows", "Darwin"):
        raise ValueError("Upgrades are tested on Windows and macOS only")
    if version_key(previous) >= version_key(tag):
        raise ValueError(f"An upgrade to {tag} needs a strictly older stable version, not {previous}")


def user_data_root():
    """Where the operating system keeps each user's application data."""
    if os.name == "nt":
        return Path(os.environ["APPDATA"])
    return Path.home() / "Library" / "Application Support"


def reported_data_dir(output, user_data):
    """The data directory a launch reports, which must lie under user_data."""
    match = re.search(r"^\[supra\] data dir: (.+)$", output, re.MULTILINE)
    if not match:
        raise RuntimeError("The launch did not report its data directory")
    data = Path(match[1].strip()).resolve()
    if not data.is_relative_to(Path(user_data).resolve()):
        raise RuntimeError(f"Unexpected application data directory: {data}")
    return data


def windows_version_matches(installed, tag):
    # Windows VERSIONINFO may render the reserved fourth component as .0.
    return installed in (version(tag), version(tag) + ".0")


def require_hosted_runner(env):
    if env.get("GITHUB_ACTIONS") != "true" or env.get("RUNNER_ENVIRONMENT") != "github-hosted":
        raise RuntimeError("Installation is restricted to disposable GitHub-hosted runners")
    if not env.get("RUNNER_TEMP") or not Path(env["RUNNER_TEMP"]).is_dir():
        raise RuntimeError("Missing runner temporary directory")


def verify_asset(path, asset):
    digest = asset.get("digest", "")
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", digest):
        raise ValueError("Published asset must have a GitHub SHA-256 digest")
    if path.stat().st_size != asset["size"]:
        raise ValueError("Asset byte count differs from published metadata")
    with path.open("rb") as source:
        actual = hashlib.file_digest(source, "sha256").hexdigest()
    if digest != "sha256:" + actual:
        raise ValueError("Asset digest differs from published metadata")
    return actual


def check_sidecar(text, name, sha):
    """The published NAME.sha256: the hash the README tells users to compare,
    and the file name `shasum -c` looks for in their download folder. A wrong
    hash fails. A name with a build-runner path in front (every Mac DMG up to
    v0.11.52) is returned as a warning: the hash comparison still works, only
    `shasum -c` does not."""
    fields = text.split()
    if len(fields) != 2 or not re.fullmatch(r"[a-f0-9]{64}", fields[0]):
        raise ValueError(f"{name}.sha256 is not one '<sha256>  <file name>' line")
    published, listed = fields[0], fields[1].removeprefix("*")
    if published != sha:
        raise ValueError(f"{name}.sha256 gives {published}, but {name} hashes to {sha}")
    if listed == name:
        return None
    if listed.endswith("/" + name):
        return f"{name}.sha256 names {listed}, so `shasum -c` in a download folder cannot find the file"
    raise ValueError(f"{name}.sha256 names {listed}, not {name}")


class TimedOut(RuntimeError):
    """A command that was killed at its time limit, with what it printed first."""

    def __init__(self, name, timeout, output):
        super().__init__(f"{name} timed out after {timeout} s; its last output:\n{output[-4000:]}")
        self.output = output


# Copying the app out of a mounted, compressed disk image reads and expands
# every file in it. On a slow macOS runner that once took more than the 300 s
# every other command gets: v0.64.0's mac-x64-clean after promotion, ten
# minutes after the same file, by the same SHA-256, had passed the same job.
# The copy gets its own limit, and a copy that still runs out says it was the
# copy, so a slow runner does not read as a broken installer. Three times the
# others' limit, and inside the job's 25 minutes with the rest of an install.
COPY_OUT_OF_IMAGE_TIMEOUT = 900


class CopyTimedOut(TimedOut):
    """Copying the app out of a verified disk image ran out of time."""

    def __init__(self, timeout, output):
        RuntimeError.__init__(
            self,
            f"Copying Supra.app out of the mounted disk image did not finish in {timeout} s. "
            "The download's SHA-256 matched the release and hdiutil verified the image, so the "
            "installer's bytes are intact: this is the runner's disk, not the installer. Re-run "
            f"this job before anything else. ditto's last output:\n{output[-4000:]}")
        self.output = output


def copy_out_of_image(source, destination, timeout=COPY_OUT_OF_IMAGE_TIMEOUT):
    """ditto source to destination; returns the seconds it took."""
    started = time.monotonic()
    try:
        run(["ditto", str(source), str(destination)], timeout=timeout)
    except TimedOut as error:
        raise CopyTimedOut(timeout, error.output) from None
    took = round(time.monotonic() - started, 1)
    print(f"Copied {Path(source).name} out of the disk image in {took} s", flush=True)
    return took


def where_it_is_stuck(pid):
    """On a Mac, what a hung process is doing, taken before it is killed.

    A three-second stack sample of the process, and whether SecurityAgent, the
    process that draws the system's password and keychain prompts, is running:
    a prompt nobody can answer on a runner hangs a launch without a word.
    """
    if platform.system() != "Darwin":
        return ""
    notes = []
    for label, command in (("SecurityAgent", ["pgrep", "-lx", "SecurityAgent"]),
                           ("stack sample", ["sample", str(pid), "3"])):
        try:
            done = subprocess.run(command, capture_output=True, text=True, timeout=60)
            # The main thread's stack comes first in a sample, so keep the start.
            notes.append(f"--- {label} (exit {done.returncode}) ---\n{done.stdout[:12000]}{done.stderr[:1000]}")
        except (OSError, subprocess.TimeoutExpired) as error:
            notes.append(f"--- {label}: {error} ---")
    found = "\n" + "\n".join(notes)
    print(f"A launch hung; what it was doing:{found}", flush=True)
    return found


def keychain_prompt(diagnostics):
    """Whether a hung Mac launch was waiting on a keychain prompt.

    SecurityAgent was running and the stack was inside a keychain read. That is
    what Electron's safeStorage does when the "Supra Safe Storage" item was made
    by an app with a different signature: every ad-hoc signed release has a new
    one, so macOS asks the user again after each update.
    """
    agent = re.search(r"^--- SecurityAgent \(exit 0\) ---\n\d+ SecurityAgent", diagnostics, re.MULTILINE)
    return bool(agent) and ("SecItemCopyMatching" in diagnostics or "SecKeychain" in diagnostics)


def run(args, timeout=300, env=None, diagnose=False):
    options = ({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt"
               else {"start_new_session": True})
    with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          env=env, **options) as process:
        try:
            output, _ = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            stuck = where_it_is_stuck(process.pid) if diagnose else ""
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                               timeout=30, check=False, **options)
            else:
                os.killpg(process.pid, signal.SIGKILL)
            process.kill()
            output, _ = process.communicate(timeout=30)
            name = Path(args[0]).name if isinstance(args, list) else "installer"
            raise TimedOut(name, timeout, (output or b"").decode("utf-8", errors="replace") + stuck) from None
        text = output.decode("utf-8", errors="replace")
        if process.returncode:
            raise RuntimeError(f"{Path(args[0]).name if isinstance(args, list) else 'installer'} "
                               f"exited {process.returncode}: {text[-8000:]}")
        return text


def download(tag, name, root, report, prerelease_ok=False):
    version(tag)
    metadata = json.loads(run(["gh", "release", "view", tag, "--repo", REPO,
                               "--json", "tagName,isDraft,isPrerelease,assets"]))
    require_stable(tag, metadata, prerelease_ok)
    directory = root / tag
    directory.mkdir(exist_ok=True)

    def fetch(asset_name):
        matches = [asset for asset in metadata["assets"] if asset["name"] == asset_name]
        if len(matches) != 1:
            raise ValueError(f"Expected one exact release asset: {asset_name}")
        run(["gh", "release", "download", tag, "--repo", REPO, "--pattern", asset_name,
             "--dir", str(directory)], timeout=600)
        path = directory / asset_name
        return path, verify_asset(path, matches[0])

    path, sha = fetch(name)
    sidecar, _ = fetch(name + ".sha256")
    warning = check_sidecar(sidecar.read_text(encoding="utf-8"), name, sha)
    if warning:
        print(f"::warning::{tag}: {warning}", flush=True)
        report["warnings"].append(f"{tag}: {warning}")
    report["artifacts"].append({"tag": tag, "name": name, "sha256": sha,
                                "bytes": path.stat().st_size})
    return path


def smoke(executable, label, evidence, report):
    # No model calls: the packaged smoke entry point starts its bundled stub backend.
    env = dict(os.environ)
    for key in list(env):
        if key.endswith("API_KEY") or key in ("GH_TOKEN", "GITHUB_TOKEN", "ELECTRON_RUN_AS_NODE"):
            env.pop(key)
    try:
        output = run([str(executable), "--smoke"], timeout=300, env=env, diagnose=True)
    except TimedOut as error:
        # Keep what a hung launch printed: it is the only record of where it stopped.
        (evidence / f"{label}.log").write_text(error.output, encoding="utf-8")
        if keychain_prompt(error.output):
            raise RuntimeError(
                f"{label}: macOS asked for permission to read Supra's keychain item and nobody can "
                "answer on a runner. The item was made by the previous release, and an ad-hoc "
                "signature changes with every build, so a user sees this prompt after every update "
                "and the app waits on it.") from error
        raise
    (evidence / f"{label}.log").write_text(output, encoding="utf-8")
    if "SMOKE OK: backend=bundled" not in output:
        raise RuntimeError(f"{label}: successful process exit without bundled-backend proof")
    report["checks"].append(label)
    return output


#: From this release on, a Windows install outside the user profile and Program
#: Files is private to the person installing (Supra's desktop/build/installer.nsh,
#: security audit w2h02). This check installs into RUNNER_TEMP, outside the
#: profile, so it runs that hook; 0.32.5's attempt left every file unreadable.
PRIVATE_FOLDER_FROM = (0, 32, 7)
#: Who may not be let into a private install folder, by name and by SID.
BROAD_GROUPS = ("BUILTIN\\Users", "NT AUTHORITY\\Authenticated Users", "Everyone",
                "*S-1-5-32-545", "*S-1-5-11", "*S-1-1-0")


def private_folder_problems(folder_acl, exe_acl, user):
    """What is wrong with an install folder that should be private, from icacls
    output for the folder and for Supra.exe: [] when it is private and Supra.exe
    inherits the installing user's access."""
    problems = []
    for group in BROAD_GROUPS:
        # A whole entry, "BUILTIN\\Users:(...)" or "*S-1-5-11:(...)", never part
        # of another name or SID (S-1-5-113 is not S-1-5-11).
        name = re.escape(group.lstrip("*"))
        if re.search(rf"(?:^|[\s*]){name}:", folder_acl, re.IGNORECASE | re.MULTILINE):
            problems.append(f"the folder still lets {group} in")
    if "(i)" not in exe_acl.lower():
        problems.append("Supra.exe inherits nothing from its folder")
    if user and user.lower() not in exe_acl.lower():
        problems.append(f"Supra.exe gives {user} no access")
    return problems


def icacls(path):
    root = os.environ.get("SystemRoot") or "C:\\Windows"
    return run([str(Path(root) / "System32" / "icacls.exe"), str(path)])


def install_windows(tag, root, evidence, report, prerelease_ok=False, checked=False):
    installer = download(tag, f"Supra-Setup-{version(tag)}.exe", root, report, prerelease_ok)
    destination = root / "installed-supra"
    # NSIS /D must be LAST and unquoted, even when the path contains spaces.
    # https://nsis.sourceforge.io/Docs/Chapter3.html
    command = subprocess.list2cmdline([str(installer)]) + f" /S /currentuser /D={destination}"
    run(command, timeout=600)
    executable = destination / "Supra.exe"
    if not executable.is_file():
        raise RuntimeError("NSIS did not install Supra at the requested isolated destination")
    escaped = str(executable).replace("'", "''")
    installed_version = run(["pwsh", "-NoProfile", "-Command",
                             f"(Get-Item -LiteralPath '{escaped}').VersionInfo.ProductVersion"]).strip()
    if not windows_version_matches(installed_version, tag):
        raise RuntimeError(f"Installed version {installed_version!r} does not match {tag}")
    if checked and version_key(tag) >= PRIVATE_FOLDER_FROM:
        folder_acl, exe_acl = icacls(destination), icacls(executable)
        (evidence / f"{tag}-install-folder-acl.txt").write_text(
            f"{destination}\n{folder_acl}\n{executable}\n{exe_acl}\n", encoding="utf-8")
        problems = private_folder_problems(folder_acl, exe_acl, run(["whoami"]).strip())
        if problems:
            raise RuntimeError(f"{tag}: the install folder is not private: " + "; ".join(problems))
        report["checks"].append(f"{tag}-install-folder-private")
    output = smoke(executable, f"{tag}-installed-start", evidence, report)
    return executable, output


def install_mac(tag, root, evidence, report, prerelease_ok=False, checked=False):
    arch = {"arm64": "arm64", "x86_64": "x64"}[platform.machine()]
    dmg = download(tag, f"Supra-Setup-Mac-{arch}.dmg", root, report, prerelease_ok)
    run(["hdiutil", "verify", str(dmg)])
    mount = root / "mounted"
    app = root / "installed" / "Supra.app"
    app.parent.mkdir(exist_ok=True)
    if app.exists():
        # An upgrade: replace the app the way dragging the new one into
        # Applications does. The user's data lives outside the bundle.
        shutil.rmtree(app)
    run(["hdiutil", "attach", str(dmg), "-readonly", "-nobrowse", "-mountpoint", str(mount)])
    try:
        copy_out_of_image(mount / "Supra.app", app)
    finally:
        run(["hdiutil", "detach", str(mount)])
    with (app / "Contents/Info.plist").open("rb") as source:
        info = plistlib.load(source)
    if info["CFBundleShortVersionString"] != version(tag) or info["CFBundleIdentifier"] != "dev.silviaai.supra":
        raise RuntimeError("Installed Mac application identity/version mismatch")
    executable = app / "Contents/MacOS/Supra"
    binary = run(["lipo", "-archs", str(executable)]).strip()
    if binary != platform.machine():
        raise RuntimeError(f"Expected native executable, got {binary}")
    for launch in range(2):
        run(["codesign", "--verify", "--deep", "--strict", str(app)])
        output = smoke(executable, f"{tag}-installed-start-{launch + 1}", evidence, report)
    run(["codesign", "--verify", "--deep", "--strict", str(app)])
    report["checks"].append("bundle-seal-preserved-after-two-installed-launches")
    return executable, output


# The terms version the app's own terms window records (desktop/main.js
# LEGAL_ACCEPTANCE_VERSION). A normal launch waits on that window until it is
# accepted; --smoke skips it, which is also why --smoke never runs the updater.
TERMS_VERSION = "1.3"


def accept_terms(user_data):
    """Record the terms as accepted in the app's settings, keeping the rest."""
    path = Path(user_data) / "settings.json"
    settings = {}
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            settings = loaded if isinstance(loaded, dict) else {}
        except ValueError:
            settings = {}
    settings["legalAcceptanceVersion"] = TERMS_VERSION
    path.write_text(json.dumps(settings), encoding="utf-8")


def updater_log_path(user_data, system):
    """Where Electron's app.getPath('logs') puts the updater's log."""
    user_data = Path(user_data)
    if system == "Darwin":
        return Path.home() / "Library" / "Logs" / user_data.name / "updater.log"
    return user_data / "logs" / "updater.log"


def offered_version(log_text):
    """The version a finished check offered, or None if the last finished
    check did not offer one. Read from the app's updater log: electron-updater
    logs "Found version X", and desktop/updater.js logs how each check ended."""
    endings = re.findall(r"check #\d+ completed ([\w-]+)", log_text)
    if not endings or endings[-1] != "update-available":
        return None
    found = re.findall(r"Found version (\S+)", log_text)
    return found[-1].split("+", 1)[0] if found else None


def stop_tree(process):
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], timeout=30, check=False,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.wait(timeout=30)


def updater_offers(executable, previous, tag, user_data, evidence, report, wait=360):
    """Launch the installed previous release the way a person does and wait
    for its own updater to offer `tag`. The first check runs 45 s after the
    backend is up; the launch is stopped as soon as a check has finished."""
    accept_terms(user_data)
    log = updater_log_path(user_data, platform.system())
    if log.exists():
        log.unlink()
    env = dict(os.environ)
    for key in list(env):
        if key.endswith("API_KEY") or key in ("GH_TOKEN", "GITHUB_TOKEN", "ELECTRON_RUN_AS_NODE"):
            env.pop(key)
    options = ({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt"
               else {"start_new_session": True})
    process = subprocess.Popen([str(executable)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               env=env, **options)
    text = ""
    try:
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            if log.is_file():
                text = log.read_text(encoding="utf-8", errors="replace")
            if re.search(r"check #\d+ completed", text) or process.poll() is not None:
                break
            time.sleep(5)
    finally:
        stop_tree(process)
    if log.is_file():
        text = log.read_text(encoding="utf-8", errors="replace")
    (evidence / f"{previous}-updater.log").write_text(text, encoding="utf-8")
    offered = offered_version(text)
    if offered != version(tag):
        raise RuntimeError(f"{previous}'s in-app updater did not offer {tag} (offered: {offered}); "
                           f"its updater log:\n{text[-4000:] or '(empty: no check ran)'}")
    report["checks"].append(f"{previous}-in-app-updater-offers-{tag}")
    found = re.findall(r"^.*(?:Found version|check #\d+ completed).*$", text, re.MULTILINE)
    # An annotation, so the result can be read from the run without its logs.
    print(f"::notice title=In-app updater::{previous} offered {offered}: " + " | ".join(found[-2:]), flush=True)


def main():
    require_hosted_runner(os.environ)
    tag = os.environ["RELEASE_TAG"]
    version(tag)
    previous = os.environ.get("PREVIOUS_TAG", "").strip()
    upgrade = os.environ.get("TEST_UPGRADE") == "true"
    updater = os.environ.get("TEST_UPDATER") == "true"
    before_promotion = os.environ.get("BEFORE_PROMOTION") == "true"
    require_updater_after_promotion(before_promotion, updater)
    if updater:
        latest = json.loads(run(["gh", "api", f"repos/{REPO}/releases/latest"]))["tag_name"]
        if latest != tag:
            raise ValueError(f"The updater test needs {tag} to be the latest release; it is {latest}")
    if (upgrade or updater) and not previous:
        previous = previous_stable(tag, json.loads(run(
            ["gh", "release", "list", "--repo", REPO, "--limit", "1000",
             "--json", "tagName,isDraft,isPrerelease"])))
    if upgrade or updater:
        require_upgrade_platform(platform.system(), previous, tag)
    evidence = Path("installed-evidence")
    evidence.mkdir(exist_ok=True)
    report = {"release": tag, "platform": platform.platform(),
              "before_promotion": before_promotion,
              "upgrade_from": previous if upgrade else None,
              "updater_from": previous if updater else None,
              "status": "failed", "artifacts": [], "checks": [], "warnings": [],
              "limitations": ["No interactive CAD/UI or updater download and restart handoff test",
                              "No trusted publisher or clean-device OS reputation proof",
                              "No paid model evaluation"]}
    try:
        root = Path(tempfile.mkdtemp(prefix="supra-install-", dir=os.environ["RUNNER_TEMP"]))
        if os.name == "nt":
            install = install_windows
        elif platform.system() == "Darwin":
            install = install_mac
        else:
            raise RuntimeError("Unsupported installation-test platform")
        if updater:
            # The previous release, as a person who has it installed would run
            # it, must find this one on its own: the in-app update notice is
            # the only way most people learn that a release exists.
            executable, output = install(previous, root, evidence, report)
            data = reported_data_dir(output, user_data_root())
            updater_offers(executable, previous, tag, data.parent, evidence, report)
            report["status"] = "passed"
            return
        if upgrade:
            # Install the older release, let it create its data directory, and
            # leave a marker there. Installing the new release over it must
            # keep the same directory and the marker: on Windows the NSIS
            # installer replaces the program, on a Mac the new app bundle
            # replaces the old one.
            _, output = install(previous, root, evidence, report)
            data = reported_data_dir(output, user_data_root())
            if not data.is_dir():
                raise RuntimeError(f"Baseline data directory does not exist: {data}")
            marker = data / "ci-preservation-marker.txt"
            marker.write_text("preserve-existing-project-data", encoding="utf-8")
        executable, output = install(tag, root, evidence, report, prerelease_ok=before_promotion, checked=True)
        if upgrade:
            if reported_data_dir(output, user_data_root()) != data:
                raise RuntimeError("New installation silently switched its data directory")
            if marker.read_text(encoding="utf-8") != "preserve-existing-project-data":
                raise RuntimeError("Replacing the installation did not preserve the profile marker")
            report["checks"].append("profile-marker-preserved-across-upgrade")
        if os.name == "nt":
            smoke(executable, f"{tag}-second-installed-start", evidence, report)
        report["status"] = "passed"
    except Exception as error:
        report["error"] = str(error)
        raise
    finally:
        rendered = json.dumps(report, indent=2)
        (evidence / "verification.json").write_text(rendered + "\n", encoding="utf-8")
        print(rendered, flush=True)
        if os.environ.get("GITHUB_STEP_SUMMARY"):
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
                summary.write("### Published installer verification\n\n```json\n" + rendered + "\n```\n")


if __name__ == "__main__":
    main()
