"""Where a limited build spends its time, run with the installed Supra's own
Python (the plugin smoke test starts it on Windows). Each step is timed and
printed as one JSON line, so a hang shows as the last line printed.

1. the interpreter alone, 2. importing Supra's sandbox, 3. a child Python
started the way the limited runner starts it, without and with the Windows
job object, 4. a small part built by LimitedSandboxRunner, without and with
the job object. No model call, nothing written outside Supra's own folders.
No em-dashes in this file (house rule).
"""

import json
import os
import subprocess
import sys
import time

BOX = "import cadquery as cq\n\n\ndef build(params):\n    return cq.Workplane('XY').box(20, 10, 5)\n"


def say(step, started, **more):
    print(json.dumps({"step": step, "seconds": round(time.monotonic() - started, 2), **more}), flush=True)


def child(cmd, job, env, cwd, no_window=False):
    from silvia.sandbox import limits

    started = time.monotonic()
    flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if no_window else {}
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, cwd=cwd,
                            **flags)
    handle = limits._windows_job(proc, limits.JobLimits()) if job else None
    try:
        out, err = proc.communicate(timeout=150)
        return {"exit": proc.returncode, "out": out[-400:], "err": err[-1500:],
                "seconds": round(time.monotonic() - started, 2), "job": handle is not None}
    except subprocess.TimeoutExpired:
        proc.kill()
        out, err = proc.communicate()
        return {"exit": "timeout", "out": out[-400:], "err": err[-1500:], "job": handle is not None}


def main():
    t = time.monotonic()
    say("interpreter", t, executable=sys.executable, version=sys.version)
    t = time.monotonic()
    from silvia.config import settings
    from silvia.sandbox import limits
    from silvia.sandbox.runner import _subprocess_env
    say("import silvia.sandbox", t)

    work = settings.sandbox_workdir / "probe"
    work.mkdir(parents=True, exist_ok=True)
    env = _subprocess_env(work)
    import ctypes

    say("this probe has a console", time.monotonic(), console=bool(ctypes.windll.kernel32.GetConsoleWindow()))
    for job, no_window in ((False, False), (True, False), (True, True)):
        t = time.monotonic()
        result = child([sys.executable, "-c", "print('child up')"], job, env, str(work), no_window)
        say(f"bare child, job={job}, no_window={no_window}", t, **result)
    for job in (False, True):
        t = time.monotonic()
        result = child([sys.executable, "-c", "import silvia.sandbox; print('silvia up')"], job, env, str(work))
        say(f"child importing silvia, job={job}", t, **result)
        t = time.monotonic()
        result = child([sys.executable, "-c", "import cadquery; print('cadquery up')"], job, env, str(work))
        say(f"child importing cadquery, job={job}", t, **result)

    real_job = limits._windows_job

    # Two builds at once, as two agents' packages run (the smoke test's case).
    import threading

    results = {}

    def build(name):
        results[name] = limits.LimitedSandboxRunner().run(BOX, {}, str(work / f"pair-{name}"))

    t = time.monotonic()
    threads = [threading.Thread(target=build, args=(n,)) for n in ("a", "b")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(400)
    say("two LimitedSandboxRunner builds at once", t,
        results={k: {"ok": v.ok, "error": v.error, "stderr": (v.stderr or "")[-600:]} for k, v in results.items()},
        unfinished=[n for n, th in zip("ab", threads) if th.is_alive()])

    for job in (False, True):
        limits._windows_job = real_job if job else (lambda proc, lim: None)
        t = time.monotonic()
        built = limits.LimitedSandboxRunner().run(BOX, {}, str(work / f"build-{job}"))
        say(f"LimitedSandboxRunner box, job={job}", t, ok=built.ok, error=built.error,
            stderr=(built.stderr or "")[-1500:])


if __name__ == "__main__":
    main()
