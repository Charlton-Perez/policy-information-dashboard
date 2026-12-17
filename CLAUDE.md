# Policy Information Dashboard: notes for Claude Code

A static dashboard of policy-relevant information for the University of Reading, rebuilt
weekly by GitHub Actions and served on GitHub Pages. It is built from **modules**: each one
fetches one source, writes data under `data/<module>/`, and has a tab on the page.
More modules will be added. Keep each one self-contained so a broken source never stops the page.

## Layout

- `modules/<name>/`: one folder per data source. Run as `python -m modules.<name>.scrape` (or `.fetch` for API modules).
- `modules/common.py`: shared session/User-Agent, keyword scoring, digest rendering, `new_matches.md` handling.
- `modules/expertise.yml`: the Reading themes every module scores against (keywords, organisations, committees, contacts).
- `modules/weekly_issue.py`: joins each module's `data/<name>/new_matches.md` into one weekly issue body.
- `data/<name>/`: that module's committed state and outputs (the page reads from here).
- `site/build.py`: gathers each panel's data (`PANELS` registry), inlines it as JSON into
  `site/template.html`, writes `public/index.html`. One file, no build step, no external requests.
- `site/template.html`: tabs + one `<section data-panel="<id>">` and one render IIFE per panel.
- `tests/`: offline tests with mocked HTML. Run before committing scraper changes.
- `.github/workflows/update.yml`: Mondays 06:47 UTC: run modules → commit `data/` → open one issue
  for the week's new matches → build → deploy Pages. Also runs on demand, and rebuilds the page (without scraping) when
  `site/` or a module's `.yml` changes on main.
- `public/` is build output (git-ignored).

## Commands

```bash
pip install -r requirements.txt
python -m modules.public_appointments.scrape        # live scrape (~30 requests first run, 3 s apart)
python -m modules.select_committees.fetch           # Parliament API (~60 requests first run)
python -m modules.gov_consultations.fetch           # GOV.UK API (~100 requests first run)
python -m modules.regulator_consultations.fetch [--dry-run]   # sitemaps + pages, 3 s apart per site
for t in tests/test_*.py; do SCRAPE_DELAY=0 python $t; done   # offline tests
python site/build.py && python -m http.server -d public 8000   # build + preview
```

## Module: public_appointments

Open vacancies from https://apply-for-public-appointment.service.gov.uk/roles (Cabinet Office),
scored against Reading expertise themes in `modules/expertise.yml`.

- Listing: `/roles?page=N&status=open&sort=openingAt:desc`, 10 per page,
  items are `li.app-search__results-list-item` with a GOV.UK summary list (dt/dd).
- Detail page (fetched once per new role): `h1`, `.govuk-summary-list__row`,
  `.app-timeline__item` (Opening date / Application deadline), text sections under
  `h2#about-the-appointment` and `h2#person-specification`.
- Matching is plain keyword scoring (headline 3, body 1 per hit up to 3, named organisation 5;
  threshold 4, higher for generic themes). Every run re-scores everything, so editing the YAML is enough.
- State: `data/public_appointments/roles.json`. Closed roles drop out after 90 days.
- New matches go in the weekly issue (label `weekly-matches`; watchers get email).

## Module: select_committees

Inquiries accepting written evidence, from the UK Parliament Committees API (no key needed).

- List: `GET /api/CommitteeBusiness?CurrentlyAcceptingEvidence=true&ShowOnWebsiteOnly=true`
  (Take/Skip paging). Deadline is the WrittenEvidence item in `openSubmissionPeriods[].endDate`;
  some inquiries have none.
- The list has no committee or scope, so each new item gets `GET /api/CommitteeBusiness/{id}`
  (scope HTML) and `GET /api/Committees?CommitteeBusinessId={id}` (committee name, house).
- Links go to `https://committees.parliament.uk/work/{id}/`. That website blocks scripted
  requests (403), so use only the API.
- Themes list relevant committees under `committees:`; a named committee scores like an organisation.
- State: `data/select_committees/calls.json`.

## Module: gov_consultations

Open consultations on GOV.UK.

- List: `GET https://www.gov.uk/api/search.json?filter_content_store_document_type=open_consultation`
  with `fields=title,link,description,organisations,start_date,end_date` (count/start paging).
- Each new one gets `GET https://www.gov.uk/api/content<link>` once, for the body text
  (`details.body`), `details.closing_date` (trusted over the search index) and
  `details.held_on_another_website_url` (shown as "respond here").
- Only GOV.UK publishers: devolved governments and some regulators consult elsewhere.
- Organisation matching uses publisher names, so every Environment Agency permit consultation
  scores for the weather theme, and every DfE one for education. Tune in `expertise.yml`.
- State: `data/gov_consultations/consultations.json`.

## Module: regulator_consultations

Ofgem, Ofcom, FCA and Bank of England/PRA consultations. None has an API or feed of open
consultations with closing dates, so each `Source` in `fetch.py` names its XML sitemap(s) and
a URL regex. Candidates are matching URLs with `lastmod` in the last 180 days; each is fetched
once and parsed generically: `h1`, meta description, a labelled closing date ("Closing date",
"Consultation closes/closed", dd/mm/yyyy or "1 January 2027"), else "responses … by <date>"
(PRA), and "Status: Open/Closed". Open = status not Closed and closing date not passed.

- Ofgem `/consultation/` and `/call-for-input/` (its listing page is built by JavaScript);
  Ofcom URLs containing `consultation` from the English sitemaps; FCA consultation and discussion
  papers from this year and last (`cpYY-`, `dpYY-`); Bank of England URLs with a recent year and
  "consultation" in the slug.
- robots.txt: all allow plain scripts. The FCA disallows query strings except its sitemap pages,
  so never use its search pages. Ofwat returns 403 to scripts: do not work around it.
- Closed pages are kept 210 days so the sitemap window doesn't cause re-fetches.
- If a regulator redesigns its pages, closing dates go missing first: check the run log
  and `data/regulator_consultations/consultations.json` for open items with no `deadline_iso`.
- State: `data/regulator_consultations/consultations.json` (also per-source run status).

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
4. A step in `update.yml` (with `continue-on-error: true`), the module name in
   `modules/weekly_issue.py`, and an offline test in `tests/`.
5. Score with `modules.common.score` and write new matches with `write_new_matches`.

Ideas: UKRI funding opportunities, DfE and DESNZ announcements relevant to Reading's work, and
REF/OfS policy updates.

## Deploying

Pages needs a public repo on GitHub Free (or a paid plan for private). Settings → Pages →
Source: GitHub Actions. Settings → Actions → General → Workflow permissions: read and write.
If OneDrive ever causes trouble with `.git`, clone a copy outside OneDrive once it's on GitHub.
