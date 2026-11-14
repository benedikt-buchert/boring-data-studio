# PROTOTYPE — throwaway feasibility spike

Question: can a BSL model reach a real Data Studio report with locked formulas, hidden helpers,
descriptions and correct ratio totals, and what do the real getData requests look like (U-01…U-19)?

Neither prototype branch (logic/UI) fits; this is an end-to-end spike. Nothing here is production code.

## Run

```
cd prototype/api && uv venv -p 3.12 .venv && uv pip install -p .venv/bin/python "boring-semantic-layer==0.3.19" "ibis-framework[duckdb]==11.0.0" fastapi uvicorn pandas pyarrow pyarrow_hotfix
.venv/bin/python app.py            # self-check: prints the generated Data Studio schema
.venv/bin/uvicorn app:app --port 8799 --reload
```

0. `echo <random> > prototype/api/API_KEY` (the API then requires `X-API-Key`).
1. Expose port 8799 publicly (ngrok / cloudflared / `ssh -R 80:localhost:8799 nokey@localhost.run`).
2. script.google.com → new project → paste `connector/Code.gs`, enable "Show appsscript.json" and paste `connector/appsscript.json` → Deploy → New deployment → type "Library"/head is enough.
3. Open `https://lookerstudio.google.com/datasources/create?connectorId=<DEPLOYMENT_ID>`, enter the public URL.
4. Build: table (origin × metrics, summary row on), scorecard, monthly time series on dep_date, filtered table.
5. Every getData body lands in `fixtures/*.json` — those are the golden fixtures for section 9.4.

## What the API already proves locally

- Classifier: Sum/Count → SUM metric; Mean → 2 hidden helpers + `SUM($x__sum)/SUM($x__count)`;
  CountDistinct → hidden raw dim + `COUNT_DISTINCT($carrier__value)`; calc measure → `$`-formula;
  `.all()` and Median → excluded; `compute: both` → extra `__bsl` field with `isReaggregatable=false`.
- `/data` translates fields, EQUALS/IN_LIST filters, date range; raw dims group by the source column;
  dates come back as `YYYYMMDD`; NULL stays NULL.

## Checks to record once a report exists

U-01 base fields only? · U-02 summary row from summed bases? · U-03 `__bsl` in summary row · U-05 scorecard request
· U-06 month series requests day? · U-14 hidden raw dim requested? · U-15 NULL in COUNT_DISTINCT · U-19 SUM over all-NULL (SFO).

## Findings from the real report (2026-11-14, head deployment AKfycbwVDI6M0Uddi3U99-RIH8yKVHSQrTuRs3iNxbjJih9y)

