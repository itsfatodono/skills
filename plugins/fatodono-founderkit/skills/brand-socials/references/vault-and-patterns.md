# Vault, Patterns & Password Recovery

Consult this file during Phase 0 (vault & password mode setup), Phase 2 (filling password fields or handling password rejections), and Phase 4 (giving the user retrieval commands).

## 1. Blind-Password Operational Checks

In addition to the guardrails in `SKILL.md`:
- Keep `agent-browser` away from `get value` on password inputs, "Show password" eye-icon toggles, and screenshots while a password is visible.
- If a user accidentally pastes a secret or pattern in chat, acknowledge without repeating it and direct them to rotate it or enter it via `set-pattern`.
- `scripts/vault.py` enforces an interactive TTY check on `set-pattern`, `reveal`, and `export-csv`; never attempt to invoke them from an agent shell.

## 2. Vault Backends & Phase 0 Choice Menu

Run `detect` first to inspect what is installed and ready on this machine:

```bash
python3 <skill-dir>/scripts/vault.py detect
```

Always present **all five** options to the user with their live `detect` status inline (`ready`, `not installed`, or `locked / sign-in needed`) so the user can pick freely — including CSV export and Pattern mode:

| # | Option shown to user | `vault.py init` flags | How the user accesses passwords |
| --- | --- | --- | --- |
| 1 | **OS Keychain** — random passwords | `--backend keychain --mode random` | Stored in macOS Keychain / Linux Secret Service (`fatodono-brand-socials:<project>`), plus human-only `reveal` / `export-csv` |
| 2 | **Local off-repo vault + CSV export** — random passwords | `--backend local --mode random` | Saved in `~/.local/state/fatodono-brand-socials/<project>/vault.json` (`chmod 600`); human-only `export-csv` produces a ready-to-import CSV for Apple Passwords, Chrome, 1Password, or Bitwarden (and `reveal` displays them in terminal) |
| 3 | **1Password (`op` CLI)** — random passwords | `--backend 1password --mode random` | Saved directly as Login items tagged `brand-socials` and `<project>` (requires `op` signed in) |
| 4 | **Bitwarden (`bw` CLI)** — random passwords | `--backend bitwarden --mode random` | Saved directly as Login items named `brand-socials/<project>/<service>` (requires `bw` unlocked with `BW_SESSION`) |
| 5 | **Pattern mode (TTY-only)** — deterministic rule | `--backend <chosen> --mode pattern [--backup-pattern]` | User enters rule in their own terminal via `set-pattern`; optionally backs up derived passwords to options 1–4 (and CSV export) |

Initialize the user's choice:

```bash
python3 <skill-dir>/scripts/vault.py init \
  --project <slug> \
  --backend <1password|bitwarden|keychain|local> \
  --mode <random|pattern> \
  --browser-mode <auto-connect|cdp|chrome> \
  --cdp 9222 \                  # only when --browser-mode cdp
  --backup-pattern \            # include when user wants pattern passwords also backed up to the vault
  --email <email> \
  --display-name "<Brand Name>" \
  --handle <handle>
```

## 3. Pattern Mode (Human-Only Setup)

When the user selects **Pattern mode**, give them this exact command to run in their own interactive terminal (never run it for them):

```bash
python3 <skill-dir>/scripts/vault.py set-pattern --project <slug> --backend <backend>
```

Supported tokens (both `{token}` and `<token>` forms work; literal characters, symbols, and numbers are preserved verbatim):

| Token | Example for `instagram.com` (`handle=acme`) |
| --- | --- |
| `{domain}` / `<domain>` | `instagram` |
| `{DOMAIN}` / `<DOMAINFULLCAPITAL>` | `INSTAGRAM` |
| `{Domain}` | `Instagram` |
| `{host}` / `{HOST}` | `instagram.com` / `INSTAGRAM.COM` |
| `{service}` / `{SERVICE}` | `instagram` / `INSTAGRAM` |
| `{handle}` / `{HANDLE}` | `acme` / `ACME` |
| `{len}` | `9` (length of `{domain}`) |
| `{first}` / `{FIRST}` | `i` / `I` |
| `{last}` / `{LAST}` | `m` / `M` |
| `{rev}` / `{REV}` | `margatsni` / `MARGATSNI` |
| `{rand:4}` / `{rand_num:2}` | random alphanumeric/digits (auto-enables vault backup) |

After the user says they set the pattern, verify without reading it:

```bash
python3 <skill-dir>/scripts/vault.py has-pattern --project <slug>
```

## 4. Filling Password Fields

```bash
python3 <skill-dir>/scripts/vault.py fill \
  --project <slug> \
  --service <service> \
  --domain <domain> \
  --selector <@eN or CSS selector> \
  --confirm-selector <@eM> \     # optional, if the form has a Confirm Password field
  --session <slug>-socials \
  --handle <handle> \
  --email <email> \
  --url <profile-or-signup-url>
```

Behavior:
- **Idempotent reuse:** If a password was already stored for `(project, service)` (for example, filling a second-step confirm field or retrying a reloaded form), `fill` reuses it automatically unless `--regenerate` is passed.
- **Immediate persistence:** In `random` mode (or `pattern` mode with `--backup-pattern`), the password is saved to the vault *before* the browser form is submitted, so completing CAPTCHA/OTP never leaves the user locked out of a newly created account.

## 5. Handling Password Rejections

Some signup forms enforce strict rules (e.g., *"password cannot contain your username or site name"*, max length 16, or disallowed symbols).

1. Read the form's validation error message from `agent-browser snapshot`.
2. Tell the user which platform rejected the password and the exact rule it cited.
3. Offer the matching recovery:
   - **If in `pattern` mode** (most common when the site forbids the domain/handle inside the password): ask whether to switch just this service to a random vault-stored password (`--mode random --regenerate`) or let them update the pattern / type it manually in the browser.
   - **If in `random` mode** (max length or disallowed symbol): re-run `fill` with `--regenerate` plus `--length <max>`, `--no-symbols`, or `--exclude-chars "<bad>"`.

## 6. Human-Only Credential Retrieval

At the end of a run (especially for `local` or `keychain` backends), give the user the commands they can run in their own terminal whenever they want to inspect or import their passwords:

```bash
# View saved credentials in your terminal:
python3 <skill-dir>/scripts/vault.py reveal --project <slug>

# Export to a chmod-600 CSV (compatible with 1Password, Bitwarden, Apple Passwords, Chrome):
python3 <skill-dir>/scripts/vault.py export-csv --project <slug> --out ~/Downloads/<slug>-socials.csv
```
