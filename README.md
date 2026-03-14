# Daily Job Search

Automated job search pipeline for Australia. Scrapes 4 platforms (SEEK, Jora, Indeed, LinkedIn) via Playwright CDP, deduplicates, and outputs Excel reports.

Built as a [Claude Code](https://docs.anthropic.com/en/docs/claude-code) skill — say "job search" and it runs end-to-end.

## How It Works

```
Step 0: Config check → Environment check → Launch CDP Chrome
Steps 1-4: Scrape each platform (independent processes, one at a time)
Step 5: Merge + deduplicate + compare with master → Top 5 picks + AI-written reasons
Step 6: Generate daily Excel + update master
Step 7: Cleanup + close CDP Chrome
```

Each platform runs in its own process. If one fails, the others are unaffected. Resume by re-running only the failed platform.

## Prerequisites

- **Python 3.10+** with `pip`
- **Google Chrome** (not Chromium — the pipeline connects to your real Chrome via CDP)
- **Claude Code** (or any Claude-based agent that can load skills)

Python packages (auto-detected on first run):
```bash
pip install playwright openpyxl pandas
playwright install chromium
```

## Setup

### 1. Clone and enter the directory

```bash
git clone <repo-url> "daily job seeking"
cd "daily job seeking"
```

### 2. First run — profile setup

Run the skill: say `job search` or `daily job search` to Claude Code.

On first run (no `profile.json` / `keywords.json`), the skill enters onboarding:
1. Asks if you have a resume (PDF/DOCX) — or gathers info via conversation
2. Shows you a summary of your profile, directions, keywords, and categories
3. After your confirmation, creates `profile.json` and `keywords.json`

### 3. Chrome CDP setup

The skill automatically launches a CDP Chrome instance with an isolated profile (`~/chrome-debug-profile`). This runs alongside your daily Chrome without conflict.

**Platform login requirements:**

| Platform | Login needed? | Notes |
|----------|--------------|-------|
| SEEK | No | Works without login |
| Jora | No | Works without login |
| Indeed | No | May need manual Cloudflare pass before scraping |
| LinkedIn | Recommended | Use a secondary account; auto-skipped if not logged in |

On first CDP Chrome launch, open LinkedIn in the CDP window and log in. The session persists in `~/chrome-debug-profile`.

## Usage

### With Claude Code (recommended)

```
> job search
> daily job search
> run job search
```

The skill handles everything: config check, environment, scraping, parsing, merging, Excel generation, cleanup.

### Single platform re-run

```
> re-run indeed
> scrape linkedin only
```

### Single keyword

```bash
python3 .claude/skills/daily-job-search/scripts/scrape_all.py \
  --work-dir "$PWD" --platform seek --keyword "product manager"
```

## Configuration

### profile.json (created by onboarding)

User profile driving categorization, scoring, and Excel formatting:

| Field | Purpose |
|-------|---------|
| `name`, `background`, `strengths` | AI uses these to write Top 5 reasons |
| `directions` | Job search directions (each gets its own Excel sheet) |
| `categories` | Pattern-matching rules to classify jobs |
| `preferred_companies` | Highlight companies you care about |
| `priority` | Scoring weights for Top 5 ranking |

### keywords.json (created by onboarding)

Search keywords per direction, with optional platform-specific overrides:

```json
{
  "location": "sydney",
  "directions": {
    "your-direction": {
      "common": ["keyword1", "keyword2", "..."],
      "platform": {
        "seek": ["seek-only-keyword"],
        "linkedin": ["linkedin-only-keyword"]
      }
    }
  }
}
```

Supported locations: `sydney`, `melbourne`, `brisbane`, `perth`, `adelaide`, `canberra`, `hobart`, `darwin`, `gold coast`, `newcastle`.

## Output

| File | Content |
|------|---------|
| `daily/job-search-YYYY-MM-DD.xlsx` | Daily report (new jobs only) |
| `job-search-master.xlsx` | Cumulative master (incremental merge, never overwrites) |

Daily Excel sheets:
- **Top 5** — AI-scored picks with one-line reasons
- **Per-direction sheets** — All jobs grouped by category
- **Quick search links** — Direct URLs to each keyword on each platform

## Project Structure

```
$WORK/
├── profile.json                         # User config (gitignored)
├── keywords.json                        # Search keywords (gitignored)
├── daily/                               # Daily Excel reports
├── job-search-master.xlsx               # Cumulative master
├── tmp/                                 # Runtime temp data (auto-cleaned)
└── .claude/skills/daily-job-search/
    ├── SKILL.md                         # Skill definition (Steps 0-7)
    ├── profile.template.json            # Profile template for onboarding
    ├── keywords.template.json           # Keywords template for onboarding
    └── scripts/                         # All Python/Shell scripts
```

## Known Limitations

- **~15-20 min runtime** — 4 platforms sequentially with 10-13s delays per page (anti-detection)
- **Indeed Cloudflare** — Periodically blocks automation; manual pass in CDP Chrome required
- **LinkedIn virtual list** — Needs foreground tab for scroll; gets 18-22 jobs per keyword
- **LinkedIn session** — Log in once in CDP Chrome; if session expires, re-login manually
- **Australia only** — URL templates are for `.com.au` / `au.` domains; adaptable but not automatic
- **macOS primary** — `launch_chrome.sh` works on macOS; Windows needs Git Bash/WSL with path adjustments