| ID | Result | Evidence |
|---|---|---|
| Builder rule (new) | `setAggregation` on a field with `isReaggregatable=false` throws in `getSchema` ("Cannot set aggregation type ... not reaggregatable"). Omit aggregation for `compute: bsl` fields. | Data Studio error dialog, Error ID f6b07b34 |
| LS-35 | Direct link with `connectorConfig` prefilled the API URL. | Data source create page |
| LS-08 | Hidden helpers (`avg_distance__sum/__count`, `carrier__value`) do not appear in the field list (10/10 fields shown). | Data source field list |
| LS-17 | Default `dateRange` = last 28 days excluding today. | fixtures/1794637700526.json |
| U-01 | **Yes.** For formula metrics Data Studio requests only base fields: `total_distance, flight_count, avg_distance__sum, avg_distance__count` — never the formula field itself. | fixtures/1794637762742.json |
| U-02 | **Yes.** Summary row = a separate getData without dimensions (fields: helpers + raw dim). Grand total `distance_per_flight` 1,200.41 = BSL 1200.41; `avg_distance` 1,614.84 = BSL 1614.84; `unique_carriers` 3 = BSL nunique 3 (not 12). | fixtures/1794637792498.json vs table |
| U-14 | **Yes.** `COUNT_DISTINCT($carrier__value)` makes Data Studio request the hidden dimension `carrier__value`. | fixtures/1794637792619.json |
| U-15 | NULL is **not** counted by `COUNT_DISTINCT`: rows with NULL carrier show 0. Same as BSL `nunique` (E-10). | table rows 5–8 |
| U-19 | `SUM` over all-NULL rows shows `null` (SFO), and `null / n` stays `null`. | table row SFO |
| U-03 / E-20 / R-09 | Mixing `unique_carriers__bsl` (isReaggregatable=false) with a raw-field metric in one table: Data Studio cannot merge rows with different values of the fixed metric → origin rows duplicate (8 rows for 4 origins), grand total collapses to one slice (flight_count 46 instead of 904, ratio 1,266 instead of 1,200) and Data Studio shows "Data aggregation issue: the data response has a bad reaggregation". API must reject this combination (R-09). | table + warning dialog |
| Requests per chart | Table with summary row = 2 getData (body + summary). Every getData = 1 URL Fetch after dropping the extra `/schema` call. | fixtures |
| Tunnel | localhost.run free tunnels rotate domains and drop; "Address unavailable" errors are transport, not connector. Use a stable host for golden-fixture runs. | error IDs 3a63f606, 221e7eae |
| U-03 | **Correct when alone.** Table origin × flight_count × `unique_carriers__bsl` (no raw fields): 4 rows, 3 each, grand total 3. The summary row is its own dimension-less getData, so BSL computes the true total; Data Studio does not sum the rows. `compute: bsl` is safe for summary rows; E-19's "sum of rows" concern applies only to client-side re-bucketing (U-06). | fixtures/1794638193916.json (summary) + 1794638193116.json (body) |
| U-05 | **Yes.** Scorecard sends getData with metrics only, no dimensions (`fields: [flight_count]`, dateRange present). Shows 904 = BSL. | fixtures/1794638511759.json |
| LS-29 | Data Studio caches per query incl. failures: after a tunnel drop the metrics-only query kept returning the cached error (new Error ID 8dbb1c0c) until the data source config changed. | scorecard |
| U-06 | **Yes, Data Studio buckets itself.** Switching the time series dimension to "Year Month" sent a new getData still asking for day-grain `dep_date`; the chart then shows 2 points (Oct ≈469, Nov ≈435 = BSL day rows summed per month). So a `compute: bsl` metric on a month series is re-aggregated by Data Studio (E-19 holds here, unlike the summary row). | fixtures/1794638628861.json + chart |
| Skipped | U-04 (>20 fields), U-07 (metric filters), U-16 (timeout), dimension filters (`dimensionsFilters` never appeared in any request; no filter control was added). | — |

## Verdict

Feasible. The whole chain works in the real product: BSL YAML → classifier → `/schema` with `$`-formulas, hidden helpers, descriptions → Apps Script builder → Data Studio field list → correct per-row and summary-row values for ratio, mean and distinct-count metrics, with totals equal to BSL. Two hard rules fall out of the live run: never `setAggregation` on `isReaggregatable=false` fields, and never let a `compute: bsl` metric share a request with raw fields (R-09) — Data Studio shows a "bad reaggregation" warning and corrupts every column. `compute: bsl` is safe for tables with summary rows (separate total query) but not for client-side date re-bucketing.

Report: https://datastudio.google.com/reporting/9559732f-1452-4c24-bab8-761cf8ab67e0 · Data source: https://datastudio.google.com/datasources/a12eede9-6afc-465f-86a5-0c5a6984acba · Apps Script: https://script.google.com/home/projects/1mwH_cLLtqaEKPttW8ZDTK66vX_YmQQQM1pq5le7ihtYxdlp-pnQZoYdr

## Showcase dashboard (report page 2, theme "Constellation")

Built live on 2026-11-14 to show every research case on one page:

