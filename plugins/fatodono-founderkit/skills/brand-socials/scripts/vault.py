#!/usr/bin/env python3
"""Zero-context credential helper for brand-socials.

Generates or derives passwords in memory, stores them in the user's chosen vault
backend (1Password, Bitwarden, OS Keychain, or an off-repo chmod-600 local vault),
and fills browser password fields via `agent-browser` without ever printing a
password or pattern to stdout/stderr.

Human-only commands (`set-pattern`, `reveal`, `export-csv`) refuse to run outside
an interactive TTY so an agent cannot read or exfiltrate secrets into context.

Python 3 standard library only.
"""

from __future__ import annotations

import argparse
import base64
import csv
import datetime as dt
import getpass
import json
import os
import platform
import re
import secrets
import shutil
import socket
import stat
import string
import subprocess
import sys
from pathlib import Path
from typing import Any

SAFE_SYMBOLS = "!@#$%^&*()-_=+[]{}?"
PATTERN_KEY = "_pattern"
KEYCHAIN_PREFIX = "fatodono-brand-socials"
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")

TOKEN_RE = re.compile(r"\{([A-Za-z0-9_:]+)\}|<([A-Za-z0-9_:]+)>")


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9._-]+", "-", value.strip().lower()).strip("-")
    if not slug or not SLUG_RE.match(slug):
        raise ValueError(f"Invalid project/service identifier: {value!r}")
    return slug


def state_base_dir() -> Path:
    override = os.environ.get("BRAND_SOCIALS_STATE_DIR")
    if override:
        return Path(override).expanduser()
    xdg = os.environ.get("XDG_STATE_HOME")
    if xdg:
        return Path(xdg).expanduser() / "fatodono-brand-socials"
    return Path.home() / ".local" / "state" / "fatodono-brand-socials"


def project_dir(project: str) -> Path:
    p = state_base_dir() / slugify(project)
    p.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(p, 0o700)
    except OSError:
        pass
    return p


def state_path(project: str) -> Path:
    return project_dir(project) / "state.json"


def local_vault_path(project: str) -> Path:
    return project_dir(project) / "vault.json"


def write_private_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, sort_keys=True)
            fh.write("\n")
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def load_state(project: str) -> dict[str, Any]:
    path = state_path(project)
    if not path.exists():
        return {
            "project": slugify(project),
            "backend": "local",
            "mode": "random",
            "backup_pattern": False,
            "email": "",
            "email_alias_mode": False,
            "display_name": "",
            "default_handle": "",
            "browser_mode": "auto-connect",
            "cdp": "",
            "accounts": {},
            "updated_at": utc_now(),
        }
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def save_state(project: str, state: dict[str, Any]) -> None:
    state["updated_at"] = utc_now()
    write_private_json(state_path(project), state)


def require_tty(command_name: str) -> None:
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        sys.stderr.write(
            f"Refused: `{command_name}` is human-only and requires an interactive terminal (TTY).\n"
            "Ask the user to run this command directly in their own terminal so secrets never enter agent context.\n"
        )
        raise SystemExit(2)


def normalize_domain_base(domain: str) -> tuple[str, str]:
    host = domain.strip().lower()
    host = re.sub(r"^https?://", "", host)
    host = host.split("/", 1)[0].split(":", 1)[0]
    if host.startswith("www."):
        host = host[4:]
    parts = [p for p in host.split(".") if p]
    if len(parts) >= 2:
        # Handle common multi-part ccTLDs like co.uk
        if len(parts) >= 3 and parts[-2] in {"co", "com", "org", "net"} and len(parts[-1]) == 2:
            base = parts[-3]
        else:
            base = parts[-2]
    elif parts:
        base = parts[0]
    else:
        raise ValueError(f"Invalid domain: {domain!r}")
    return base, host


