#!/usr/bin/env python3
"""Unit and zero-context leak tests for brand-socials/scripts/vault.py."""

from __future__ import annotations

import importlib.util
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
VAULT_SCRIPT = REPO_ROOT / "plugins" / "fatodono-founderkit" / "skills" / "brand-socials" / "scripts" / "vault.py"

spec = importlib.util.spec_from_file_location("brand_socials_vault", VAULT_SCRIPT)
assert spec and spec.loader
vault = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vault)


class PatternAndGeneratorTests(unittest.TestCase):
    def test_render_pattern_curly_and_angle_tokens(self) -> None:
        pw, uses_rand = vault.render_pattern(
            "<domain>!42<DOMAINFULLCAPITAL>",
            domain="https://www.instagram.com/accounts/emailsignup/",
            service="instagram",
            handle="@mybrand",
        )
        self.assertEqual(pw, "instagram!42INSTAGRAM")
        self.assertFalse(uses_rand)

    def test_render_pattern_extended_tokens_and_cctld(self) -> None:
        pw, uses_rand = vault.render_pattern(
            "{Domain}-{len}-{first}{last}-{rev}-{handle}",
            domain="example.co.uk",
            service="example",
            handle="AcmeApp",
        )
        self.assertEqual(pw, "Example-7-ee-elpmaxe-acmeapp")
        self.assertFalse(uses_rand)

    def test_render_pattern_random_tokens_flagged(self) -> None:
        pw, uses_rand = vault.render_pattern(
            "{domain}-{rand:6}-{rand_num:3}",
            domain="x.com",
            service="x",
        )
        self.assertTrue(uses_rand)
        parts = pw.split("-")
        self.assertEqual(parts[0], "x")
        self.assertEqual(len(parts[1]), 6)
        self.assertEqual(len(parts[2]), 3)
        self.assertTrue(parts[2].isdigit())

    def test_render_pattern_unknown_token_raises(self) -> None:
        with self.assertRaises(ValueError):
            vault.render_pattern("{domain}{bogus}", domain="x.com", service="x")

    def test_generate_password_classes_and_exclusions(self) -> None:
        pw = vault.generate_password(length=24, exclude_chars="!@#aA1")
        self.assertEqual(len(pw), 24)
        for ch in "!@#aA1":
            self.assertNotIn(ch, pw)
        self.assertTrue(any(c.islower() for c in pw))
        self.assertTrue(any(c.isupper() for c in pw))
        self.assertTrue(any(c.isdigit() for c in pw))
        self.assertTrue(any(c in vault.SAFE_SYMBOLS for c in pw))

    def test_generate_password_no_symbols(self) -> None:
        pw = vault.generate_password(length=16, no_symbols=True)
        self.assertEqual(len(pw), 16)
        self.assertTrue(pw.isalnum())