| Component | Research case |
|---|---|
| Title text | — |
| Scorecards `flight_count`, `distance_per_flight`, `avg_distance`, `unique_carriers` | U-05 metrics-only requests; formula metrics on totals (E-23) |
| Table origin × flight_count, distance_per_flight, avg_distance, unique_carriers, summary row | E-22/E-23 base-field requests, summary row from a separate query; U-19 all-NULL SFO row |
| Time series `dep_date` (Year Month) × avg_distance, distance_per_flight | E-28 client-side month bucketing of day rows; ratios still correct because the bases are additive |
| Table origin × total_distance, `unique_carriers (fixed grain)`, summary row | E-26 `compute: bsl` safe without raw fields; R-09 guard in the API rejects the mixed case |
| Bar chart carrier × avg_distance | mean via hidden helpers at a second grain |
| Date range control + carrier drop-down | `dateRange` translation; `dimensionsFilters` translation (IN_LIST → BSL `in`) |

Caveat: the free localhost.run tunnel drops every few minutes; Data Studio caches each failed query ("Address unavailable", LS-52) until the chart or the data source config changes. For a stable demo run the API behind ngrok/cloudflared and update the data source URL once.

## Page 3 — "what only a semantic layer gives Data Studio"

Model additions (`api/flights.yml`): `airports` model + `joins: airports` (left, one) → dimensions `airports.city/country` exposed as `airports__city/__country` (LS-02 `__` mapping); conditional measure `delayed_flights = (_.delay > 30).sum()` → plain SUM metric; `on_time_rate = 1 - delayed_flights / flight_count` → formula `(1 - (SUM($delayed_flights) / SUM($flight_count)))`; `pct_of_total` (uses `.all()`) and `median_delay` with `compute: bsl` → fixed-grain fields, PERCENT semantic type on the share.

| Component | Shows |
|---|---|
| Table airports.city × flight_count, delayed_flights, on_time_rate, pct_of_total, median_delay + summary | joined dimension, conditional ratio, share-of-total and median per city with correct totals (100 %, 61.5) |
| Bar airports.city × on_time_rate | ratio at a joined grain |
| Table carrier × flight_count, on_time_rate, median_delay, pct_of_total + summary | same metrics at another grain; NULL carrier row |
| Scorecards median_delay 61.5, on_time_rate 0.25 | fixed-grain and formula metrics as totals |

## Verification

`verify_dashboard.py` reads every number from the dashboard DOM dump (`verification/*.json`, dumped from the report via the browser) and compares it with BSL truth from `/data` for the same date range (2026-10-17..2026-11-13):

- page 2 (dashboard): **34/34 values match**
- page 3 (semantic layer): **47/47 values match**

Run: `api/.venv/bin/python verify_dashboard.py verification/page3_semantic_layer.json`.

Stable tunnel used for the final run: serveo.net via `ssh -R 80:localhost:8799 serveo.net` (random subdomain, stable for the ssh session, no interstitial for non-browser clients).

## Second round of live checks (2026-11-14)

| Check | Result |
|---|---|
| Dimension filter from a drop-down (View mode) | Works end to end after adding IS_NULL / EXCLUDE and the LS-16 `forFilterOnly` handling. 34/34 filtered values match independent truth. |
| U-07 fixed-grain metric + filter | Filter applied by API: correct. Filter left to Data Studio: silent wrong rows. → R-11. |
| U-04 > 20 fields | 21 and 22 fields arrive in one request (LS-13 contradicted). 195/195 values correct. |
| U-16 timeout | Data Studio gives up after ~300 s with "System error"; Apps Script runs on to 330 s. → R-04 updated. |
| Bug found | `with_measures` helpers on a joined model broadcast grand totals for non-join-key dims (avg_distance under a carrier filter was unfiltered). Fixed by declaring helpers in the config; regression in `make check`. |
| Verifier | `verify_dashboard.py` now compares against `truth.py` (pandas on raw rows). The earlier version took truth from the API itself and could not catch API bugs. |

Totals: 344 dashboard numbers checked across 5 dumps, all equal to independent truth.

## Fog-of-war tests (2026-11-14, no tunnel needed)

