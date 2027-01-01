# EDData shared session and User-Agent cleanup

Status: finished 31 December 2026 (written the same day, app version 5.9.4). No patch note.

## Goal

1. Reuse connections for EDData market requests instead of opening a new one each time.
2. Replace the old hardcoded `EliteMining/5.1.3` and `EliteMining/4.79` User-Agents with the current version.

Both were suggested by gOOvER (EDData) after reading `app/marketplace_api.py`.

## Settled

- The session is for EDData only. Ardent, Spansh and EDSM keep their current calls.
- Retry once, immediately, when a reused connection turns out to be closed. Otherwise that would count as a failure and pause EDData for 60 s.
- No ETag / `If-None-Match`: storing old responses isn't worth it on top of the session.
- Keep the `EliteMining/` prefix in the EDData User-Agent: gOOvER has it allowlisted.
- Coverage and hotspot comparison is a separate task, not part of this one.

## Findings

Line numbers are from commit `74b8e75`.

### Session

- `MarketplaceAPI._fetch_eddata` (`app/marketplace_api.py:1017`) calls `tracked_request('eddata', requests.get, ...)` with `EDDATA_HEADERS` and `timeout=5`. It is the only EDData market request in that file.
- It runs in `_eddata_pool` (line 30, 8 workers), so an `HTTPAdapter` with `pool_maxsize=8` matches.
- `tracked_request` (`app/service_status.py:11`) reports the service offline on any `RequestException`. Put the retry inside the callable passed to it, so a stale connection doesn't flash "offline".
- Retry on `requests.ConnectionError` but not on `requests.ConnectTimeout` (a subclass of it) or `ReadTimeout`. A urllib3 `Retry(read=1)` would also repeat read timeouts and double the 5 s wait.
- 404, 429 with `Retry-After`, the 60 s pause and the 1 s grace period must behave as they do now.
- The footer check in `app/main.py:1912` makes its own EDData request. Leave it as it is.
- Measured 31 December 2026 on one small cached endpoint: 0.24-0.28 s with new connections, 0.01-0.02 s on a reused one. Uncached market searches were not measured and will gain less.

### User-Agents

None of these six go to EDData:

| Location | Current value | Service |
|---|---|---|
| `app/marketplace_api.py:784` | `EliteMining/5.1.3` | EDSM |
| `app/marketplace_api.py:1698` | `EliteMining/5.1.3` | EDSM |
| `app/edsm_integration.py:74` | `EliteMining/5.1.3 (+GitHub link)` | EDSM |
| `app/marketplace_finder.py:20` | `EliteMining/5.1.3 (+GitHub link)` | EDSM |
| `app/ring_finder_search.py:778` | `EliteMining/4.79` | Spansh |
| `app/ring_finder_search.py:2016` | `EliteMining/5.1.3` | EDSM |

`marketplace_api.py` already imports `__version__` from `version`; the other three files don't. All four files are CRLF.

## Checks

- `py_compile` on the four changed files.
- `scripts\check_marketplace.py`, `check_service_status.py` and `check_search_stop.py`.
- These scripts patch `requests.get`, which won't catch session requests. Update the EDData mocks, or the checks will call the live API: `check_marketplace.py:282` (and its other `marketplace_api.requests.get` patches), `check_service_status.py:90-125`, `check_search_stop.py:153` and `175`.
- Add to the existing checks: a dropped connection is retried once and succeeds without a pause or an offline status; two dropped connections pause EDData as now; a timeout is not retried.
- Optional live test: a few EDData requests in a row, to confirm the connection is reused.

## Docs

- `docs/ARCHITECTURE.md` line 149 describes how EDData requests run; add the reused connection there and update the verified revision note on line 3.
- When finished, move this file to `docs/archive/`.

## Open questions

- Patch note? Recommended: none, unless market searches are noticeably faster in the app.

## Recommended model

Sonnet 5.6, medium effort. Plan mode not needed.
