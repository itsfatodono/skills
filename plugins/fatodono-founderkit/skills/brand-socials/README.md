# brand-socials

Checks your handle on `instantusername.com`, recommends the right social and platform accounts for your project, pre-fills signup forms in a visible headed browser (`agent-browser`), keeps passwords completely out of LLM context, and populates profiles with your project's logos, banners, and descriptions.

## How to use

### Install

Pick one per agent, because installing both gives you the skill twice.

<details>
<summary><b>Claude Code plugin</b>: auto-update</summary>

```bash
claude plugin marketplace add itsfatodono/skills
claude plugin install fatodono-founderkit@fatodono
```

**Updates:** automatic once you enable auto-update for this marketplace (`/plugin` → Marketplaces → `fatodono` → Enable auto-update). To update by hand, run `claude plugin marketplace update fatodono`.

</details>

<details>
<summary><b>Codex plugin</b>: auto-update</summary>

```bash
codex plugin marketplace add itsfatodono/skills
codex plugin add fatodono-founderkit@fatodono
```

**Updates:** automatic. Codex refreshes Git marketplaces and the plugins you installed from them on its own. To update by hand, run `codex plugin marketplace upgrade fatodono`.

</details>

<details>
<summary><b>Any agent</b> (skills.sh): manual-update</summary>

```bash
npx skills add itsfatodono/skills --skill brand-socials
```

**Updates:** manual. Run `npx skills update`. The router doesn't come along on its own; add `--skill ask-fato` if you want it.

</details>

### Prerequisites

- **Python 3** (standard library only) — powers `scripts/vault.py`.
- **Google Chrome** — attaches to your running Chrome (`--auto-connect` / `--cdp 9222`) or launches system Google Chrome with a persistent profile so signup forms don't flag bundled Chromium as a bot.
- **[agent-browser](https://github.com/vercel-labs/agent-browser)** — `npm i -g agent-browser`.
- **Optional password manager CLI** — `op` (1Password) or `bw` (Bitwarden); otherwise uses macOS Keychain / Linux Secret Service or an off-repo `chmod 600` local vault with CSV export.

### Run it

Ask in your own words:

- "Check `@tambora` on instantusername and open the right social accounts for this app using `founder@tambora.app`."
- "Claim our brand handles across dev platforms and set up avatars, banners, and bios from `assets/brand/`."
- "Resume setting up the remaining social accounts we skipped yesterday."

### How passwords stay out of context

The agent never generates, sees, or prints a password or password pattern:

- At the start of a run, you pick your vault backend (**1Password**, **Bitwarden**, **OS Keychain**, or **off-repo local vault**) and password mode (**Random** or **Pattern**).
- If you pick **Pattern** mode, you enter the pattern directly in your own terminal via `scripts/vault.py set-pattern` (TTY-only — agents cannot invoke it).
- During signup, the agent calls `scripts/vault.py fill`, which derives or generates the password in memory, saves it to your vault, and fills the browser field directly via `agent-browser`.
- Commands that display or export passwords (`reveal`, `export-csv`) enforce an interactive TTY check so only you can run them from your terminal.
- Repo-facing `social-accounts.md` stores only public profile links and statuses; personal emails and vault references stay off-repo under `~/.local/state/fatodono-brand-socials/`.