def render_pattern(
    pattern: str,
    *,
    domain: str,
    service: str,
    handle: str = "",
) -> tuple[str, bool]:
    """Render a user password pattern for a target service.

    Returns (rendered_password, uses_random_tokens).
    """
    base, host = normalize_domain_base(domain)
    svc = service.strip().lower()
    hdl = handle.strip().lstrip("@")
    uses_random = False
    rng = secrets.SystemRandom()
    # Turkish casing for the ASCII-only DOMAINALLCAPITAL token: i -> İ.
    domain_all_capital_tr = base.replace("i", "İ").upper()

    mapping = {
        "domain": base,
        "DOMAIN": base.upper(),
        "DOMAINFULLCAPITAL": base.upper(),
        "DOMAINALLCAPITAL": domain_all_capital_tr,
        "Domain": base.capitalize(),
        "host": host,
        "HOST": host.upper(),
        "service": svc,
        "SERVICE": svc.upper(),
        "Service": svc.capitalize(),
        "handle": hdl.lower(),
        "HANDLE": hdl.upper(),
        "Handle": hdl.capitalize(),
        "len": str(len(base)),
        "first": base[0],
        "FIRST": base[0].upper(),
        "last": base[-1],
        "LAST": base[-1].upper(),
        "rev": base[::-1],
        "REV": base[::-1].upper(),
    }

    def replace(match: re.Match[str]) -> str:
        nonlocal uses_random
        token = match.group(1) or match.group(2)
        if token in mapping:
            return mapping[token]
        if token.startswith("rand:"):
            uses_random = True
            count = int(token.split(":", 1)[1])
            alphabet = string.ascii_letters + string.digits
            return "".join(rng.choice(alphabet) for _ in range(max(1, min(count, 64))))
        if token.startswith("rand_num:"):
            uses_random = True
            count = int(token.split(":", 1)[1])
            return "".join(rng.choice(string.digits) for _ in range(max(1, min(count, 32))))
        raise ValueError(f"Unknown pattern token: {token!r}")

    rendered = TOKEN_RE.sub(replace, pattern)
    if not rendered:
        raise ValueError("Rendered password is empty")
    return rendered, uses_random


def extract_pattern_tokens(pattern: str) -> list[str]:
    return [m.group(1) or m.group(2) for m in TOKEN_RE.finditer(pattern)]


def generate_password(
    length: int = 20,
    *,
    no_symbols: bool = False,
    exclude_chars: str = "",
) -> str:
    if length < 8 or length > 128:
        raise ValueError("Password length must be between 8 and 128")

    excluded = set(exclude_chars)
    lowers = [c for c in string.ascii_lowercase if c not in excluded]
    uppers = [c for c in string.ascii_uppercase if c not in excluded]
    digits = [c for c in string.digits if c not in excluded]
    symbols = [] if no_symbols else [c for c in SAFE_SYMBOLS if c not in excluded]

    groups = [g for g in (lowers, uppers, digits, symbols) if g]
    if not groups:
        raise ValueError("Excluded characters left no usable alphabet")

    rng = secrets.SystemRandom()
    chars = [rng.choice(g) for g in groups]
    pool = [c for g in groups for c in g]
    while len(chars) < length:
        chars.append(rng.choice(pool))
    rng.shuffle(chars)
    return "".join(chars)


# ---------------------------------------------------------------------------
# Vault backends
# ---------------------------------------------------------------------------


