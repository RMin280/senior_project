# Application issues: local review, 2026-12-09

Reviewed at commit `8da7740` (main) against the live Supabase database. The app ran locally: Flask on `127.0.0.1:5000` and Next.js on `127.0.0.1:3000`. Line numbers refer to that commit.

**Status:** complete. This covers backend and frontend code reviews, live API probing, the AQI/model pipeline review, and Playwright browser testing of every page.

**Fix status (branch `fix/app-issues-2026-12`):** every issue in the summary table is fixed in code except the following.

- **H1:** the code side is fixed: `/api/health` now reports `missing_days` and `stale`. The Dec 5–7 **data backfill has not been run**, because it writes to the production DB and makes about 254 paid Google calls.
- **A5:** the model reports still need regenerating from one data snapshot, which requires a retrain. The accuracy page now labels the two evaluations separately (B8).
- **L5:** PO-box ZIPs still aren't in `zip_county.csv`. Non-5-digit input now gets a correct message, and non-Texas prefixes return a real 404.
- **M7:** partly fixed. The dashboard went from 683 KB to 578 KB, with history sent once and the unused `category` field dropped.
- **B4:** resolved by correcting `frontend/README.md`. The map page still links to the dashboard for pollutant trends.

Severity: **High** means wrong data or crashes on normal input. **Medium** means a user-visible defect or wrong data in edge cases. **Low** means cosmetic problems, contract mismatches or minor edge cases.

---

## Summary

| ID | Severity | Area | Issue |
| :-- | :-- | :-- | :-- |
| H1 | High | Data | Dec 5–7 are missing from `aqi_metrics` for 251 of 254 counties |
| H2 | High | API | `/history` returns 500 on an empty or unusual `start`/`end` |
| H3 | High | API | `/history?end=X` without `start` returns the wrong window |
| M1 | Medium | API | Forecasts are frozen at startup and can be for past dates |
| M2 | Medium | API | `/api/models/predictions/<code>?start=foo` returns 500 |
| M3 | Medium | API | Pollutant estimates show partial days, and one measured pollutant hides the others |
| M4 | Medium | API | `estimated_from` falls outside the returned window |
| M5 | Medium | Frontend | Invalid ZIP pages return HTTP 200, not 404 |
| M6 | Medium | Frontend | A failure in optional data takes down the whole dashboard or map page |
| M7 | Medium | Frontend | The dashboard sends about 10 years of history twice (683 KB) |
| L1 | Low | API | `/pollutants` returns 200 for unknown counties, and invalid `days` is silently clamped |
| L2 | Low | API | 404s and 500s are HTML, not the documented JSON |
| L3 | Low | API | Map points mix dates under one label, and the fallback can raise `KeyError` |
| L4 | Low | API | Livability understates unhealthy days per year for counties with sparse data |
| L5 | Low | API | Texas PO-box ZIPs are rejected |
| L6 | Low | Frontend | The section title reads "The next " when there is no forecast |
| L7 | Low | Frontend | The map legend has no Hazardous (301+) entry |
| L8 | Low | Frontend | The accuracy page can tag the wrong model as "Used for forecasts" |
| A1 | Medium | Model | Tomorrow's forecast is built from today's partial-day AQI |
| A2 | Low/Med | AQI | Ozone/CO 8-hour windows use end-hour labeling, not EPA's start-hour labeling |
| A3 | Low | AQI | Half-to-even rounding is up to 1 point off EPA |
| A4 | Low | AQI | Ozone above 200 ppb and PM2.5 above 325.4 are capped |
| A5 | Low | Model | Reports and the comparison parquet come from 3 different data snapshots |
| B1 | Medium | UI | A search submitted before the page is interactive is lost (the form has no `action`) |
| B2 | Medium | UI | A pasted ZIP with spaces is cut off by `maxLength` and rejected |
| B3 | Medium | A11y | The ZIP inputs have no visible focus |
| B4 | Medium | UI | The map page lacks the pollutant trends the README promises |
| B5 | Low/Med | A11y | 254 map dots are tab stops, with no skip link |
| B6 | Low | UX | The map dot (today) and the big number (tomorrow) disagree without explanation |
| B7 | Medium | UI | Trend charts use a category axis, so missing days (H1) vanish |
| B8 | Low/Med | UI | The accuracy page mixes two evaluations labeled as one |
| B9 | Low | UI | The calendar's "Go to a date" ignores the data range |
| B10 | Low | UI | The selected-site map label is clipped on mobile |
| B11 | Low | Copy | Page text contradicts the dashboard (pollutant count, training period) |
| B12 | Low | UX/A11y | Partial first month in 5Y, no forecast tick, "Latest" cell hides the day number |
| P1–P3 | Perf | API | Unbounded history range, slow `/pollutants`, redundant DB round trips |

