# EDData as an extra market source

Status: done 29 December 2026 (v5.9.3). Outcome:

- EDData runs in its own thread pool in `app/marketplace_api.py`. A search waits at most 1 s for it after the other sources, and a failure or `429` skips it for 60 s or the `Retry-After` time.
- `maxLandingPadSize` is null on some EDData rows and would have emptied the search in `_merge_by_freshness`; it is set to 0 on arrival.
- Empty reference-system lists (404 for unknown systems) are kept for 5 minutes, so searches over many minerals ask once.
- Market status is offline only when both sources fail; 404 and 429 count as an answer.
- Both open questions were settled as recommended: credit in the About dialog and one patch note line.
- Added 31 December 2026 (v5.9.4): EDData requests, including the footer's online check, send `EliteMining/<version>` as User-Agent (`MarketplaceAPI.EDDATA_HEADERS`). v5.9.3 still sends `python-requests`. gOOvER added bot protection and a limit of 120 requests per 10 s per IP; 20 searches at 8 at a time passed without a 403, 429 or challenge, and gOOvER is keeping the API open.

## Goal

Market searches also ask EDData (`https://api.eddata.app/v2`) alongside Ardent, Spansh and the local cache. Its coverage is small now (977 markets on 29 Dec 2026) but expected to grow.

## Settled

- Extra source, not a replacement. Ardent stays.
- Ask both on every search (no "only when Ardent fails" switching) and merge with `_merge_by_freshness`, so the newest price per `marketId` wins.
- Do not use EDData's Powerplay fields: old values are never cleared, and two endpoints lack them. Keep the current Powerplay lookup.
- An EDData failure must not delay or empty the other sources' results.

## Findings

Full API test: [EDDATA_API_REPORT.md](../feature-ideas/EDDATA_API_REPORT.md) (local only). Paths and field names match Ardent's.

In `app/marketplace_api.py`:

- `_fetch_ardent` sets `_source` and builds the URL from `ARDENT_URL`; it is the natural place to share with EDData.
- Callers: `search_buyers`, `search_sellers` (nearby plus reference-system list) and the two `*_galaxy_wide` searches. Each has a `max_workers` count to raise.
- `_short_cached` keys (`ardent_local`, `ardent_local_exports`) must differ per source.
- The reference-system rows need the same fix-ups for both sources (`distance`, `systemName`, `sellPrice` on exports).
- `_backfill_eddn_cache` stores the merged rows with their `_source`; `format_market_source` in `app/app_utils.py` shows it in the tooltips.

EDData differences:

- `maxDaysAgo` is capped at 14 (we send 30 for "Any").
- Galaxy searches return 100 rows unless `limit` is sent (maximum 500).
- Unknown reference system gives 404. Nearby searches accept `x`, `y`, `z` instead; the reference-system list does not.
- Optional filters `minLandingPadSize` and `stationType` exist; not needed, we filter ourselves.
- Rate limit: 180 requests per minute. Searches that loop over many minerals or systems (Best Mining System, Acquisition, Mineral Prices) can burst; check `429` handling there.

Elsewhere:

- `_check_market_api_status` in `app/main.py` tests Ardent only. It should show online if either answers, so the footer is not "offline" while Ardent's market endpoints return 500 (they did on 29 Dec 2026).
- `_fetch_ardent` requests go through `tracked_request('market', ...)`; check that an EDData failure does not mark the service down when Ardent works, and the reverse.

## Open questions

- Credit EDData in the About dialog (`app/app_dialogs.py`, both lines that name Ardent)? Recommended: yes.
- Patch note: recommended one line, e.g. "Commodity Market searches also use prices from EDData."

## Checks

- `scripts\check_marketplace.py`, `check_price_newest_wins.py`, `check_search_stop.py`, `check_service_status.py`; plus the acquisition, merit miner and best mining checks if their calls change.
- Failure paths: EDData down, Ardent down, both down.
- Update the external services section of `docs/ARCHITECTURE.md`.

## Recommended model

Opus 5.6, high effort (threading and cache writes). Plan mode not needed.