def detect_chrome() -> dict[str, Any]:
    os_name = platform.system().lower()
    candidates: list[str] = []
    if os_name == "darwin":
        candidates = [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            str(Path.home() / "Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
        ]
    elif os_name == "linux":
        for name in ("google-chrome", "google-chrome-stable"):
            found = shutil.which(name)
            if found:
                candidates.append(found)
    elif os_name == "windows":
        for env_key in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            base = os.environ.get(env_key)
            if base:
                candidates.append(str(Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe"))

    executable = next((p for p in candidates if Path(p).is_file()), None)

    cdp_9222_ready = False
    try:
        with socket.create_connection(("127.0.0.1", 9222), timeout=0.2):
            cdp_9222_ready = True
    except OSError:
        cdp_9222_ready = False

    return {
        "executable_path": executable,
        "cdp_9222_ready": cdp_9222_ready,
    }


def detect_backends() -> dict[str, Any]:
    os_name = platform.system().lower()

    op_path = shutil.which("op")
    op_ready = False
    if op_path:
        res = subprocess.run([op_path, "whoami"], capture_output=True, text=True)
        op_ready = res.returncode == 0

    bw_path = shutil.which("bw")
    bw_ready = False
    if bw_path:
        res = subprocess.run([bw_path, "status"], capture_output=True, text=True)
        if res.returncode == 0:
            try:
                bw_ready = json.loads(res.stdout).get("status") == "unlocked"
            except json.JSONDecodeError:
                bw_ready = False

    keychain_available = False
    keychain_tool = None
    if os_name == "darwin" and shutil.which("security"):
        keychain_available = True
        keychain_tool = "macos-security"
    elif os_name == "linux" and shutil.which("secret-tool"):
        keychain_available = True
        keychain_tool = "linux-secret-tool"

    ab_path = shutil.which("agent-browser")
    ab_version = None
    if ab_path:
        res = subprocess.run([ab_path, "--version"], capture_output=True, text=True)
        if res.returncode == 0:
            ab_version = (res.stdout or res.stderr).strip().splitlines()[0]

    return {
        "agent_browser": {
            "installed": bool(ab_path),
            "version": ab_version,
        },
        "chrome": detect_chrome(),
        "backends": {
            "1password": {"installed": bool(op_path), "ready": op_ready},
            "bitwarden": {"installed": bool(bw_path), "ready": bw_ready},
            "keychain": {"installed": keychain_available, "ready": keychain_available, "tool": keychain_tool},
            "local": {"installed": True, "ready": True, "path_pattern": str(state_base_dir() / "<project>" / "vault.json")},
        },
    }


def _local_load(project: str) -> dict[str, Any]:
    path = local_vault_path(project)
    if not path.exists():
        return {"entries": {}, "pattern": None}
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _local_save(project: str, data: dict[str, Any]) -> None:
    write_private_json(local_vault_path(project), data)


def _keychain_service(project: str) -> str:
    return f"{KEYCHAIN_PREFIX}:{slugify(project)}"


def _keychain_set(project: str, account: str, secret: str) -> str:
    svc = _keychain_service(project)
    os_name = platform.system().lower()
    if os_name == "darwin":
        # Use `security -i` over stdin so the secret never appears in process argv.
        escaped_svc = svc.replace("\\", "\\\\").replace('"', '\\"')
        escaped_acc = account.replace("\\", "\\\\").replace('"', '\\"')
        escaped_sec = secret.replace("\\", "\\\\").replace('"', '\\"')
        cmd = f'add-generic-password -U -s "{escaped_svc}" -a "{escaped_acc}" -w "{escaped_sec}"\n'
        res = subprocess.run(["security", "-i"], input=cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError("Failed to store credential in macOS Keychain")
    elif os_name == "linux" and shutil.which("secret-tool"):
        res = subprocess.run(
            ["secret-tool", "store", f"--label={svc}/{account}", "service", svc, "account", account],
            input=secret,
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            raise RuntimeError("Failed to store credential in Linux Secret Service")
    else:
        raise RuntimeError("OS Keychain backend is not available on this platform")
    return f"keychain:{svc}/{account}"


def _keychain_get(project: str, account: str) -> str | None:
    svc = _keychain_service(project)
    os_name = platform.system().lower()
    if os_name == "darwin":
        res = subprocess.run(
            ["security", "find-generic-password", "-s", svc, "-a", account, "-w"],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            return None
        return res.stdout.rstrip("\r\n")
    if os_name == "linux" and shutil.which("secret-tool"):
        res = subprocess.run(
            ["secret-tool", "lookup", "service", svc, "account", account],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            return None
        return res.stdout.rstrip("\r\n")
    raise RuntimeError("OS Keychain backend is not available on this platform")


def _op_title(project: str, service: str) -> str:
    return f"brand-socials/{slugify(project)}/{service}"


def _op_set(project: str, service: str, secret: str, *, username: str = "", url: str = "") -> str:
    title = _op_title(project, service)
    # Check if item exists
    existing = subprocess.run(["op", "item", "get", title, "--format", "json"], capture_output=True, text=True)
    if existing.returncode == 0:
        item = json.loads(existing.stdout)
        item_id = item["id"]
        template = {
            "fields": [
                {"id": "username", "type": "STRING", "purpose": "USERNAME", "label": "username", "value": username},
                {"id": "password", "type": "CONCEALED", "purpose": "PASSWORD", "label": "password", "value": secret},
            ]
        }
        if url:
            template["urls"] = [{"primary": True, "href": url}]
        res = subprocess.run(
            ["op", "item", "edit", item_id, "--format", "json"],
            input=json.dumps(template),
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            raise RuntimeError("Failed to update item in 1Password")
    else:
        template = {
            "title": title,
            "category": "LOGIN",
            "tags": ["brand-socials", slugify(project)],
            "fields": [
                {"id": "username", "type": "STRING", "purpose": "USERNAME", "label": "username", "value": username},
                {"id": "password", "type": "CONCEALED", "purpose": "PASSWORD", "label": "password", "value": secret},
            ],
        }
        if url:
            template["urls"] = [{"primary": True, "href": url}]
        res = subprocess.run(
            ["op", "item", "create", "--format", "json", "-"],
            input=json.dumps(template),
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            raise RuntimeError("Failed to create item in 1Password")
    return f"1password:{title}"


def _op_get(project: str, service: str) -> str | None:
    title = _op_title(project, service)
    res = subprocess.run(
        ["op", "item", "get", title, "--fields", "label=password", "--reveal"],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        return None
    return res.stdout.rstrip("\r\n")


def _bw_find_item(title: str) -> dict[str, Any] | None:
    res = subprocess.run(["bw", "list", "items", "--search", title], capture_output=True, text=True)
    if res.returncode != 0:
        return None
    try:
        items = json.loads(res.stdout)
    except json.JSONDecodeError:
        return None
    for item in items:
        if item.get("name") == title:
            return item
    return None


def _bw_set(project: str, service: str, secret: str, *, username: str = "", url: str = "") -> str:
    title = _op_title(project, service)
    existing = _bw_find_item(title)
    payload = existing if existing else {
        "type": 1,
        "name": title,
        "notes": f"Managed by fatodono brand-socials ({slugify(project)})",
        "login": {"username": username, "password": secret, "uris": []},
    }
    payload.setdefault("login", {})["username"] = username
    payload["login"]["password"] = secret
    if url:
        payload["login"]["uris"] = [{"match": None, "uri": url}]
    encoded = base64.b64encode(json.dumps(payload).encode("utf-8")).decode("ascii")
    if existing:
        res = subprocess.run(["bw", "edit", "item", existing["id"], encoded], capture_output=True, text=True)
    else:
        res = subprocess.run(["bw", "create", "item", encoded], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError("Failed to save item in Bitwarden (ensure vault is unlocked and BW_SESSION is set)")
    return f"bitwarden:{title}"


def _bw_get(project: str, service: str) -> str | None:
    title = _op_title(project, service)
    existing = _bw_find_item(title)
    if not existing:
        return None
    return existing.get("login", {}).get("password")


def vault_store_secret(
    project: str,
    backend: str,
    service: str,
    secret: str,
    *,
    username: str = "",
    email: str = "",
    url: str = "",
) -> str:
    if backend == "local":
        data = _local_load(project)
        if service == PATTERN_KEY:
            data["pattern"] = secret
        else:
            data.setdefault("entries", {})[service] = {
                "username": username,
                "email": email,
                "url": url,
                "password": secret,
                "updated_at": utc_now(),
            }
        _local_save(project, data)
        return f"local:{slugify(project)}/{service}"
    if backend == "keychain":
        return _keychain_set(project, service, secret)
    if backend == "1password":
        return _op_set(project, service, secret, username=username or email, url=url)
    if backend == "bitwarden":
        return _bw_set(project, service, secret, username=username or email, url=url)
    raise ValueError(f"Unsupported backend: {backend!r}")


def vault_load_secret(project: str, backend: str, service: str) -> str | None:
    if backend == "local":
        data = _local_load(project)
        if service == PATTERN_KEY:
            return data.get("pattern")
        entry = data.get("entries", {}).get(service)
        return entry.get("password") if entry else None
    if backend == "keychain":
        return _keychain_get(project, service)
    if backend == "1password":
        return _op_get(project, service)
    if backend == "bitwarden":
        return _bw_get(project, service)
    raise ValueError(f"Unsupported backend: {backend!r}")


# ---------------------------------------------------------------------------
# Browser fill helper
# ---------------------------------------------------------------------------


def sanitize_output(text: str, secret: str) -> str:
    if not text:
        return ""
    if secret and secret in text:
        text = text.replace(secret, "[REDACTED]")
    return text


def invoke_agent_browser_fill(
    selector: str,
    secret: str,
    *,
    session: str | None = None,
    auto_connect: bool = False,
    cdp: str | None = None,
    browser_bin: str | None = None,
) -> None:
    binary = browser_bin or os.environ.get("BRAND_SOCIALS_BROWSER_BIN") or "agent-browser"
    cmd = [binary]
    if session:
        cmd.extend(["--session", session])
    if cdp:
        cmd.extend(["--cdp", cdp])
    elif auto_connect:
        cmd.append("--auto-connect")
    cmd.extend(["fill", selector, "--", secret])
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        err = sanitize_output((res.stderr or res.stdout or "").strip(), secret)
        raise RuntimeError(f"agent-browser fill failed for {selector}: {err or 'unknown error'}")


# ---------------------------------------------------------------------------
# Subcommand handlers
# ---------------------------------------------------------------------------


def cmd_detect(_args: argparse.Namespace) -> int:
    print(json.dumps(detect_backends(), indent=2))
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    project = slugify(args.project)
    state = load_state(project)
    state["project"] = project
    state["backend"] = args.backend
    state["mode"] = args.mode
    if args.backup_pattern is not None:
        state["backup_pattern"] = args.backup_pattern
    if args.email is not None:
        state["email"] = args.email
    if args.email_alias_mode is not None:
        state["email_alias_mode"] = args.email_alias_mode
    if args.display_name is not None:
        state["display_name"] = args.display_name
    if args.handle is not None:
        state["default_handle"] = args.handle.lstrip("@")
    if args.browser_mode is not None:
        state["browser_mode"] = args.browser_mode
    if args.cdp is not None:
        state["cdp"] = args.cdp
    save_state(project, state)
    print(json.dumps({
        "ok": True,
        "project": project,
        "backend": state["backend"],
        "mode": state["mode"],
        "backup_pattern": state["backup_pattern"],
        "browser_mode": state.get("browser_mode", "auto-connect"),
        "cdp": state.get("cdp", ""),
        "state_file": str(state_path(project)),
    }, indent=2))
    return 0


def cmd_set_pattern(args: argparse.Namespace) -> int:
    require_tty("set-pattern")
    project = slugify(args.project)
    state = load_state(project)
    backend = args.backend or state.get("backend", "local")

    print(f"Setting password pattern for project '{project}' (backend: {backend}).")
    print("Supported tokens: {domain} {DOMAIN} {Domain} {host} {service} {SERVICE} {handle} {len} {first} {last} {rev}")
    print("Input is hidden and never enters agent context.")
    first = getpass.getpass("Enter pattern: ")
    second = getpass.getpass("Confirm pattern: ")
    if not first:
        sys.stderr.write("Aborted: empty pattern.\n")
        return 1
    if first != second:
        sys.stderr.write("Aborted: patterns did not match.\n")
        return 1

    # Validate syntax against a dummy domain
    try:
        rendered_sample, uses_random = render_pattern(first, domain="example.com", service="example", handle="brand")
    except ValueError as exc:
        sys.stderr.write(f"Invalid pattern: {exc}\n")
        return 1

    ref = vault_store_secret(project, backend, PATTERN_KEY, first, username=project)
    state["backend"] = backend
    state["mode"] = "pattern"
    if uses_random:
        state["backup_pattern"] = True
    save_state(project, state)

    tokens = extract_pattern_tokens(first)
    print(f"Pattern saved ({ref}). Tokens detected: {', '.join(tokens) or 'none (literal)'}. Sample length for example.com: {len(rendered_sample)}.")
    if uses_random:
        print("Note: random tokens detected — vault backup has been enabled automatically so you can recover passwords.")
    return 0


def cmd_has_pattern(args: argparse.Namespace) -> int:
    project = slugify(args.project)
    state = load_state(project)
    backend = args.backend or state.get("backend", "local")
    pat = vault_load_secret(project, backend, PATTERN_KEY)
    print(json.dumps({"project": project, "backend": backend, "has_pattern": bool(pat)}))
    return 0


def cmd_fill(args: argparse.Namespace) -> int:
    project = slugify(args.project)
    service = slugify(args.service)
    state = load_state(project)
    backend = args.backend or state.get("backend", "local")
    effective_mode = args.mode or state.get("mode", "random")
    backup_pattern = args.backup_pattern if args.backup_pattern is not None else bool(state.get("backup_pattern", False))
    handle = (args.handle or state.get("default_handle") or "").lstrip("@")
    email = args.email or state.get("email") or ""
    url = args.url or f"https://{args.domain}"

    reused = False
    stored = False
    vault_ref = ""
    password: str | None = None

    # Reuse existing saved credential for this service unless regenerating
    if not args.regenerate:
        existing = vault_load_secret(project, backend, service)
        if existing:
            password = existing
            reused = True
            stored = True
            vault_ref = f"{backend}:{project}/{service}"

    if password is None:
        if effective_mode == "pattern":
            pattern = vault_load_secret(project, backend, PATTERN_KEY)
            if not pattern:
                sys.stderr.write(
                    f"No pattern configured for project '{project}' in backend '{backend}'.\n"
                    f"Ask the user to run `python3 {Path(__file__).name} set-pattern --project {project}` in their own terminal.\n"
                )
                return 2
            password, uses_random = render_pattern(pattern, domain=args.domain, service=service, handle=handle)
            if backup_pattern or uses_random:
                vault_ref = vault_store_secret(
                    project, backend, service, password, username=handle or email, email=email, url=url
                )
                stored = True
            else:
                vault_ref = f"pattern:{backend}"
        else:
            password = generate_password(
                length=args.length,
                no_symbols=args.no_symbols,
                exclude_chars=args.exclude_chars or "",
            )
            vault_ref = vault_store_secret(
                project, backend, service, password, username=handle or email, email=email, url=url
            )
            stored = True

    effective_cdp = args.cdp or (state.get("cdp") if state.get("browser_mode") == "cdp" else None) or None
    effective_auto_connect = (
        args.auto_connect
        if args.auto_connect is not None
        else (state.get("browser_mode") == "auto-connect" and not effective_cdp)
    )

    if not args.dry_run:
        invoke_agent_browser_fill(
            args.selector,
            password,
            session=args.session,
            auto_connect=effective_auto_connect,
            cdp=effective_cdp,
        )
        if args.confirm_selector:
            invoke_agent_browser_fill(
                args.confirm_selector,
                password,
                session=args.session,
                auto_connect=effective_auto_connect,
                cdp=effective_cdp,
            )

    # Record non-secret metadata in off-repo state
    accounts = state.setdefault("accounts", {})
    acct = accounts.setdefault(service, {})
    acct.update({
        "service": service,
        "domain": args.domain,
        "handle": handle or acct.get("handle", ""),
        "email": email or acct.get("email", ""),
        "url": url or acct.get("url", ""),
        "password_mode": effective_mode,
        "vault_backend": backend,
        "vault_ref": vault_ref,
        "status": acct.get("status") or "form-filled",
        "updated_at": utc_now(),
    })
    save_state(project, state)

    print(json.dumps({
        "ok": True,
        "project": project,
        "service": service,
        "mode": effective_mode,
        "backend": backend,
        "vault_ref": vault_ref,
        "stored": stored,
        "reused": reused,
        "length": len(password),
        "selectors_filled": [args.selector] + ([args.confirm_selector] if args.confirm_selector else []),
        "dry_run": bool(args.dry_run),
    }, indent=2))
    return 0


def cmd_state_set(args: argparse.Namespace) -> int:
    project = slugify(args.project)
    service = slugify(args.service)
    state = load_state(project)
    acct = state.setdefault("accounts", {}).setdefault(service, {"service": service})
    if args.handle is not None:
        acct["handle"] = args.handle.lstrip("@")
    if args.url is not None:
        acct["url"] = args.url
    if args.email is not None:
        acct["email"] = args.email
    if args.status is not None:
        acct["status"] = args.status
    if args.category is not None:
        acct["category"] = args.category
    if args.profile_completed is not None:
        acct["profile_completed"] = args.profile_completed.lower() in {"1", "true", "yes"}
    if args.notes is not None:
        acct["notes"] = args.notes
    acct["updated_at"] = utc_now()
    save_state(project, state)
    print(json.dumps({"ok": True, "service": service, "account": acct}, indent=2))
    return 0


def cmd_state_get(args: argparse.Namespace) -> int:
    project = slugify(args.project)
    state = load_state(project)
    print(json.dumps(state, indent=2))
    return 0


def cmd_export_md(args: argparse.Namespace) -> int:
    """Write a repo-safe Markdown inventory (no passwords, no emails, no vault paths)."""
    project = slugify(args.project)
    state = load_state(project)
    accounts = state.get("accounts", {})
    title = state.get("display_name") or project

    lines = [
        f"# Social Accounts — {title}",
        "",
        "Public account inventory maintained by `brand-socials`.",
        "Credentials, personal emails, and vault references live outside this repository.",
        "",
        "| Platform | Handle | Profile URL | Category | Status | Profile Setup |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for svc in sorted(accounts.keys()):
        a = accounts[svc]
        handle = f"`@{a['handle']}`" if a.get("handle") else "—"
        url = a.get("url") or "—"
        category = a.get("category") or "standalone"
        status = a.get("status") or "planned"
        prof = "done" if a.get("profile_completed") else "pending"
        lines.append(f"| {svc} | {handle} | {url} | {category} | {status} | {prof} |")

    lines.append("")
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({"ok": True, "out": str(out_path), "count": len(accounts)}))
    return 0


def _collect_human_entries(project: str, state: dict[str, Any], service_filter: str | None = None) -> list[dict[str, str]]:
    backend = state.get("backend", "local")
    accounts = state.get("accounts", {})
    services = [slugify(service_filter)] if service_filter else sorted(accounts.keys())
    rows: list[dict[str, str]] = []

    # Also include local vault entries if any were saved outside state.json
    if backend == "local" and not service_filter:
        local_entries = _local_load(project).get("entries", {})
        for svc in sorted(local_entries.keys()):
            if svc not in services:
                services.append(svc)

    for svc in services:
        meta = accounts.get(svc, {})
        acct_backend = meta.get("vault_backend") or backend
        pw = vault_load_secret(project, acct_backend, svc)
        if pw is None and meta.get("password_mode") == "pattern":
            pat = vault_load_secret(project, acct_backend, PATTERN_KEY)
            if pat and meta.get("domain"):
                pw, _ = render_pattern(pat, domain=meta["domain"], service=svc, handle=meta.get("handle", ""))
        if pw is None:
            continue
        rows.append({
            "name": f"{state.get('display_name') or project} - {svc}",
            "service": svc,
            "url": meta.get("url") or (f"https://{meta['domain']}" if meta.get("domain") else ""),
            "username": meta.get("email") or meta.get("handle") or "",
            "handle": meta.get("handle") or "",
            "password": pw,
            "note": f"brand-socials:{project} handle=@{meta.get('handle', '')}",
        })
    return rows


def cmd_reveal(args: argparse.Namespace) -> int:
    require_tty("reveal")
    project = slugify(args.project)
    state = load_state(project)
    rows = _collect_human_entries(project, state, service_filter=args.service)
    if not rows:
        print(f"No credentials found for project '{project}'.")
        return 0
    for row in rows:
        print(f"[{row['service']}]")
        print(f"  url:      {row['url']}")
        print(f"  username: {row['username']}")
        if row["handle"]:
            print(f"  handle:   @{row['handle']}")
        print(f"  password: {row['password']}")
    return 0


def cmd_export_csv(args: argparse.Namespace) -> int:
    require_tty("export-csv")
    project = slugify(args.project)
    state = load_state(project)
    rows = _collect_human_entries(project, state)
    out_path = Path(args.out).expanduser()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(out_path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["name", "url", "username", "password", "note"])
        writer.writeheader()
        for r in rows:
            writer.writerow({k: r[k] for k in ("name", "url", "username", "password", "note")})
    try:
        os.chmod(out_path, 0o600)
    except OSError:
        pass
    print(f"Exported {len(rows)} credentials to {out_path} (chmod 600). Import into your password manager and delete the CSV.")
    return 0


# ---------------------------------------------------------------------------
# CLI parser
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="vault.py",
        description="Zero-context credential helper for fatodono brand-socials.",
    )
    sub = p.add_subparsers(dest="command", required=True)

    sp = sub.add_parser("detect", help="Detect installed vault backends and agent-browser.")
    sp.set_defaults(func=cmd_detect)

    sp = sub.add_parser("init", help="Initialize off-repo project settings.")
    sp.add_argument("--project", required=True)
    sp.add_argument("--backend", choices=["local", "keychain", "1password", "bitwarden"], default="local")
    sp.add_argument("--mode", choices=["random", "pattern"], default="random")
    sp.add_argument("--backup-pattern", action=argparse.BooleanOptionalAction, default=None)
    sp.add_argument("--email", default=None)
    sp.add_argument("--email-alias-mode", action=argparse.BooleanOptionalAction, default=None)
    sp.add_argument("--display-name", default=None)
    sp.add_argument("--handle", default=None)
    sp.add_argument("--browser-mode", choices=["auto-connect", "cdp", "chrome"], default=None)
    sp.add_argument("--cdp", default=None)
    sp.set_defaults(func=cmd_init)

    sp = sub.add_parser("set-pattern", help="HUMAN-ONLY (TTY): enter secret password pattern.")
    sp.add_argument("--project", required=True)
    sp.add_argument("--backend", choices=["local", "keychain", "1password", "bitwarden"], default=None)
    sp.set_defaults(func=cmd_set_pattern)

    sp = sub.add_parser("has-pattern", help="Check whether a pattern is stored without revealing it.")
    sp.add_argument("--project", required=True)
    sp.add_argument("--backend", choices=["local", "keychain", "1password", "bitwarden"], default=None)
    sp.set_defaults(func=cmd_has_pattern)

    sp = sub.add_parser("fill", help="Generate/derive password, store in vault, and fill via agent-browser.")
    sp.add_argument("--project", required=True)
    sp.add_argument("--service", required=True)
    sp.add_argument("--domain", required=True)
    sp.add_argument("--selector", required=True)
    sp.add_argument("--confirm-selector", default=None)
    sp.add_argument("--session", default=None)
    sp.add_argument("--auto-connect", action=argparse.BooleanOptionalAction, default=None)
    sp.add_argument("--cdp", default=None)
    sp.add_argument("--handle", default=None)
    sp.add_argument("--email", default=None)
    sp.add_argument("--url", default=None)
    sp.add_argument("--backend", choices=["local", "keychain", "1password", "bitwarden"], default=None)
    sp.add_argument("--mode", choices=["random", "pattern"], default=None)
    sp.add_argument("--backup-pattern", action=argparse.BooleanOptionalAction, default=None)
    sp.add_argument("--length", type=int, default=20)
    sp.add_argument("--no-symbols", action="store_true")
    sp.add_argument("--exclude-chars", default="")
    sp.add_argument("--regenerate", action="store_true")
    sp.add_argument("--dry-run", action="store_true")
    sp.set_defaults(func=cmd_fill)

    sp = sub.add_parser("state-set", help="Update non-secret account metadata in off-repo state.")
    sp.add_argument("--project", required=True)
    sp.add_argument("--service", required=True)
    sp.add_argument("--handle", default=None)
    sp.add_argument("--url", default=None)
    sp.add_argument("--email", default=None)
    sp.add_argument("--status", default=None)
    sp.add_argument("--category", choices=["standalone", "org-under-personal"], default=None)
    sp.add_argument("--profile-completed", default=None)
    sp.add_argument("--notes", default=None)
    sp.set_defaults(func=cmd_state_set)

    sp = sub.add_parser("state-get", help="Read non-secret project state.")
    sp.add_argument("--project", required=True)
    sp.set_defaults(func=cmd_state_get)

    sp = sub.add_parser("export-md", help="Write repo-safe public social-accounts.md (no secrets/emails).")
    sp.add_argument("--project", required=True)
    sp.add_argument("--out", required=True)
    sp.set_defaults(func=cmd_export_md)

    sp = sub.add_parser("reveal", help="HUMAN-ONLY (TTY): display saved credentials.")
    sp.add_argument("--project", required=True)
    sp.add_argument("--service", default=None)
    sp.set_defaults(func=cmd_reveal)

    sp = sub.add_parser("export-csv", help="HUMAN-ONLY (TTY): export credentials to chmod-600 CSV.")
    sp.add_argument("--project", required=True)
    sp.add_argument("--out", required=True)
    sp.set_defaults(func=cmd_export_csv)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, RuntimeError) as exc:
        sys.stderr.write(f"Error: {exc}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