---

## 1. High

### H1. Dec 5–7 are missing from `aqi_metrics`

- **Evidence:** 251 of 254 counties have no rows for 2026-12-05 and 12-06, and 246 have none for 12-07. For example, Harris County history (`/api/counties/201/history?start=2026-12-01`) returns 12-01, 12-02, 12-03, 12-04, 12-08 and 12-09. The Google hourly table has only partial hours for those days.
- **Impact:**
  - The history charts show a gap.
  - Forecast lag features are built across the gap.
  - `/api/health` still reports `data_through: 2026-12-09`, so nothing surfaces the problem.
- **Likely cause:** a daily `sync_google_air_quality.py` run failed or was skipped. The gap has not yet been traced to a specific run.
- **Fix:**
  - Backfill with `python sync_google_air_quality.py --hours 120` or similar. This costs about 254 Google calls.
  - Add a freshness or completeness check to `/api/health`, such as counties missing any of the last N days.
  - Alert when a sync run fails.

### H2. `/history` returns 500 on an empty or unusual `start`/`end`

- **Location:** `backend/app/__init__.py:106-113`, `backend/app/database.py:135-138`
- **Repro:**

  ```bash
  curl '127.0.0.1:5000/api/counties/113/history?start=2026-12-01&end='   # 500 (HTML)
  curl '127.0.0.1:5000/api/counties/113/history?start=nat'               # 500
  curl '127.0.0.1:5000/api/counties/113/history?start=2025-01-01T00:00Z&end=2025-02-01'  # 500 (TypeError)
  ```

- **Cause:** the route checks the dates with `pd.Timestamp` but then passes the **raw strings** to SQL.
  - `''` is treated as "provided", so `''::date` fails in Postgres.
  - `"nat"` parses to `NaT` without raising, then crashes on `.strftime`.
  - Comparing a timezone-aware date with a naive one raises `TypeError`.
  - Any string pandas accepts but Postgres `::date` rejects also becomes a 500.
- **Fix:**
  - Treat `''` as missing.
  - Reject `NaT` and timezone-aware values with a 400.
  - Pass the parsed `date` objects to the query, not the strings.

### H3. `/history?end=X` without `start` returns the wrong window

- **Location:** `backend/app/database.py:135` (the in-memory path in `store.py:123-124` is correct)
- **Repro:** `curl '127.0.0.1:5000/api/counties/113/history?end=2026-01-01'` returns `"start": "2025-01-01"`, but only 24 points starting 2025-12-09.
- **Cause:** the SQL lower bound defaults to `MAX(date) - 365` instead of `end - 365`, while Python reports `end - 365` as `start`.
- **Expected:** 365 days ending on `end`, as the README says.
- **Note:** the tests use the in-memory path, so they don't catch this.

---

## 2. Medium

### M1. Forecasts are frozen at startup and can be for past dates

- **Location:** `backend/app/store.py:64-75`, `backend/app/database.py:88`
- **Problems:**
  - **Frozen at startup:** forecasts, `data_end` and `active` are computed once at startup. In a long-running process, `forecast_date` goes stale every day until a restart.
  - **Past-date forecasts:** a county counts as "active" if its newest row is up to 60 days old. Its forecast is for `latest_date + 1`, which can be a past date, but it is served as tomorrow's forecast.
  - **Two clocks:** the in-memory forecast uses `data_end - 60`, while `has_forecast` in SQL uses `CURRENT_DATE - 60`. The database's `CURRENT_DATE` is in UTC, which is already 12-10 at about 6 pm Central. A county can report `has_forecast: true` and still 404 on `/forecast`, or the other way round.
- **Fix:**
  - Recompute forecasts after each sync, or lazily per Central-time day.
  - Only forecast counties whose newest row is today or yesterday.
  - Use one Central-time clock everywhere.

### M2. `/api/models/predictions/<code>?start=foo` returns 500

