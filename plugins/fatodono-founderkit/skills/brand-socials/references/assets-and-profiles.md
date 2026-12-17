# Project Assets & Profile Setup

Consult this file during Phase 0 (discovering brand assets and drafting profile copy) and Phase 3 (uploading avatars/banners and filling bios/descriptions on created accounts).

## 1. Discovering Logo, Avatar & Banner Folders

Before asking the user for image paths, scan the project repository for existing brand assets.

Look in common asset directories:
- `brand/`, `branding/`, `press/`, `media/`
- `assets/`, `public/`, `static/`, `images/`, `img/`, `icons/`
- `src/assets/`, `app/`, `web/public/`
- Mobile icon sets: `ios/*/Assets.xcassets/AppIcon.appiconset/`, `android/app/src/main/res/mipmap-xxxhdpi/`, `assets/icon*`

Look for files matching:
- **Avatar / Logo candidates:** `logo*`, `icon*`, `mark*`, `avatar*`, `app-icon*`, `apple-touch-icon*`, `favicon*`
- **Banner / Cover candidates:** `banner*`, `cover*`, `header*`, `og*`, `opengraph*`, `social*`, `hero*`, `feature-graphic*`

### Ask the user to confirm asset folders & picks
Present what you found (paths + file format + pixel dimensions if inspectable) and ask two short things:
1. Are there any other logo/brand folders (inside or outside the repo) to check?
2. Which file should be used as the **avatar/profile picture**, and which (if any) as the **banner/cover image**?

### Format & dimension checks before upload
Most social platforms **reject `.svg` and `.ico`** for profile/banner uploads and require **`.png`, `.jpg`, or `.webp`**.
- Prefer high-resolution square PNG/JPG (at least 400×400, ideally 512×512 or 1024×1024) for avatars.
- Prefer wide landscape PNG/JPG (at least 1200px wide) for banners/covers.
- If the repo only contains `.svg` logos or mismatched dimensions, tell the user upfront before opening profile settings — ask if they have a raster PNG/JPG export or want a quick local PNG conversion (e.g., via `rsvg-convert`, `inkscape`, `qlmanage`, or `sips` if installed) saved to a temporary path for upload.

## 2. Drafting Descriptions & Bios from Project Context

Read the project's `README.md`, `package.json`, app store metadata, or landing page hero copy to draft ready-to-paste copy at three lengths — then get the user's approval once in Phase 0 so every platform uses consistent messaging:

1. **Micro bio (≤ 80 chars)** — TikTok, Product Hunt tagline.
2. **Short bio (≤ 150 chars)** — Instagram, Threads, X (160), GitHub Org (160), LinkedIn tagline (120).
3. **Long description / About (200–600 chars)** — LinkedIn About, YouTube Channel Description, Pinterest, Reddit, Discord server description.
4. **Structured fields** — Display Name, Website URL, Category/Industry, Location (optional).

Trim cleanly at sentence or phrase boundaries for each platform's exact limit from `references/platforms.md`; never let a platform silently truncate mid-word.

## 3. Uploading Images & Filling Profile Fields via `agent-browser`

After a platform account is verified and signed in:

1. Navigate to the platform's profile edit / settings page in that platform's tab.
2. Run `agent-browser --session <slug>-socials snapshot -i` to find the file inputs (`input[type="file"]`) and text fields (Display Name, Bio/Description, Website, Location).
3. **Upload avatar and banner:**
   ```bash
   agent-browser --session <slug>-socials upload <@file-ref> /absolute/path/to/avatar.png
   agent-browser --session <slug>-socials upload <@banner-ref> /absolute/path/to/banner.png
   ```
   - Many platforms hide the `<input type="file">` until you click the avatar/banner edit button, or open an interactive crop/zoom modal after upload.
   - If a crop modal appears, look for the "Apply" / "Save" button in `snapshot -i` and click it; if manual cropping is awkward or ambiguous, pause and let the user adjust it in the headed window.
4. **Fill text fields:**
   - Display Name, Bio/About (matched to that platform's character limit), Website URL, and Category if required.
   - Click Save / Update Profile and verify the saved state via `snapshot`.
5. **Record completion:**
   ```bash
   python3 <skill-dir>/scripts/vault.py state-set \
     --project <slug> \
     --service <service> \
     --url "<verified-profile-url>" \
     --status created \
     --profile-completed true
   ```