| Question | Answer | Architecture impact |
|---|---|---|
| Max rows through Apps Script → Data Studio | 1,000,000 ok (13.7 s, ~30 MB); 1,500,000 rejected ("rows over the maximum limit") | Row cap below 1M with own error (R-14); 50 MB UrlFetch limit still untested |
| Requests per page view | One parallel getData per component (11 at once for page 2), ~1 s Apps Script overhead each, plus auth calls | API must handle N concurrent requests per viewer; 30-execution limit per user is reachable with ~3 viewers (owner's credentials) |
| Does reload hit the connector? | No. Reload and edit/view switch are served from Data Studio's cache | API cache (D-19) matters less for viewers; matters for cache misses and filter changes |
| One-to-many joins | BSL exact at the one-side grain; one-side measures over many-side dims are not re-aggregatable (3,000 true vs 11,100 summed) | Classifier must consider join cardinality (R-13) |

Not done: PATH_KEY auth flow (O-02) and the native PostgreSQL connector SQL capture (U-20/O-05). Both need things outside this sandbox: PATH_KEY needs a user re-authorising the connector in the browser; U-20 needs a Postgres reachable from Google's IPs (public TCP tunnel or a cloud instance with billing).

## PATH_KEY auth (O-02) — verified 2026-11-14

`connector/Code_pathkey.gs` (Apps Script project 1PRYEyTmHwf65twesI3pPKMsZ1TIu4MfgHR6sZ8BuQfCkp8XRN-sYaUer, head deployment AKfycbwhdBUAjfLXoqxhI_he_w7J3DT-KJCeTzn5Tgun0X64) asks the user for the API URL (path) and an API key. The API enforces the key when `prototype/api/API_KEY` exists (git-ignored; delete it to let the original no-auth connector work again).

| Step | Result |
|---|---|
| Wrong key | "Sorry, we submitted your credentials, but the credentials are invalid." |
| Right key | config step → 25/25 fields → scorecard `distance_per_flight` 1,200.41 (correct) |
| getData request | no `configParams`; URL and key come from the user's stored credentials |
| API outage | `isAuthValid` pinged the API, so an expired tunnel became a credentials prompt → R-15 |

### Adopted (2026-11-14)
The main connector (`connector/Code.gs`, deployment AKfycbwVDI6M0Uddi3U99-RIH8yKVHSQrTuRs3iNxbjJih9y) now uses PATH_KEY with R-15 (`isAuthValid` checks stored credentials only; outages become `newUserError` messages). The report re-asked once for path + key; page 3 then verified 47/47 against independent truth (`verification/page3_pathkey.json`). The variant project `BSL Prototype PathKey` is obsolete.
Why: URL and key are no longer in every data source; a URL change is one re-entry per user instead of one edit per data source; the API is no longer open to anyone with the URL; one published connector serves any API (O-02).

## Google identity token (A-3, T-1/T-3) — verified 2026-11-14

The connector now sends `ScriptApp.getIdentityToken()` on every call (next to the PATH_KEY key). The API verifies signature, issuer, expiry, audience and hosted domain (`verify_id_token` in `api/app.py`).

Switch files in `prototype/api/` (all git-ignored): `ID_TOKEN_AUDIENCE` (the script's OAuth client ID; without it only signature/issuer/expiry are checked), `ALLOWED_DOMAIN` (Workspace domain, checked against `hd`), `REQUIRE_ID_TOKEN` (token mandatory, key alone rejected). `auth_log.jsonl` records claims and verify time per request (contains emails; never commit).

| Check | Result |
|---|---|
| Token claims | Google issuer, audience = script project's OAuth client ID, verified email + `hd`, 3600 s lifetime |
| Wrong audience | 401 on every call, charts fail |
| Token-only mode, correct audience + domain | page 3: 47/47 against independent truth |
| Cost | token 5–14 ms (Apps Script); verify 30–40 ms warm, ≤0.9 s on certificate fetch |
| Bug found | `setCredentials` validated with the key only → rejected in token-only mode; fixed (R-17) |
| Not tested | viewer's credentials (needs a second Google account) |