- **Location:** `backend/app/__init__.py:179`, `backend/app/store.py:231-238`
- **Repro:** `curl '127.0.0.1:5000/api/models/predictions/113?start=abc'` returns an HTML 500.
- **Cause:**
  - `pd.Timestamp(start)` is called without validation.
  - Separately, `p["actual"].round().astype(int)` will raise if any `actual` value is NaN.
- **Fix:** validate the date the same way as in H2, and drop or keep NaN rows before casting.

### M3. Pollutant estimates show partial days, and one measured pollutant hides the others

- **Location:** `backend/app/database.py:177-202`
- **Repro:** `curl '127.0.0.1:5000/api/counties/113/pollutants'`. It shows 12-07 with PM2.5 74 and no CO or ozone, while ozone is missing 11-26 to 12-01 even though PM2.5 is present.
- **Causes:**
  - **No completeness rule:** Google daily values are used directly. The 18-of-24-hours rule (`MIN_DAY_HOURS`, `sync_google_air_quality.py:110-119`) is applied only in the sync script, so days with a few hours appear as full daily AQIs.
  - **Measured check is per day:** `measured` is keyed per day, not per pollutant (`:198`). A day where monitors report only PM2.5 blocks Google's ozone for that day.
- **Fix:**
  - Apply `MIN_DAY_HOURS` to past days.
  - Key `measured` by `(date, pollutant)`.

### M4. `estimated_from` falls outside the returned window

- **Location:** `backend/app/database.py:188`, `:208`, `:217`
- **Repro:** `/pollutants?days=1` returns `estimated_from: 2026-12-08`, but every series contains only 2026-12-09. With `days=7` it says 12-02 while the data starts at 12-03.
- **Cause:** `min(estimated)` is taken before the `days` trim. The Google query window (`NOW() - days - 8h`) also pulls in an extra partial day.

### M5. Invalid ZIP pages return HTTP 200

- **Location:** `frontend/app/zipcodes/[zip]/page.tsx:47`, `frontend/app/map/[zip]/page.tsx:34`
- **Repro:** `/zipcodes/00000`, `/zipcodes/abc` and `/map/00000` all return 200 and render the not-found page with `noindex`.
- **Cause:** `loading.tsx` starts streaming before `notFound()` runs, so the status code is already sent.
- **Fix:** validate the ZIP before the Suspense boundary, for example in a parent layout, or replace `loading.tsx` with an inner `<Suspense>`.

### M6. A failure in optional data takes down the whole page

- **Location:** `frontend/app/zipcodes/[zip]/page.tsx:46` (`getMapPoints()`), `frontend/app/map/[zip]/page.tsx:29-33` (`getMapPoints()`, `getCounties()`)
- **Scenario:** if `/api/map` or `/api/counties` returns 500, the user sees the "can't load" error page, even though the components already handle missing map data (`points?.sites ?? []`). The home page (`app/page.tsx:43`) does catch this.
- **Fix:** `.catch(() => null)` on optional fetches.

### M7. The dashboard sends about 10 years of history twice

- **Location:** `frontend/lib/api.ts:96`, `frontend/features/history/components/history-section.tsx:12`
- **Evidence:** `/zipcodes/77002` is 683 KB of HTML/RSC. History from 2015 (about 300 KB for Harris) goes to `TimelineChart` as `slice(-1830)` and again to `HistoryCalendar` as the full `byDate` map.
- **Fix:**
  - Fetch only the range each component shows.
  - Or shrink the data on the server before passing it to client components.

---

## 3. Low

### L1. `/pollutants` returns 200 for unknown counties

- **Location:** `backend/app/__init__.py:148-157`
- **Problem:** `curl '127.0.0.1:5000/api/counties/999/pollutants'` returns `200 {"county_code":999,"pollutants":{},...}`. There is no `county_or_404` check. `days=0` and `days=-5` are silently clamped to 1 instead of returning 400.

### L2. Errors are HTML, not JSON

- **Location:** `backend/app/__init__.py` (`create_app`)
- **Problem:** `/api/counties/-1`, `/api/counties/abc`, `/api/nope` and every 500 return Flask's HTML pages. The README promises `{"error": ...}`.
- **Fix:** register `errorhandler(404)` and `errorhandler(500)` handlers that return JSON.

