# AKRİTAS AI — Free MVP

A zero-cost static web app prototype intended for sharing with friends.

## Included in this first build
- Loads current-season fixtures/results from the public-domain OpenFootball JSON repository (CC0).
- Displays upcoming matches from leagues available in that repository.
- Compares recent team results using the last 5 or 10 available seasons.
- Imports a user-provided, legally reusable historical odds CSV locally in the browser and matches similar 1X2 odds.

## Data limitations
OpenFootball supplies fixtures and results, not bookmaker odds, injury reports, lineups, xG or live scores. Current-season files are refreshed daily upstream, not in real time. A comprehensive 10-year opening/closing odds dataset free for redistribution and AI use has not been verified. The odds matcher accepts a CSV the user has rights to use and share; processing occurs locally in the browser.

Expected CSV columns: `date,league,home,away,odds_home,odds_draw,odds_away,result`. Common aliases include `AvgH,AvgD,AvgA` and `B365H,B365D,B365A`; result is `1`, `X`, or `2`.

## Publish
GitHub Pages → Settings → Pages → Build and deployment → Source: GitHub Actions. The included workflow deploys the repository root. Public URL: `https://gh4674m9b4-lab.github.io/akritas-ai/`.

This is a non-commercial static MVP, not a guaranteed betting strategy. Predictions are uncertain; use responsibly.
