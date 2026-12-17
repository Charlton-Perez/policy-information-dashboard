#!/usr/bin/env python3
"""
Combine each module's new matches into one weekly GitHub issue body, printed to stdout.

Each module writes data/<module>/new_matches.md only when it has new matches, so the
issue lists just the tabs with something new. Prints nothing if no module has any;
the workflow then opens no issue.

Run from the repo root:  python -m modules.weekly_issue > issue.md
"""
from __future__ import annotations

import sys

from modules.common import DATA, stamp

# tab order on the page
MODULES = ["public_appointments", "select_committees", "gov_consultations", "regulator_consultations"]


def main() -> int:
    parts = [(DATA / m / "new_matches.md") for m in MODULES]
    parts = [p.read_text().strip() for p in parts if p.exists()]
    if parts:
        print(f"# New items matching Reading expertise: week of {stamp()}\n")
        print("\n\n---\n\n".join(parts))
        print("\n\nMatches are keyword-based: a prompt to look, not an assessment of fit. "
              "Full lists are on the dashboard and in each module's data/<module>/digest.md.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