### L3. Map points mix dates, and the fallback can raise `KeyError`

- **Location:** `backend/app/database.py:231-251`
- **Problems:**
  - `map_points` combines days from `CURRENT_DATE - 2` onward but labels everything with the newest date.
  - In the monitor fallback branch, a NULL `site` reads `row["county_name"]`, which that query doesn't select, so it raises `KeyError`.

### L4. Livability understates unhealthy days per year for counties with sparse data

- **Location:** `backend/app/livability.py:77`
- **Problem:** `unhealthy_days_per_year` divides by 5 years regardless of coverage. These counties are flagged unreliable, but the number is still shown.

### L5. Texas PO-box ZIPs are rejected

- **Problem:** 77001, 76101 and 73301 return "not a Texas zip" because `data/zip_county.csv` has no PO-box ZIPs.
- **Related:** full-width digits pass the `\d` regex (`__init__.py:130`) and trigger a DB query. Use `[0-9]` or `re.ASCII`.

### L6. The section title reads "The next " when there is no forecast

- **Location:** `frontend/features/forecast/components/forecast-section.tsx:13,20`
- **Cause:** `COUNT[0]` is `""`, which is not nullish, so the `??` fallback never applies.

### L7. The map legend has no Hazardous entry

- **Location:** `frontend/features/map/components/aqi-heatmap.tsx:475`
- **Problem:** `categories.slice(0, 5)` drops Hazardous. AQI 301+ renders maroon with no legend entry, and the last segment is labeled only "201".

### L8. The accuracy page can tag the wrong model

- **Location:** `frontend/features/accuracy/components/accuracy-section.tsx:119`
- **Problem:** if `/api/model` fails but the comparison loads, `current` is undefined, and the lowest-MAE model is tagged "Used for forecasts".

---

## 4. Performance

| ID | Issue | Evidence | Location |
| :-- | :-- | :-- | :-- |
| P1 | History has no cap on the date range | `start=1900-01-01` returns all 4,358 rows | `__init__.py:106-113` |
| P2 | `/pollutants` is slow | 0.30–0.47s, against about 75ms for other DB endpoints, because of per-hour `jsonb_array_elements` aggregation over about 30 days | `database.py:177-189` |
| P3 | Redundant DB round trips | `/api/zip` takes about 140ms (two queries) and `/api/counties/<code>` about 77ms, even though counties are already in memory | `store.py:114-117`, `:156` |

---

## 5. Suspected, not yet confirmed

### Backend

- `aqi.py:128`: the fallback `mean(r["aqi"])` raises `TypeError` if Google returns a null `aqi` for an hour.
- `store.py:150-155`: the nearest-county fallback picks candidates from `active`, not from counties with a forecast. An active county with no feature row would pick itself at distance 0 with `forecast: null`. This was not reachable live, because all 254 counties are currently active.
- `store.py:154`: if the `"Counties".lat`/`long` columns are `numeric`, Decimal values may break `np.radians`.
- `rankings`/`summary` would raise `KeyError` if `aqi_metrics` has a county missing from `"Counties"`.
- `/api/counties` returns all 254 counties via a LEFT JOIN, some with null `latest_date`, while the README says "every county with data".
- `start=today`/`now`: Python parses these as 12-09 and Postgres as 12-10 UTC, so the response says start 12-09 with 0 points.
- The DB pool has no `statement_timeout`, so one slow query can hold all 8 connections for the default 30s wait.

### Frontend

- `lib/api.ts`: no fetch has a timeout, so a hung API leaves pages on the loading skeleton indefinitely.
- `getHistory` throws on 404 instead of returning `[]`, so a county with no history shows the error page instead of the existing "No history" text.
- `pollutant-card.tsx:18`: shows each pollutant's last point with no date, so a pollutant that stopped reporting looks current. It uses `points.at(-1)` while the section uses `data.latest[n]`, and these can disagree.
- `aqi-heatmap.tsx:219`: `setup()` has no catch, so a failed `/texas.json` leaves the map blank with an unhandled rejection.
- Accessibility:
  - the `aria-live` timeline readout announces on every mouse move;
  - calendar day buttons have no month in their names;
  - the "Change" link on the AQI card has a vague name;
  - two "Main pollutant" badges show when pollutants tie.
- `lib/api.ts` lacks `import "server-only"`. `API_URL` doesn't leak today, but nothing stops a future import from pulling it in.

