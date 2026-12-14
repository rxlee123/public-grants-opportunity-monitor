# Public Grants Opportunity Monitor | Grants.gov

**[Run Live on Apify Store](https://apify.com/rannyx/public-grants-opportunity-monitor)**

[apify_monitor_client.py](https://gist.github.com/rxlee123/dc73348be760a32b989b89b13afc5f38) — zero-dependency diff alerts for all five live monitors.

Use the [Apify PPE cost calculator](https://rxlee123.github.io/tools/apify-ppe-roi-calculator.html) to estimate monthly fees from grant notices per run and your schedule.

Turn a research topic into a deadline queue. Get posted US federal funding opportunities with award ranges, cost-sharing flags, applicant categories and a direct link to each notice. No Grants.gov account or API key required.

Research offices can schedule a daily search, route notices by agency and compare IDs with yesterday’s dataset. Nonprofits can shortlist opportunities by applicant category before reading the full eligibility rules. Export the default dataset to JSON or CSV.

## Start with a topic

```json
{"keyword":"energy","maxResults":12,"sort":"deadline","enrich":true}
```

Omit `keyword` to browse all posted notices. Grants.gov searches full text, so matches can extend beyond titles. Use up to 120 characters. `sort` accepts `deadline` (default, earliest close) or `newest` (latest opening). `maxResults` limits one search page to 1–100 notices, default 12. Duplicate IDs on that page are removed. `enrich` defaults to true. Switch it off for a faster search without synopsis details.

## Live dataset example

```json
{
  "id": "364305",
  "number": "G27AS00041",
  "title": "Cooperative Agreement for affiliated Partner with Rocky Mountain Cooperative Ecosystem Studies Unit",
  "agency": "Geological Survey",
  "agencyCode": "DOI-USGS1",
  "openDate": "2026-11-24",
  "closeDate": "2027-01-08",
  "status": "posted",
  "url": "https://www.grants.gov/search-results-detail/364305",
  "awardFloorUsd": 1.0,
  "awardCeilingUsd": 49250.0,
  "costSharing": false,
  "applicantTypes": ["Others (see text field entitled \"Additional Information on Eligibility\" for clarification)"],
  "cfdaCodes": ["15.808"],
  "detailAvailable": true
}
```

## Pay per event

The `opportunity-found` event (Opportunity found) costs **$0.003 per unique notice per run** with either enrichment setting. Twelve notices would cost $0.036 in event charges. Check the published Pricing tab for actual rates. No custom event for empty results. Separate runs can return and charge for the same notice. The Actor checks the charge result before each dataset write and stops at the spending limit. Local runs skip billing.

## Connect an MCP client

Add the Actor to your [Apify MCP server](https://mcp.apify.com/) tool selection. Send the example JSON above as the Actor tool arguments. Try this prompt in your connected assistant.

> Run Public Grants Opportunity Monitor for energy with 12 results sorted by deadline. Group the returned notices by agency. Show the close date, award ceiling and source link. Flag unknown cost sharing for review.

## FAQ

**Does a match mean we qualify?** Applicant categories are a first filter. Check the linked notice for exceptions, amendments, application rounds and local closing times.

**Why are fields blank?** Unknown amounts and dates are null. Check `detailAvailable` before interpreting an empty applicant list. Numeric values, including zero and unusually high ceilings, reflect the source. Confirm them against the full announcement.

**What if the source is unavailable?** The Actor calls the public Grants.gov `search2` and `fetchOpportunity` APIs with four concurrent detail requests at most. Persistent request errors fail the run before billing starts. Schedule another run after service recovers.

## Run locally

```sh
docker build -t rannyx-apify-actor:v1 .
docker run --rm rannyx-apify-actor:v1 pytest -q
docker run --rm -e GRANTS_INPUT='{"keyword":"energy"}' -e OUTPUT_PATH=/tmp/out rannyx-apify-actor:v1 sh -c 'python -m src.main >&2 && cat /tmp/out' > grants.json
```


Project site: https://rxlee123.github.io/
