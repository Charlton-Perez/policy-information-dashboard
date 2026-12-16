# Policy Information Dashboard: notes for Claude Code

A static dashboard of policy-relevant information for the University of Reading, rebuilt
weekly by GitHub Actions and served on GitHub Pages. It is built from **modules**: each one
fetches one source, writes data under `data/<module>/`, and has a tab on the page.
More modules will be added. Keep each one self-contained so a broken source never stops the page.

## Layout

- `modules/<name>/`: one folder per data source (code + config). Run as `python -m modules.<name>.scrape`.
- `data/<name>/`: that module's committed state and outputs (the page reads from here).
- `site/build.py`: gathers each panel's data (`PANELS` registry), inlines it as JSON into
  `site/template.html`, writes `public/index.html`. One file, no build step, no external requests.
- `site/template.html`: tabs + one `<section data-panel="<id>">` and one render IIFE per panel.
- `tests/`: offline tests with mocked HTML. Run before committing scraper changes.
- `.github/workflows/update.yml`: Mondays 06:47 UTC: run modules → commit `data/` → open issues
  → build → deploy Pages. Also runs on demand, and rebuilds the page (without scraping) when
  `site/` or a module's `.yml` changes on main.
- `public/` is build output (git-ignored).

## Commands

```bash
pip install -r requirements.txt
python -m modules.public_appointments.scrape        # live scrape (~30 requests first run, 3 s apart)
SCRAPE_DELAY=0 python tests/test_public_appointments.py   # offline test
python site/build.py && python -m http.server -d public 8000   # build + preview
```

## Module: public_appointments

Open vacancies from https://apply-for-public-appointment.service.gov.uk/roles (Cabinet Office),
scored against Reading expertise themes in `modules/public_appointments/expertise.yml`.

- Listing: `/roles?page=N&status=open&sort=openingAt:desc`, 10 per page,
  items are `li.app-search__results-list-item` with a GOV.UK summary list (dt/dd).
- Detail page (fetched once per new role): `h1`, `.govuk-summary-list__row`,
  `.app-timeline__item` (Opening date / Application deadline), text sections under
  `h2#about-the-appointment` and `h2#person-specification`.
- Matching is plain keyword scoring (headline 3, body 1 per hit up to 3, named organisation 5;
  threshold 4, higher for generic themes). Every run re-scores everything, so editing the YAML is enough.
- State: `data/public_appointments/roles.json`. Closed roles drop out after 90 days.
- New matches open a GitHub issue labelled `appointments` (watchers get email).

## Rules that matter

- **Be a polite scraper.** The site's robots.txt blocks AI crawlers (ClaudeBot, Claude-User,
  GPTBot …) and allows everyone else (`User-agent: *`). So scrapers here are plain scripts:
  no LLM calls in the pipeline, an honest User-Agent naming the University with a contact
  address, ≥3 s between requests, and detail pages fetched only once. Claude Code itself
  should not browse or fetch the site: work from saved HTML or the tests' fixtures instead,
  and ask Andrew to run live scrapes.
- If a scraper breaks, the markup probably changed: get a fresh page saved locally,
  update the selectors, and update the fixture in `tests/` to match.
- No personal data. Adverts name ministers and panel members; don't extract or store names
  beyond what's in the role title.
- Matches are a prompt to look, not a judgement of fit. Keep that wording on the page.
- Style: white background, Calibri/system sans, navy accent `#00205b`, thin rules, no cards or
  decoration (Andrew's house style for decks and dashboards).
- Contacts in `expertise.yml` are placeholders: roles or units, not named individuals, until
  Andrew supplies names.

## Adding a module

1. `modules/<name>/` with a script that writes `data/<name>/...` (JSON the page can read).
2. A loader in `site/build.py`, registered in `PANELS`.
3. A `<section data-panel="<name>">` and a render function in `site/template.html`.
4. A step in `update.yml` (with `continue-on-error: true`) and an offline test in `tests/`.

Ideas: select committee inquiries and calls for evidence (Parliament has a proper API:
committees-api.parliament.uk), GOV.UK consultations (GOV.UK Content and Search APIs),
UKRI funding opportunities, DfE and DESNZ announcements relevant to Reading's work, and
REF/OfS policy updates.

## Deploying

Pages needs a public repo on GitHub Free (or a paid plan for private). Settings → Pages →
Source: GitHub Actions. Settings → Actions → General → Workflow permissions: read and write.
If OneDrive ever causes trouble with `.git`, clone a copy outside OneDrive once it's on GitHub.