---

## 6. Browser testing

Tested with Playwright (Chromium) at desktop and mobile (390×844) sizes. Screenshots are in `/tmp/pw/shots-*/`, which is local and not committed.

### 6.1 `/` (search) and `/map/<zip>`

For 75201, 77002, 78701, 79901 and 79101, these all match the API:

- the forecast, latest reading, error band and nearby AQI with distances;
- the up/down change;
- the dot colors, split 108 Moderate / 146 Good, the same as `/api/map`.

There was no NaN, undefined or Invalid Date text, and no hydration warnings.

#### B1. Medium: a search submitted before the page is interactive is lost

- **Location:** `frontend/features/search/components/zip-search.tsx:21`, `frontend/features/map/components/map-search.tsx:29`
- **Repro:** throttle the network to 800 ms latency and 50 KB/s, type 79901 on `/`, and press Enter right away. The same happens with JavaScript disabled.
- **Actual:** the page reloads as `/?zip=79901` with the box empty.
- **Expected:** the map for 79901.
- **Cause:** the form has no `action`, so before React hydrates it submits a GET to itself, and `/` ignores `?zip`.
- **Fix:** add `action="/map"` and a `/map?zip=` redirect, or have `/` redirect when `?zip` is present.

#### B2. Medium: a pasted ZIP with spaces is cut off and rejected

- **Location:** `zip-search.tsx:34-36` (same in `map-search.tsx`)
- **Repro:**
  - Paste `" 75201 "`: `maxLength=5` keeps `" 7520"`, and the browser shows "Please match the requested format."
  - Type `123456`: it is silently cut to `12345` and lands on "not found".
- **Fix:** trim the value and remove non-digits on input, and drop `maxLength` in favor of validation.

#### B3. Medium (accessibility): the ZIP inputs show no keyboard focus

- **Location:** `zip-search.tsx:41`, `map-search.tsx:44`, `frontend/app/globals.css:181`
- **Cause:** the inputs use `outline-none`, and `.material-field` adds no `:focus-visible` style. Links and buttons do show a focus ring.

#### B4. Medium: the map page has no pollutant trends

- **Location:** `frontend/app/map/[zip]/page.tsx`
- **Problem:** `frontend/README.md:31` says `/map/<zip>` shows the "ZIP's forecast and pollutant trends". The page renders only the forecast, the AQI scale, Nearby and the dashboard link. Pollutants appear only in dot tooltips.
- **Fix:** add the trends to the page, or correct the README.

#### B5. Low/Medium (accessibility): keyboard users must tab through 254 map dots

- **Location:** `frontend/features/map/components/aqi-heatmap.tsx:345-349`
- **Problem:** every county dot is a tab stop, in A–Z order, and there is no skip link.

#### B6. Low (UX): the ZIP's own dot and the panel disagree on category

