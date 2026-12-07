import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

from verify_installed_release import (TERMS_VERSION, CopyTimedOut, TimedOut, accept_terms, copy_out_of_image, check_sidecar, download, keychain_prompt,
                                      offered_version, previous_stable, updater_log_path,
                                      private_folder_problems, reported_data_dir, require_hosted_runner, require_stable,
                                      require_updater_after_promotion,
                                      require_upgrade_platform, run, verify_asset, version,
                                      windows_version_matches)


class InAppUpdater(unittest.TestCase):
    LOG_FOUND = (
        "2026-10-13T03:00:00.000Z [updater] check #1 started {\"manual\":false,\"currentVersion\":\"0.11.56\"}\n"
        "2026-10-13T03:00:01.000Z [updater] Found version 0.11.57+1013.6c5777a (url: Supra-Setup-0.11.57.exe)\n"
        "2026-10-13T03:00:01.000Z [updater] check #1 completed update-available\n"
        "2026-10-13T03:00:01.000Z [updater] phase checking -> available\n")

    def test_reads_the_offered_version_without_build_metadata(self):
        self.assertEqual(offered_version(self.LOG_FOUND), "0.11.57")

    def test_no_offer_when_the_check_found_nothing_failed_or_never_ran(self):
        not_found = ("[updater] check #1 started\n[updater] Update for version 0.11.57 is not available "
                     "(latest version: 0.11.57, downgrade is disallowed).\n[updater] check #1 completed update-not-available\n")
        failed = "[updater] check #1 started\n[updater] check failed (deadline): no answer\n[updater] check #1 completed deadline\n"
        for text in ("", not_found, failed, "[updater] Found version 0.11.57 (url: x)\n"):
            with self.subTest(text=text[:40]):
                self.assertIsNone(offered_version(text))

    def test_the_last_finished_check_decides(self):
        later = self.LOG_FOUND + "[updater] check #2 started\n[updater] check #2 completed update-not-available\n"
        self.assertIsNone(offered_version(later))

    def test_terms_are_accepted_without_losing_other_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            path.write_text(json.dumps({"theme": {"bg": "#fdf8f2"}}), encoding="utf-8")
            accept_terms(directory)
            settings = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(settings["legalAcceptanceVersion"], TERMS_VERSION)
            self.assertEqual(settings["theme"], {"bg": "#fdf8f2"})
            path.write_text("not json", encoding="utf-8")
            accept_terms(directory)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"legalAcceptanceVersion": TERMS_VERSION})

    def test_the_log_is_where_electron_puts_it(self):
        self.assertEqual(updater_log_path("C:/Users/r/AppData/Roaming/Supra", "Windows"),
                         Path("C:/Users/r/AppData/Roaming/Supra/logs/updater.log"))
        self.assertEqual(updater_log_path("/Users/r/Library/Application Support/Supra", "Darwin"),
                         Path.home() / "Library" / "Logs" / "Supra" / "updater.log")


