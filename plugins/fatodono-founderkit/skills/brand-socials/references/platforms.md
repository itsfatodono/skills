# Platform Catalog & Archetypes

Consult this file during Phase 1 (choosing platforms and checking handles) and Phase 3 (setting up profiles within each platform's limits).

## 1. Project Archetype → Recommended Platforms

Inspect the repository first (`README.md`, `package.json`, `Cargo.toml`, `pubspec.yaml`, mobile manifests, landing pages) to classify the project, then propose the matching set. Adjust freely based on the user's audience.

| Archetype | Priority 1 (Must-claim) | Priority 2 (Good to have) |
| --- | --- | --- |
| **Mobile App / Consumer** | Instagram, TikTok, X, YouTube | Threads, Reddit, Pinterest, Bluesky, Discord |
| **Developer Tool / Open Source** | GitHub (Org), X, Discord, YouTube | Bluesky, Reddit, Dev.to, LinkedIn (Page), npm / PyPI |
| **B2B SaaS** | LinkedIn (Page), X, YouTube, GitHub (Org) | Product Hunt, Reddit, Bluesky, Instagram |
| **Creator / Community / Media** | YouTube, X, Instagram, TikTok, Discord | Substack, Threads, Twitch, Bluesky, Reddit |

## 2. Platform Directory

Two categories determine how each platform is opened in Phase 2:

- **`standalone`**: Fresh account created with the project email + handle + zero-context password from `scripts/vault.py fill`.
- **`org-under-personal`**: Created under the founder's existing personal account. Open the creation URL in a tab, let the founder log into their personal account, then fill the brand/org form fields.

| Service | Domain | Category | Signup / Creation URL | Handle Rules | Bio / About Limit | Avatar Spec | Banner / Cover Spec |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `x` | `x.com` | `standalone` | `https://x.com/i/flow/signup` | 4–15 chars, `a-z0-9_` | 160 chars | 400×400 PNG/JPG | 1500×500 PNG/JPG |
| `instagram` | `instagram.com` | `standalone` | `https://www.instagram.com/accounts/emailsignup/` | 1–30 chars, `a-z0-9._` | 150 chars | 320×320 PNG/JPG | None |
| `tiktok` | `tiktok.com` | `standalone` | `https://www.tiktok.com/signup/phone-or-email/email` | 2–24 chars, `a-z0-9._` | 80 chars | 200×200+ PNG/JPG | None |
| `bluesky` | `bsky.app` | `standalone` | `https://bsky.app/` (Create account) | `<handle>.bsky.social` (or custom domain) | 256 chars | 400×400+ PNG/JPG | 1500×500 PNG/JPG |
| `reddit` | `reddit.com` | `standalone` | `https://www.reddit.com/register/` | 3–20 chars, `a-z0-9_-` | 200 chars | 256×256 PNG/JPG | 1600×480 PNG/JPG |
| `discord` | `discord.com` | `standalone` | `https://discord.com/register` | 2–32 chars, `a-z0-9._` | 190 chars (About Me) | 512×512 PNG/JPG | 960×540 (Nitro) / Server icon 512×512 |
| `threads` | `threads.net` | `org-under-personal` | `https://www.threads.net/` (linked to Instagram) | Inherits Instagram handle | 150 chars | Inherits / 320×320 PNG/JPG | None |
| `pinterest` | `pinterest.com` | `standalone` | `https://www.pinterest.com/business/create/` | 3–30 chars, `a-z0-9_` | 500 chars | 165×165+ PNG/JPG | 800×450 PNG/JPG |
| `devto` | `dev.to` | `standalone` | `https://dev.to/enter?state=new-user` | 2–30 chars, `a-z0-9_` | 200 chars | 320×320 PNG/JPG | None |
| `substack` | `substack.com` | `standalone` | `https://substack.com/signup` | `<handle>.substack.com` | 140 chars (short) | 256×256 PNG/JPG | 1100×220 wordmark |
| `twitch` | `twitch.tv` | `standalone` | `https://www.twitch.tv/signup` | 4–25 chars, `a-z0-9_` | 300 chars | 256×256 PNG/JPG | 1200×480 PNG/JPG |
| `github` | `github.com` | `org-under-personal` | `https://github.com/organizations/plan` | 1–39 chars, `a-z0-9-` (no `--`) | 160 chars | 500×500 PNG/JPG | Org README banner |
| `linkedin` | `linkedin.com` | `org-under-personal` | `https://www.linkedin.com/company/setup/new/` | 3–100 chars, `a-z0-9-` | 120 tagline / 2000 about | 400×400 PNG/JPG | 1128×191 PNG/JPG |
| `youtube` | `youtube.com` | `org-under-personal` | `https://www.youtube.com/account` (Create a new channel) | 3–30 chars, `a-z0-9._-` | 1000 chars | 800×800 PNG/JPG | 2560×1440 PNG/JPG (safe area 1546×423) |
| `producthunt` | `producthunt.com` | `org-under-personal` | `https://www.producthunt.com/` | Personal maker + product slug | 60 tagline / 260 description | 240×240 PNG/JPG | 1270×760 gallery |

## 3. Handle Verification & Alternatives

### `instantusername.com` caveats
`instantusername.com` is fast for a first pass, but login walls and rate limits cause false positives/negatives on **Instagram**, **X**, **TikTok**, and **LinkedIn**:
- Treat any `unknown`, `error`, or suspicious `available` on those four platforms as **unconfirmed** until checked directly on the platform's profile URL (e.g., `https://x.com/<handle>`, `https://github.com/<handle>`) or during the signup form's live handle validation.
- Mark each row in the approval table as `available (verified)`, `available (instantusername)`, `taken`, or `uncertain`.

### Alternative Handle Patterns (when Priority 1 handle is taken)
Check these in order, picking the cleanest brand fit for the project:

1. Action prefix: `use<brand>`, `get<brand>`, `try<brand>`
2. Brand suffix: `<brand>app`, `<brand>hq`, `<brand>io`, `<brand>ai`, `<brand>dev`
3. Ownership prefix: `its<brand>`, `hello<brand>`, `hey<brand>`, `with<brand>`
4. Official / social suffix (last resort): `<brand>official`, `<brand>_app`

Keep handles consistent across platforms wherever possible — having `@useacme` everywhere beats mixing `@acme`, `@acmeapp`, and `@getacmehq`.

## 4. Email `+alias` Compatibility

If the user opts into `+alias` mode (e.g., `founder+x@gmail.com`):
- Most platforms accept `+` in email addresses, but some forms reject `+` or flag it during signup.
- If a form rejects the `+alias` email, fall back to the user's base email for that service and record the actual email used via `scripts/vault.py state-set --email <actual>`.