- **Problem:** for 75201, the highlighted Dallas dot is yellow (today, 64 Moderate) next to a large "43 Good" (tomorrow's forecast). The small print says "Latest reading 64", but nothing tells the user that the dot is today and the big number is tomorrow.

#### Search and map: also confirmed

These are already listed elsewhere in this report:

- **M5:** `/map/90210` and `/map/abc` return HTTP 200.
- **L5:** PO-box ZIPs (77001 Houston, 88510 El Paso) show "We only cover Texas" (`app/map/[zip]/not-found.tsx:20`).
- **L7:** the legend shows 5 categories while the scale uses 6.

Also minor: every page's `<title>` is just "Sylph", with no ZIP or county.

#### Search and map: suspected

- **Change chips can compare against an old day:** "Up 14 AQI" compares against the last available day, which can be days back. During the H1 gap, Collin compares Dec 9 with Dec 4 without saying so (`features/nearby/components/nearby-list.tsx:33`).
- **Possibly filled-in data:** several Panhandle counties (Randall, Armstrong, Deaf Smith, Carson, Oldham) all show AQI 33 with identical history.
- **Mobile legend:** on phones the legend covers the lower-left of the map (`app/map/[zip]/page.tsx:72`).
- **Dev-only error:** every map page logs "'MapPage [Prerender]' cannot have a negative time stamp". This is likely a Next 16 dev-mode artifact.
- **Fallback untested:** the nearest-county fallback couldn't be tested, because every county currently has data from Dec 9.

#### Search and map: worked as expected

- Enter and the button both submit, and the browser blocks blank, letter and 4-digit input.
- Back and forward work.
- Choosing a dot or a Nearby row (`?site=`) works, and unknown `?site=` values fall back to the ZIP panel.
- Tooltips, zoom and the mobile layout render correctly.

### 6.2 `/zipcodes/<zip>` (dashboard) and `/accuracy`

For 75201, 77002, 78701, 79901 and 76351 (Archer), the headline numbers match the API. Every category and color follows the EPA bands. The forecast is for Thu Dec 10 and "latest" is Dec 9. Valid ZIPs showed no console errors, failed requests, hydration warnings or NaN/undefined text.

#### B7. Medium: the trend charts squeeze out missing days

- **Location:** `frontend/features/forecast/components/timeline-chart.tsx:295`, `frontend/features/pollutants/components/pollutant-trend.tsx:25`
- **Repro:** open `/zipcodes/75201` and choose **1W**.
- **Actual:** 4 measured points evenly spaced, so Dec 4 → Dec 8 looks like one day, and the forecast day takes a quarter of the width. The same happens in 1M and 3M and in the pollutant sparklines.
- **Expected:** a time scale with a visible gap for Dec 5–7 (H1).
- **Cause:** the x-axis treats dates as categories instead of using a time scale.
- **Fix:** use a numeric time axis, or insert null points for missing days.
- **Note:** this confirms the "categorical x-axis" item from section 5.

#### B8. Low/Medium: the accuracy page mixes two evaluations

- **Location:** `frontend/features/how-it-works/components/accuracy-section.tsx:88,113`
- **Problem:**
  - The headline ("43,510 days, Jan 2024 to Nov 2026, ±8, 82%") comes from `metrics.json`, which runs through 2026-11-18.
  - The bar chart ("the same 42,960 test days", LightGBM ±8.3) comes from `model_comparison.json`, which runs through 2026-11-04.
  - Both are labeled "Nov 2026", so they look like the same test.
  - The counts are county-days, not "days".
- **Related:** A5. Regenerating the reports from one snapshot fixes most of this.

#### B9. Low: the date picker leaves the data range

- **Location:** `frontend/features/history/components/history-calendar.tsx:197`
- **Repro:** type 2014-06-01 or 2027-03-01 into "Go to a date".
- **Actual:** it jumps to an empty month, even though `min` and `max` are set, and one month arrow becomes disabled.
- **Cause:** `pick()` doesn't clamp the date to the data range.

#### B10. Low: the selected-site label is clipped on mobile

- **Location:** the marker label helper in `frontend/features/map/components/aqi-heatmap.tsx`, around line 378
- **Repro:** open `/zipcodes/75201?site=El Paso County` at 390 px wide. The pin label reads "aso County", cut off at the left edge.

#### B11. Low: page text contradicts the dashboard

- `fine-print-section.tsx:22` says a county "may show one or two pollutants instead of all three", but the dashboard shows six.
- `how-steps.tsx:23` says the model is "trained on every day since 2015". The evaluated model was trained through 2022; only the final model is trained through 2026-11-18.

#### B12. Low: other UX and accessibility problems

- The 5Y range starts with a partial month (Dec 10–31, 2021) labeled "December 2021, monthly average" (`timeline-chart.tsx:103-118`).
- The forecast day has no x-axis tick.
- The "Latest" calendar cell replaces the day number, so screen readers never announce "9" (`day-cell.tsx:56`).

#### Dashboard and accuracy: also confirmed

These are already listed elsewhere in this report:

- **B5:** the 254-dot tab trap is worse on the dashboard. It takes about 259 Tab presses to reach the 1W–5Y buttons. The `plain` hero map (`app/zipcodes/[zip]/page.tsx:126`) leaves the dots focusable with no label, no role and no Enter handler (`aqi-heatmap.tsx:329-343`).
- **M5:** `/zipcodes/00000`, `abcde` and `90210` return 200. For `abcde`, "We only cover Texas" is the wrong message, because the input simply isn't 5 digits.
- Page `<title>` is just "Sylph" on every page.

#### Dashboard and accuracy: suspected

- **The "likely range" may overstate confidence:** "usually within ±X" and "likely 33 to 53" use the county's mean absolute error. With RMSE around 20, far fewer days than "usually" fall inside the band. The accuracy page also doesn't say that live forecasts run on Google inputs and should be less accurate than the test results (see `google_validation.md`).
- **El Paso's expected error doesn't match the reports:** the API gives 31.2, while `metrics.json` and `evaluation.md` say 28.5 (Harris: 11.8 vs 11.9). The served model and the reports may come from different runs (see A5).
- **Pollutant trends aren't 30 days:** the section promises "the last 30 days", but CO, NO2 and SO2 have only 5–6 points (Google estimates from Dec 2), stretched across the same width as the 28-day series.
- **Fallback untested:** no ZIP currently triggers `uses_nearest_county`. One ZIP per county was checked.

## 7. AQI computation and model pipeline

The pure functions were tested with synthetic inputs. The model and data parquet files are not in the repo, so the train/serve findings come from reading the code, not from real data.

### A1. Medium: the forecast is built from a partial day

- **Location:** `backend/sync_google_air_quality.py:119`, `backend/app/store.py:70`, `backend/app/database.py:316`
- **Problems:**
  - **Partial "today" row as input:** today's row is exempt from the 18-of-24-hours rule, and `store.py` uses the newest row as `aqi_today` for tomorrow's forecast. On a mid-day run, ozone is the highest 8-hour average of the morning hours only, well below the afternoon peak. The model was trained only on complete EPA days, so this is train/serve skew.
  - **No refresh:** `MIN_GAP_HOURS = 20` blocks a later run from refreshing the row, so the partial value stays the forecast input all day.
  - **Never cleaned up:** if the day still has fewer than 18 hours when it is recomputed later, the partial row is neither replaced nor deleted.
- **Example:** 3 hours of PM2.5 at 50 µg/m³ today writes `(1, 2026-12-09, 137, 'PM2.5')`.
- **Fix:**
  - Forecast from the last _complete_ day.
  - Delete or overwrite incomplete past days on recompute.
- **Related:** M1, where stale counties get past-date forecasts. The same logic exists in `model/src/predict.py:47`.

### A2. Low/Medium: ozone and CO 8-hour windows are labeled by their end hour

- **Location:** `backend/app/aqi.py:110-115`
- **Cause:** the code uses trailing windows that end at hour _t_, so a day's windows start at 17:00 the previous evening. EPA labels each 8-hour window by its start hour: 07:00–23:00 for ozone, all 24 hours for CO.
- **Example:** with O3 at 80 ppb from 21:00 to 05:00 and 40 otherwise, Jul 1 gets ozone AQI 51 and Jul 2 gets 132. Under EPA's rules, Jul 1 should be about 132.
- **Impact:** this may explain part of the documented ~6-point high bias against monitors.

### A3. Low: rounding is half-to-even, not EPA's half-up

- **Location:** `backend/app/aqi.py:51`
- **Examples:** O3 at 72 ppb gives AQI 104 (EPA: 105). The same happens at 76, 80, 84 and 153 ppb. CO at 1.1 ppm gives 12 (EPA: 13).
- **Impact:** up to 1 point off on common integer-ppb readings. It never changes the category.
- **Fix:** use `math.floor(x + 0.5)` or `Decimal.quantize(ROUND_HALF_UP)`.

### A4. Low: values above the top breakpoint are capped

- **Location:** `backend/app/aqi.py:52`
- **Problem:** an 8-hour O3 of 250 ppb returns 300. EPA switches to the 1-hour ozone table above 200 ppb. PM2.5 above 325.4 µg/m³ is likewise capped at 500.

### A5. Low: model reports and artifacts come from different data snapshots

| File | Data through | Rows | LightGBM MAE |
| :-- | :-- | :-- | :-- |
| `model/artifacts/comparison_predictions.parquet` | 2026-03-30 | 34,313 | 8.31 |
| `model/reports/model_comparison.md` | 2026-11-04 | 42,960 | 8.29 |
| `model/reports/metrics.json` | 2026-11-18 | n/a | n/a |

The accuracy page and the demo therefore show numbers from three different runs. Re-run the comparison and regenerate all three together.

### Model and data: suspected

- **Optimistic metrics:** test rows use observed or reanalysis weather for "tomorrow", but serving uses a real weather forecast. Expect worse live error than `metrics.json` reports, and document this on the accuracy page.
- **No early stopping:** the saved model's `best_iteration` is 3000, equal to the `n_estimators` cap, so early stopping on the 2023 validation set never fired.
- **Distribution shift:**
  - After 2026-03-31, test labels come from AirNow, which reports only O3, PM2.5 and PM10.
  - After Dec 3, serving uses Google estimates, which read about 6 points high (`google_validation.md`).
  - Both differ from the EPA labels the model was trained on.
- **UAQI mixed with EPA AQI:** `sync_google_air_quality.py:50-54` can fall back to Google's Universal AQI, where higher means cleaner. `aqi.py:128` would then average it as if it were an EPA AQI.
- **AirNow revisions never applied:** `sync_airnow_history.py:44` uses `ON CONFLICT DO NOTHING`. A Google estimate written before AirNow data arrives also wins for days before `LIVE_SINCE`.
- **18-hour rule counts any pollutant:** the rule counts hours with any reading, so the PM 24-hour average has no completeness check of its own.
- **El Paso days:** El Paso is bucketed into Central-time days, while its EPA labels use Mountain-time days.
- **DST if the DB timezone changes:** if the session timezone were `America/Chicago` instead of UTC, `t - timedelta` would collide on fall-back hours (24 instead of 25). This is fine with Supabase's default UTC.
- **Older PM2.5 labels:** EPA AirData for years before 2024 may use the pre-2024 PM2.5 table. This could not be verified without the data.

### Model and data: verified correct

- **AQI tables:** PM2.5 uses the 2024 table (35.5 → 101, 9.0 → 50, 55.4 → 150, 225.5 → 301), and the other pollutants' tables are correct.
- **Truncation:** there are no float truncation errors on the 0.1 grid.
- **Units and DST:** CO is converted from ppb to ppm in both the Python and SQL paths, and 25-hour fall-back days are handled.
- **Features:** training and serving feature lists match, lags reindex to calendar days (`features.py:35`), and LightGBM 4.7 remaps categorical county codes correctly.
- **Leakage:** the date split has no label leakage.

---

## 8. Code health

- **Tests:** the frontend has one test file (`lib/aqi.test.ts`, 3 tests), with no coverage of pages, chart transforms or the calendar. Backend tests use only the in-memory path, so the DB-path bugs H2, H3, M3 and M4 go untested.
- **Dead code:**
  - `ForecastDay` and the multi-day list in `forecast-section.tsx:25-39` never render, because only one forecast day is ever passed.
  - `AqiCard`'s `advice` prop is never passed.
  - `components/ui/input.tsx` is unused.
  - The `getPollutants` default `days = 1826` is never used.

## 9. Checked and found OK

- **SQL:** the f-string SQL in `save_weather` and `_county_rows` only interpolates hardcoded column lists, so there is no injection risk.
- **Static route:** `/demo/<path>` uses `send_from_directory` (`safe_join`), so there is no path traversal.
- **Concurrency and errors:** shared state is read-only after init, `ConnectionPool` is thread-safe, and 500s don't leak tracebacks.
- **`LIVE_SINCE`:** the upsert guard in `save_daily` is correct, and breakpoint truncation has no float errors.
- **Live data:** all 254 counties are present, categories match AQI values, coordinates are inside Texas, and every forecast date is 2026-12-10.
- **Frontend:**
  - every `"use cache"` has `cacheLife("minutes")`;
  - Leaflet loads only in the browser;
  - there are no date or timezone hydration mismatches;
  - AQI bands and colors match EPA;
  - ZIP input validation, list keys and listener cleanup are fine.
- **Lint:** `npm run lint` is clean.

## 10. Local setup changes made during this review

- Moved `.env` from the repo root to `backend/.env`, where `app/__init__.py:35` loads it.
- Added `frontend/.nvmrc` (24) and `"engines": {"node": ">=20.9.0"}` to `frontend/package.json`. Next 16 needs Node 20.9 or newer, and under Node 18 `npm ci` silently skipped the Tailwind and Rolldown native bindings.
- Changed the `typecheck` script to `next typegen && tsc --noEmit`, because `LayoutProps`/`PageProps` are generated types.
- **README gap:** on macOS, LightGBM needs `brew install libomp`, and `backend/README.md` doesn't mention it.
- `next dev` auto-generated `frontend/AGENTS.md`. It is untracked; commit it or gitignore it.