class VerifierContracts(unittest.TestCase):
    def test_windows_versioninfo_reserved_component(self):
        for valid in ("0.11.5", "0.11.5.0"):
            self.assertTrue(windows_version_matches(valid, "v0.11.5"))
        for invalid in ("0.11.3.0", "0.11.5.1", "0.11.5.0.0", "0.11.5-rc.1"):
            self.assertFalse(windows_version_matches(invalid, "v0.11.5"))

    def test_stable_versions_only(self):
        self.assertEqual(version("v0.11.5"), "0.11.5")
        for invalid in ("main", "v1.2.3-rc.1", "v01.2.3", "../v1.2.3", "v1.2.3\n", "v1.2.3;whoami"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                version(invalid)

    def test_no_installation_on_personal_or_self_hosted_machines(self):
        for env in ({}, {"GITHUB_ACTIONS": "true", "RUNNER_ENVIRONMENT": "self-hosted"},
                    {"RUNNER_ENVIRONMENT": "github-hosted"},
                    {"GITHUB_ACTIONS": "true", "RUNNER_ENVIRONMENT": "github-hosted"}):
            with self.subTest(env=env), self.assertRaises(RuntimeError):
                require_hosted_runner(env)
        with tempfile.TemporaryDirectory() as directory:
            require_hosted_runner({"GITHUB_ACTIONS": "true", "RUNNER_ENVIRONMENT": "github-hosted",
                                   "RUNNER_TEMP": directory})

    def test_fail_closed_on_missing_wrong_digest_or_size(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.bin"
            path.write_bytes(b"test installer fixture")
            sha = hashlib.sha256(path.read_bytes()).hexdigest()
            valid = {"digest": "sha256:" + sha, "size": path.stat().st_size}
            self.assertEqual(verify_asset(path, valid), sha)
            for invalid in ({**valid, "size": 1}, {**valid, "digest": "sha256:" + "0" * 64},
                            {**valid, "digest": ""}, {"size": valid["size"]}):
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    verify_asset(path, invalid)

    def test_upgrade_starts_from_the_newest_older_stable_release(self):
        def release(tag, draft=False, pre=False):
            return {"tagName": tag, "isDraft": draft, "isPrerelease": pre}
        # GitHub lists by creation date, so an old draft can come first.
        listing = [release("v0.11.1", draft=True), release("v0.11.52"), release("v0.11.51", pre=True),
                   release("v0.11.9"), release("v0.11.50"), release("nightly"), release("v0.11.49")]
        self.assertEqual(previous_stable("v0.11.52", listing), "v0.11.50")
        self.assertEqual(previous_stable("v0.11.50", listing), "v0.11.49")
        self.assertEqual(previous_stable("v0.11.10", listing), "v0.11.9")
        for tag, releases in (("v0.11.9", listing), ("v0.11.52", [release("v0.11.52"), release("v0.11.53")]),
                              ("v0.11.52", [release("v0.11.51", draft=True)])):
            with self.subTest(tag=tag), self.assertRaisesRegex(ValueError, f"older than {tag}"):
                previous_stable(tag, releases)

    def test_refusal_names_the_release_and_why(self):
        stable = {"tagName": "v0.11.51", "isDraft": False, "isPrerelease": False}
        require_stable("v0.11.51", stable)
        for metadata, reason in (({**stable, "isPrerelease": True}, "v0.11.51 is a pre-release"),
                                 ({**stable, "isDraft": True}, "v0.11.51 is a draft"),
                                 ({**stable, "tagName": "v0.11.50"}, "GitHub returned v0.11.50")):
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                require_stable("v0.11.51", metadata)

    def test_a_pre_release_is_installed_only_when_it_is_checked_before_promotion(self):
        stable = {"tagName": "v0.11.51", "isDraft": False, "isPrerelease": False}
        pre = {**stable, "isPrerelease": True}
        require_stable("v0.11.51", pre, prerelease_ok=True)
        require_stable("v0.11.51", stable, prerelease_ok=True)
        with self.assertRaisesRegex(ValueError, "only before promotion"):
            require_stable("v0.11.51", pre)
        # A draft is never installed, and the tag must still be the one asked for.
        for metadata, reason in (({**pre, "isDraft": True}, "is a draft"),
                                 ({**stable, "isDraft": True}, "is a draft"),
                                 ({**pre, "tagName": "v0.11.50"}, "GitHub returned v0.11.50")):
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                require_stable("v0.11.51", metadata, prerelease_ok=True)

    def test_the_updater_test_waits_for_promotion(self):
        require_updater_after_promotion(False, True)
        require_updater_after_promotion(True, False)
        with self.assertRaisesRegex(ValueError, "runs after promotion"):
            require_updater_after_promotion(True, True)

    def test_only_the_release_being_checked_may_be_a_pre_release(self):
        # The release an upgrade starts from is installed with the stable-only
        # default; only the checked release is passed prerelease_ok.
        source = (Path(__file__).parent / "verify_installed_release.py").read_text(encoding="utf-8")
        main = source[source.index("def main():"):]
        self.assertIn("install(tag, root, evidence, report, prerelease_ok=before_promotion, checked=True)", main)
        for call in ("install(previous, root, evidence, report)",):
            self.assertIn(call, main)
        self.assertNotIn("install(previous, root, evidence, report, prerelease_ok", main)

    # icacls output as a Windows runner prints it (verify-installed-release, 2026-11-17).
    PRIVATE_FOLDER = ("D:\\a\\_temp\\supra-install-x\\installed-supra BUILTIN\\Administrators:(OI)(CI)(F)\n"
                      "    NT AUTHORITY\\SYSTEM:(OI)(CI)(F)\n    runnervm\\runneradmin:(OI)(CI)(F)\n")
    INHERITED_EXE = ("D:\\a\\_temp\\supra-install-x\\installed-supra\\Supra.exe BUILTIN\\Administrators:(I)(F)\n"
                     "    NT AUTHORITY\\SYSTEM:(I)(F)\n    runnervm\\runneradmin:(I)(F)\n")

    def test_a_private_install_folder_passes(self):
        self.assertEqual(private_folder_problems(self.PRIVATE_FOLDER, self.INHERITED_EXE, "runnervm\\runneradmin"), [])

    def test_a_folder_that_still_takes_the_drives_permissions_is_named(self):
        drive = self.PRIVATE_FOLDER + "    BUILTIN\\Users:(I)(OI)(CI)(RX)\n    NT AUTHORITY\\Authenticated Users:(I)(M)\n"
        problems = private_folder_problems(drive, self.INHERITED_EXE, "runnervm\\runneradmin")
        self.assertEqual(problems, ["the folder still lets BUILTIN\\Users in",
                                    "the folder still lets NT AUTHORITY\\Authenticated Users in"])

    def test_a_group_is_matched_whole(self):
        # "Local account" (S-1-5-113) is not Authenticated Users (S-1-5-11).
        local = self.PRIVATE_FOLDER + "    *S-1-5-113:(OI)(CI)(RX)\n"
        self.assertEqual(private_folder_problems(local, self.INHERITED_EXE, "runnervm\\runneradmin"), [])
        sid = self.PRIVATE_FOLDER + "    *S-1-5-11:(OI)(CI)(RX)\n"
        self.assertEqual(private_folder_problems(sid, self.INHERITED_EXE, "runnervm\\runneradmin"),
                         ["the folder still lets *S-1-5-11 in"])

    def test_the_locked_files_of_0_32_5_are_named(self):
        # 0.32.5: the folder had its three grants and Supra.exe had none.
        locked = "D:\\a\\_temp\\supra-install-x\\installed-supra\\Supra.exe \nSuccessfully processed 1 files\n"
        problems = private_folder_problems(self.PRIVATE_FOLDER, locked, "runnervm\\runneradmin")
        self.assertIn("Supra.exe inherits nothing from its folder", problems)
        self.assertIn("Supra.exe gives runnervm\\runneradmin no access", problems)

    def test_upgrades_run_on_windows_and_mac_from_an_older_release(self):
        for system in ("Windows", "Darwin"):
            require_upgrade_platform(system, "v0.11.51", "v0.11.52")
        with self.assertRaisesRegex(ValueError, "Windows and macOS only"):
            require_upgrade_platform("Linux", "v0.11.51", "v0.11.52")
        for previous in ("v0.11.52", "v0.11.53", "v0.12.0"):
            with self.subTest(previous=previous), self.assertRaisesRegex(ValueError, "strictly older"):
                require_upgrade_platform("Darwin", previous, "v0.11.52")

    def test_the_data_directory_comes_from_the_launch_and_stays_in_user_data(self):
        with tempfile.TemporaryDirectory() as home:
            data = Path(home) / "Supra" / "data"
            output = f"[supra] backend: BUNDLED runtime at /x\n[supra] data dir: {data}\nSMOKE OK: backend=bundled\n"
            self.assertEqual(reported_data_dir(output, home), data.resolve())
            with self.assertRaisesRegex(RuntimeError, "did not report"):
                reported_data_dir("SMOKE OK: backend=bundled\n", home)
            with tempfile.TemporaryDirectory() as elsewhere, self.assertRaisesRegex(RuntimeError, "Unexpected"):
                reported_data_dir(f"[supra] data dir: {Path(elsewhere) / 'data'}\n", home)

    def test_a_command_killed_at_its_limit_keeps_what_it_printed(self):
        script = "import sys, time; print('[supra] data dir: /x', flush=True); time.sleep(30)"
        with self.assertRaises(TimedOut) as caught:
            run([sys.executable, "-c", script], timeout=2)
        self.assertIn("[supra] data dir: /x", caught.exception.output)
        self.assertIn("timed out after 2 s", str(caught.exception))

    def test_a_slow_copy_out_of_the_disk_image_gets_its_own_limit_and_names_the_runner(self):
        calls = []

        def slow(args, timeout=300, env=None, diagnose=False):
            calls.append((args, timeout))
            raise TimedOut(Path(args[0]).name, timeout, "copying...")

        source, destination = Path("/Volumes/x/Supra.app"), Path("/tmp/installed/Supra.app")
        with mock.patch("verify_installed_release.run", side_effect=slow):
            with self.assertRaises(CopyTimedOut) as caught:
                copy_out_of_image(source, destination)
        (args, timeout), = calls
        # str(), not a literal: the unit tests run on the Windows jobs too,
        # where a Path is written with backslashes.
        self.assertEqual(args, ["ditto", str(source), str(destination)])
        self.assertGreater(timeout, 300)
        message = str(caught.exception)
        self.assertIn(f"did not finish in {timeout} s", message)
        self.assertIn("this is the runner's disk, not the installer", message)
        self.assertIn("copying...", caught.exception.output)
        self.assertIsInstance(caught.exception, TimedOut)

    def test_a_copy_out_of_the_disk_image_that_finishes_reports_its_time(self):
        with mock.patch("verify_installed_release.run", return_value=""):
            took = copy_out_of_image(Path("/Volumes/x/Supra.app"), Path("/tmp/installed/Supra.app"))
        self.assertGreaterEqual(took, 0)

    def test_a_launch_waiting_on_a_keychain_prompt_is_named(self):
        # Shaped like the v0.11.51 to v0.11.52 upgrade run on macos-15.
        stack = "+ 2315 SecItemCopyMatching  (in Security) + 392\n+ 2315 mach_msg  (in libsystem_kernel.dylib)\n"
        prompt = "--- SecurityAgent (exit 0) ---\n7695 SecurityAgent\n\n--- stack sample (exit 0) ---\n" + stack
        self.assertTrue(keychain_prompt(prompt))
        no_agent = "--- SecurityAgent (exit 1) ---\n\n--- stack sample (exit 0) ---\n" + stack
        self.assertFalse(keychain_prompt(no_agent))
        other_hang = "--- SecurityAgent (exit 0) ---\n7695 SecurityAgent\n--- stack sample (exit 0) ---\n+ 9 poll\n"
        self.assertFalse(keychain_prompt(other_hang))

    def test_only_app_launches_are_sampled_when_they_hang(self):
        script = "import time; time.sleep(30)"
        with mock.patch("verify_installed_release.where_it_is_stuck", return_value="\n--- sampled ---") as sampled:
            with self.assertRaises(TimedOut) as plain:
                run([sys.executable, "-c", script], timeout=1)
            sampled.assert_not_called()
            self.assertNotIn("sampled", plain.exception.output)
            with self.assertRaises(TimedOut) as launch:
                run([sys.executable, "-c", script], timeout=1, diagnose=True)
            sampled.assert_called_once()
            self.assertIn("--- sampled ---", launch.exception.output)

    def test_the_published_checksum_file_matches_and_names_the_download(self):
        sha = "ab" * 32
        dmg = "Supra-Setup-Mac-arm64.dmg"
        self.assertIsNone(check_sidecar(f"{sha}  Supra-Setup-0.11.52.exe\n", "Supra-Setup-0.11.52.exe", sha))
        self.assertIsNone(check_sidecar(f"{sha} *{dmg}\r\n", dmg, sha))
        # Shaped like every Mac .sha256 up to v0.11.52: right hash, runner path in front.
        warning = check_sidecar(f"{sha}  source/desktop/dist/{dmg}\n", dmg, sha)
        self.assertIn("shasum -c", warning)
        for text, reason in ((f"{'cd' * 32}  {dmg}\n", "hashes to"),
                             (f"{sha}  Supra-Setup-Mac-x64.dmg\n", "not Supra-Setup-Mac-arm64.dmg"),
                             (f"{sha}  {dmg}\n{sha}  {dmg}\n", "one"), ("", "one"),
                             (f"{sha.upper()}  {dmg}\n", "one")):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, reason):
                check_sidecar(text, dmg, sha)

    def test_an_installer_is_only_used_after_its_checksum_file_checks_out(self):
        name = "Supra-Setup-Mac-arm64.dmg"
        installer = b"test installer fixture"
        sha = hashlib.sha256(installer).hexdigest()

        def attempt(sidecar):
            files = {name: installer}
            if sidecar is not None:
                files[name + ".sha256"] = sidecar
            assets = [{"name": n, "size": len(b), "digest": "sha256:" + hashlib.sha256(b).hexdigest()}
                      for n, b in files.items()]
            metadata = {"tagName": "v0.11.52", "isDraft": False, "isPrerelease": False, "assets": assets}

            def gh(args, timeout=300, env=None, diagnose=False):
                if args[:3] == ["gh", "release", "view"]:
                    return json.dumps(metadata)
                pattern = args[args.index("--pattern") + 1]
                (Path(args[args.index("--dir") + 1]) / pattern).write_bytes(files[pattern])
                return ""

            report = {"artifacts": [], "warnings": []}
            with tempfile.TemporaryDirectory() as root, mock.patch("verify_installed_release.run", gh):
                path = download("v0.11.52", name, Path(root), report)
                self.assertEqual(path.name, name)
            return report

        self.assertEqual(attempt(f"{sha}  {name}\n".encode())["warnings"], [])
        self.assertEqual(len(attempt(f"{sha}  source/desktop/dist/{name}\n".encode())["warnings"]), 1)
        with self.assertRaisesRegex(ValueError, "hashes to"):
            attempt(f"{'0' * 64}  {name}\n".encode())
        with self.assertRaisesRegex(ValueError, "one exact release asset: Supra-Setup-Mac-arm64.dmg.sha256"):
            attempt(None)


if __name__ == "__main__":
    unittest.main()