class ZeroLeakCLITests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.state_dir = Path(self.tmp.name) / "state"
        self.log_file = Path(self.tmp.name) / "browser_calls.jsonl"
        self.mock_browser = Path(self.tmp.name) / "mock-agent-browser"
        self.mock_browser.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, sys\n"
            "if os.environ.get('MOCK_FAIL_ECHO'):\n"
            "    sys.stderr.write('simulated error with args: ' + ' '.join(sys.argv[1:]) + '\\n')\n"
            "    raise SystemExit(1)\n"
            "with open(os.environ['MOCK_LOG_FILE'], 'a', encoding='utf-8') as fh:\n"
            "    fh.write(json.dumps(sys.argv[1:]) + '\\n')\n",
            encoding="utf-8",
        )
        os.chmod(self.mock_browser, 0o755)
        self.base_env = {
            **os.environ,
            "BRAND_SOCIALS_STATE_DIR": str(self.state_dir),
            "BRAND_SOCIALS_BROWSER_BIN": str(self.mock_browser),
            "MOCK_LOG_FILE": str(self.log_file),
        }

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_cli(self, *args: str, extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        env = {**self.base_env, **(extra_env or {})}
        return subprocess.run(
            [sys.executable, str(VAULT_SCRIPT), *args],
            capture_output=True,
            text=True,
            env=env,
        )

    def test_tty_guard_blocks_human_only_commands_for_agents(self) -> None:
        for cmd in (
            ("set-pattern", "--project", "acme"),
            ("reveal", "--project", "acme"),
            ("export-csv", "--project", "acme", "--out", str(Path(self.tmp.name) / "out.csv")),
        ):
            res = self.run_cli(*cmd)
            self.assertEqual(res.returncode, 2, f"Expected exit 2 for {cmd}, got {res.returncode}: {res.stderr}")
            self.assertIn("human-only", res.stderr.lower())

    def test_random_fill_persists_fills_confirm_and_never_leaks(self) -> None:
        r_init = self.run_cli(
            "init",
            "--project", "acme",
            "--backend", "local",
            "--mode", "random",
            "--email", "founder@private-example.com",
            "--display-name", "Acme App",
            "--handle", "@acmeapp",
        )
        self.assertEqual(r_init.returncode, 0, r_init.stderr)

        r_fill = self.run_cli(
            "fill",
            "--project", "acme",
            "--service", "x",
            "--domain", "x.com",
            "--selector", "@e5",
            "--confirm-selector", "@e6",
            "--session", "acme-socials",
            "--url", "https://x.com/acmeapp",
        )
        self.assertEqual(r_fill.returncode, 0, r_fill.stderr)
        payload = json.loads(r_fill.stdout)
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["stored"])
        self.assertFalse(payload["reused"])
        self.assertEqual(payload["length"], 20)

        # Read the real saved password from the local vault file directly in the test
        vault_file = self.state_dir / "acme" / "vault.json"
        self.assertEqual(stat.S_IMODE(vault_file.stat().st_mode), 0o600)
        saved_pw = json.loads(vault_file.read_text(encoding="utf-8"))["entries"]["x"]["password"]
        self.assertEqual(len(saved_pw), 20)

        # Password MUST NOT appear in stdout, stderr, or state.json
        self.assertNotIn(saved_pw, r_fill.stdout)
        self.assertNotIn(saved_pw, r_fill.stderr)
        state_text = (self.state_dir / "acme" / "state.json").read_text(encoding="utf-8")
        self.assertNotIn(saved_pw, state_text)

        # Mock browser received exact fill calls with --auto-connect (default) and identical password
        calls = [json.loads(line) for line in self.log_file.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(
            calls,
            [
                ["--session", "acme-socials", "--auto-connect", "fill", "@e5", "--", saved_pw],
                ["--session", "acme-socials", "--auto-connect", "fill", "@e6", "--", saved_pw],
            ],
        )

        # Second fill reuses the same password without regenerating
        r_reuse = self.run_cli(
            "fill",
            "--project", "acme",
            "--service", "x",
            "--domain", "x.com",
            "--selector", "@e5",
            "--session", "acme-socials",
        )
        self.assertEqual(r_reuse.returncode, 0, r_reuse.stderr)
        self.assertTrue(json.loads(r_reuse.stdout)["reused"])
        self.assertNotIn(saved_pw, r_reuse.stdout)

        # Regenerate produces a brand new password
        r_regen = self.run_cli(
            "fill",
            "--project", "acme",
            "--service", "x",
            "--domain", "x.com",
            "--selector", "@e5",
            "--session", "acme-socials",
            "--regenerate",
        )
        self.assertEqual(r_regen.returncode, 0, r_regen.stderr)
        new_pw = json.loads(vault_file.read_text(encoding="utf-8"))["entries"]["x"]["password"]
        self.assertNotEqual(new_pw, saved_pw)
        self.assertNotIn(new_pw, r_regen.stdout)

    def test_pattern_fill_and_error_redaction(self) -> None:
        self.assertEqual(
            self.run_cli("init", "--project", "acme", "--backend", "local", "--mode", "pattern", "--backup-pattern").returncode,
            0,
        )
        # Seed pattern directly into local vault (simulating human set-pattern)
        vault_file = self.state_dir / "acme" / "vault.json"
        vault_file.write_text(json.dumps({"entries": {}, "pattern": "<domain>#99<DOMAINFULLCAPITAL>"}), encoding="utf-8")

        r_has = self.run_cli("has-pattern", "--project", "acme")
        self.assertEqual(r_has.returncode, 0)
        self.assertTrue(json.loads(r_has.stdout)["has_pattern"])
        self.assertNotIn("#99", r_has.stdout)

        r_fill = self.run_cli(
            "fill",
            "--project", "acme",
            "--service", "instagram",
            "--domain", "instagram.com",
            "--selector", "@e9",
            "--session", "acme-socials",
        )
        self.assertEqual(r_fill.returncode, 0, r_fill.stderr)
        expected = "instagram#99INSTAGRAM"
        self.assertNotIn(expected, r_fill.stdout)
        self.assertNotIn(expected, r_fill.stderr)

        calls = [json.loads(line) for line in self.log_file.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(calls[-1], ["--session", "acme-socials", "--auto-connect", "fill", "@e9", "--", expected])

        # Even when agent-browser errors and echoes argv, the secret MUST be redacted
        r_err = self.run_cli(
            "fill",
            "--project", "acme",
            "--service", "instagram",
            "--domain", "instagram.com",
            "--selector", "@e9",
            extra_env={"MOCK_FAIL_ECHO": "1"},
        )
        self.assertEqual(r_err.returncode, 1)
        self.assertNotIn(expected, r_err.stderr)
        self.assertIn("[REDACTED]", r_err.stderr)

    def test_cdp_and_chrome_browser_modes(self) -> None:
        self.assertEqual(
            self.run_cli(
                "init",
                "--project", "cdpproj",
                "--backend", "local",
                "--mode", "random",
                "--browser-mode", "cdp",
                "--cdp", "9222",
            ).returncode,
            0,
        )
        self.assertEqual(
            self.run_cli(
                "fill",
                "--project", "cdpproj",
                "--service", "x",
                "--domain", "x.com",
                "--selector", "@e2",
                "--session", "cdpproj-socials",
            ).returncode,
            0,
        )
        saved_pw = json.loads((self.state_dir / "cdpproj" / "vault.json").read_text(encoding="utf-8"))["entries"]["x"]["password"]
        calls = [json.loads(line) for line in self.log_file.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(calls[-1], ["--session", "cdpproj-socials", "--cdp", "9222", "fill", "@e2", "--", saved_pw])

        # Chrome standalone executable mode omits --auto-connect and --cdp
        self.assertEqual(
            self.run_cli(
                "init",
                "--project", "chromeproj",
                "--backend", "local",
                "--mode", "random",
                "--browser-mode", "chrome",
            ).returncode,
            0,
        )
        self.assertEqual(
            self.run_cli(
                "fill",
                "--project", "chromeproj",
                "--service", "x",
                "--domain", "x.com",
                "--selector", "@e3",
                "--session", "chromeproj-socials",
            ).returncode,
            0,
        )
        saved_pw2 = json.loads((self.state_dir / "chromeproj" / "vault.json").read_text(encoding="utf-8"))["entries"]["x"]["password"]
        calls = [json.loads(line) for line in self.log_file.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(calls[-1], ["--session", "chromeproj-socials", "fill", "@e3", "--", saved_pw2])

    def test_export_md_strips_emails_vault_paths_and_passwords(self) -> None:
        self.assertEqual(
            self.run_cli(
                "init",
                "--project", "acme",
                "--backend", "local",
                "--mode", "random",
                "--email", "secret-founder@gmail.com",
                "--display-name", "Acme",
                "--handle", "acmeapp",
            ).returncode,
            0,
        )
        self.assertEqual(
            self.run_cli(
                "fill",
                "--project", "acme",
                "--service", "github",
                "--domain", "github.com",
                "--selector", "@e1",
                "--url", "https://github.com/acmeapp",
            ).returncode,
            0,
        )
        self.assertEqual(
            self.run_cli(
                "state-set",
                "--project", "acme",
                "--service", "github",
                "--category", "org-under-personal",
                "--status", "created",
                "--profile-completed", "true",
            ).returncode,
            0,
        )
        md_out = Path(self.tmp.name) / "social-accounts.md"
        r_md = self.run_cli("export-md", "--project", "acme", "--out", str(md_out))
        self.assertEqual(r_md.returncode, 0, r_md.stderr)

        md_text = md_out.read_text(encoding="utf-8")
        saved_pw = json.loads((self.state_dir / "acme" / "vault.json").read_text(encoding="utf-8"))["entries"]["github"]["password"]
        self.assertIn("https://github.com/acmeapp", md_text)
        self.assertIn("`@acmeapp`", md_text)
        self.assertIn("created", md_text)
        self.assertNotIn(saved_pw, md_text)
        self.assertNotIn("secret-founder@gmail.com", md_text)
        self.assertNotIn("vault.json", md_text)


if __name__ == "__main__":
    unittest.main()
