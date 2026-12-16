# Policy Information Dashboard

A weekly dashboard of policy-relevant information for the University of Reading.
It's built from modules, and the first is **public appointments**: open roles on
[Apply for a public appointment](https://apply-for-public-appointment.service.gov.uk/roles),
matched against Reading's areas of expertise, so the right colleagues can be pointed at them.

Each Monday a GitHub Action:

1. scrapes open public appointments and scores them against `modules/public_appointments/expertise.yml`
2. commits the refreshed data and `data/public_appointments/digest.md`
3. opens an issue for new matches (anyone watching the repo gets an email)
4. rebuilds the dashboard page and publishes it on GitHub Pages

## Run locally

```bash
pip install -r requirements.txt
python -m modules.public_appointments.scrape
python site/build.py
python -m http.server -d public 8000    # then open http://localhost:8000
```

## Set up on GitHub

1. Create the repo and push (`gh repo create policy-information-dashboard --source . --push`).
2. Settings → Actions → General → Workflow permissions: **Read and write**.
3. Settings → Pages → Source: **GitHub Actions** (on GitHub Free the repo must be public).
4. Actions → *Update policy information dashboard* → **Run workflow**.

## Tune the matching

Edit `modules/public_appointments/expertise.yml`. You can change keywords, named organisations,
thresholds, and who each theme is forwarded to. Every run re-scores all roles.

Matching is keyword-based. A match is a prompt to look at a role, not an assessment of fit.
