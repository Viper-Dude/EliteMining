# EliteMining v5.9.5 voice search audit

Reviewed `2afa007..c95e339` (`852e8de`, `9ea15f3`, `c95e339`). The highest-impact faults can send a player to a different system from the one shown or announced. The installed-build test on 1 January 2027 passed. Commit `c95e339` added the help sentence after that test.

## Confirmed faults

### 1. High — Overlapping plots can send the first request to the second system

**Where.** [`app/route_tab.py:495–531`](../../app/route_tab.py#L495), [`app/voice_replies.py:20–24`](../../app/voice_replies.py#L20), [`EliteMining v5.9.5-Profile.vap:105425–105432`](../../Voiceattack%20Profile/EliteMining%20v5.9.5-Profile.vap#L105425).

**Trigger and effect.** Start an in-game plot to Alpha and submit another voice or right-click plot to Beta before VoiceAttack reads the first request. Both calls write `routePlotSystem.txt` before the delayed dispatch. Both launches then name the same profile command, which reads the file when it runs. The first confirmation still names Alpha. In a mocked reproduction, both dispatches read Beta while their callbacks confirmed Alpha and Beta respectively.

**Smallest fix.** Allow one selected-system handoff at a time and hold it until the profile acknowledges reading the destination. Give a busy reply to overlapping voice requests. Moving the write closer to `Popen` shortens the race window because the profile reads the file asynchronously.

### 2. High — An old numbered answer can remain visible or be spoken after the numbers change

**Where.** [`app/nearest_view.py:155–167,194–201`](../../app/nearest_view.py#L155), [`app/cargo_sell_planner.py:314–347,373–381`](../../app/cargo_sell_planner.py#L314), [`app/voice_replies.py:6–12`](../../app/voice_replies.py#L6), [`app/announcer.py:241–279`](../../app/announcer.py#L241), [`app/va_bridge.py:267–275`](../../app/va_bridge.py#L267).

**Trigger and effect.** Get a spoken or overlay Nearest list, then start Sell My Hold with its Search button while the first answer is still visible or queued behind another callout. The button search silently takes ownership, and the previous numbered overlay stays until its timer expires. The previous answer can also play after the cargo results are ready. Saying “Plot option one” using that answer can pick the buyer instead of the displayed or spoken hotspot. The reverse order has the same problem. The completion guards stop a late worker reply, but an answer already handed to the overlay or speech queue has no such guard.

**Smallest fix.** Invalidate the previous numbered answer whenever either search starts. Expire that result overlay and discard queued numbered replies for the old search. Handle an in-progress numbered reply without clearing unrelated mining callouts.

### 3. Medium — Asking to sell while Sell My Hold is busy can adopt the wrong reference system and reclaim newer options

**Where.** [`app/cargo_sell_planner.py:314–322,373–381,461–470`](../../app/cargo_sell_planner.py#L461), [`app/nearest_view.py:155–163`](../../app/nearest_view.py#L155).

**Trigger and effect.** Start a button search from a typed system, then say “Where can I sell my cargo” before it finishes. The busy branch makes that manual search speak its result and skips `_use_current_system()`. If a Nearest search started in between, the busy command also gives the older cargo search ownership of the option numbers without starting a new search. A mocked call verified both assignments and that neither the current-system update nor a search ran.

**Smallest fix.** Make the busy branch give its “Still searching” reply without changing `_voice` or `sell_options_latest`. An idle voice request can still run from the current system.

### 4. Medium — In-game plotting can confirm while the profile skips the plot

**Where.** [`app/route_tab.py:521–531`](../../app/route_tab.py#L521), [`app/va_process_manager.py:110–126`](../../app/va_process_manager.py#L110), [`EliteMining v5.9.5-Profile.vap:105574–105693`](../../Voiceattack%20Profile/EliteMining%20v5.9.5-Profile.vap#L105574).

**Trigger and effect.** Leave the Galaxy Map open and say “Plot option one” with a valid list. Windows still reports that the game has focus, so the app launches VoiceAttack and gives its plotting confirmation. In the profile, the entire plotting sequence sits inside `EliteAPI.GuiFocus == 0`. The open map has the state that the same macro checks as `6`, so the outer branch is skipped. Right-click **Plot in game** uses the same command and can fail silently. The same guard also skips plotting from other nonzero GUI states.

**Smallest fix.** Let the profile open the map from `0` and use the open map directly from `6`. Return a failure reason for unsupported GUI states and acknowledge the profile’s decision before the app confirms the request.

### 5. Medium — A failed destination-file write can plot a stale system or give two replies

**Where.** [`app/route_tab.py:501–508`](../../app/route_tab.py#L501), [`app/va_bridge.py:20–58,558–562`](../../app/va_bridge.py#L558), [`EliteMining v5.9.5-Profile.vap:105425–105506`](../../Voiceattack%20Profile/EliteMining%20v5.9.5-Profile.vap#L105425).

**Trigger and effect.** Deny writes to the installed `routePlotSystem.txt` while leaving it readable, including denying the atomic replacement and fallback write. The writer returns without reporting failure to the caller, and the app launches the command and can confirm the new option while the profile reads the previous system. If the file is readable but empty after a failed update, the profile can also say “No route” while the app says “Plotting route.” This path is independent of the known development-folder mismatch.

**Smallest fix.** Return a write status from the existing writer and use it to abort this plot with one reason. The internal profile command’s empty-file branch should use the same acknowledgement as other plotting failures.

### 6. Medium — Voice commands can disappear when requests overlap in the command file

**Where.** [`app/va_bridge.py:184–211`](../../app/va_bridge.py#L184), [`EliteMining v5.9.5-Profile.vap:103242–103243,103343–103344,103444–103445,103545–103546,103646–103647`](../../Voiceattack%20Profile/EliteMining%20v5.9.5-Profile.vap#L103242).

**Trigger and effect.** Have the profile write `SEARCH:REPEAT` after the app has read `SEARCH:SELL` but before it finishes handling that request. The app clears the shared file after handling Sell, wiping the unread Repeat. A temporary-file reproduction wrote the second payload from inside the first dispatch and verified the file was cleared. The mailbox predates v5.9.5. It now carries the follow-up commands for both lists.

**Smallest fix.** Atomically claim the pending file before processing it to avoid clearing a new payload after dispatch. Separate per-request files or a queue are needed if the sender must also preserve two writes that arrive before the app polls.

### 7. Medium — One null market field can discard the entire cargo search

**Where.** [`app/marketplace_api.py:312–332,1832–1842`](../../app/marketplace_api.py#L1832), [`app/cargo_sell_planner.py:355–371`](../../app/cargo_sell_planner.py#L355).

**Trigger and effect.** Return one Spansh buyer with an explicit null demand or sell price and another with a valid quote. The Spansh conversion passes the null through. The shared trading filter compares it with zero, raising `TypeError`. The worker fails the whole search and speaks “The search failed,” despite having a usable buyer. The null comparison was reproduced with a valid row in the same batch. The filtering behavior predates the voice feature.

**Smallest fix.** Treat an explicit null price or demand as unavailable in the source normalizer, or skip that row in the shared trading filter. Keep the valid rows in the search.

### 8. Low — Price age can hide an old quote or choose the wrong duplicate quote

**Where.** [`app/cargo_sell_planner.py:62–72,499–519`](../../app/cargo_sell_planner.py#L499), [`app/marketplace_api.py:1114–1122,1151–1155,1813–1827`](../../app/marketplace_api.py#L1813).

**Trigger and effect.** Compare two sale quotes using different timezone offsets. `_price_age()` sorts timestamp strings and formats only the first. A test case with quotes 24 hours 15 minutes and 23 hours 15 minutes old returned `23h` and skipped the old-price warning. A malformed timestamp can sort first and turn the age of the whole option into `?`, even if another sale uses a verifiably old quote. Malformed nonempty timestamps also pass the age filter. For duplicate station/commodity rows without market IDs, `build_plans()` likewise compares raw text and can keep the older payout and demand.

**Smallest fix.** Compare parsed UTC timestamps for both quote freshness and the oldest quote in an option. Skip malformed quotes when a specific maximum age is selected, and show unknown ages where accepted quotes lack a valid timestamp.

### 9. Low — Nearest ranks by rounded distance and can drop a closer system

**Where.** [`app/ring_finder_search.py:1105–1113,1822–1834`](../../app/ring_finder_search.py#L1822), [`app/nearest_search.py:33–38,77–87`](../../app/nearest_search.py#L77).

**Trigger and effect.** Put two eligible systems at 10.01 and 10.04 LY across the last available slot. Both rows carry `10.0` into Nearest, which then decides by system name. An isolated SQLite test selected Alpha at 10.04 LY and omitted Zulu at 10.01 LY. The table makes both distances look tied.

**Smallest fix.** Keep a numeric, unrounded distance for ranking and range checks. Round the existing display value for the table and voice reply.

### 10. Low — Spansh can stop after enough rings even when it has too few eligible systems

**Where.** [`app/nearest_search.py:40–50`](../../app/nearest_search.py#L40), [`app/ring_finder_search.py:878–882,939–955`](../../app/ring_finder_search.py#L939).

**Trigger and effect.** Give Spansh a full first page with at least three matching rings but fewer than three distinct eligible systems after merging, and put another eligible system on page two. The search stops at the raw ring count. A synthetic 500-body page reproduced this and left the next page unread. The frequency of this page shape in live data is unknown.

**Smallest fix.** Let Nearest stop paging based on distinct eligible systems after filtering and merging. Keep the ring-count cutoff for ordinary searches.

### 11. Low — Small payouts can be spoken as many times their displayed value

**Where.** [`app/cargo_sell_planner.py:505–511,523–529`](../../app/cargo_sell_planner.py#L505).

**Trigger and effect.** Sell a small amount at a low-value buyer. A 120-credit option shows 120 CR in the overlay and produces “about 1 thousand credits” in speech because the rounding code floors the spoken amount at one thousand. The isolated formatter reproduced this with no audio playback.

**Smallest fix.** Speak whole credits for totals below 1,000 and keep the short estimates for larger amounts.

### 12. Low — The help and README overstate which options and output the player gets

**Where.** [`app/localization/strings_en.json:408,2608`](../../app/localization/strings_en.json#L408), [`app/localization/strings_de.json:408,2616`](../../app/localization/strings_de.json#L408), [`README.md:323,466,1019–1023`](../../README.md#L1019), [`app/overlays.py:210–233`](../../app/overlays.py#L210).

**Trigger and effect.** Read the help under one view after searching in the other. The local help offers “Repeat results” and the plot phrases without saying they use the most recently started search across both views. The Sell My Hold README section says its Option-column numbers are the ones to use, without that condition. The README also says the overlay still shows replies with Voice Feedback off, even when the master overlay switch or a hide rule blocks it. In German the help names the correct checkbox, but the sub-tab containing it is labelled **Sprachausgabe**.

**Smallest fix.** State the shared latest-search rule where the phrases are listed and qualify the overlay with its settings. Include the **Voice Feedback** or **Sprachausgabe** sub-tab in the checkbox directions as appropriate.

## Suspicions and unverified reach

- **Spansh reserve conflicts.** A known local reserve wins if the same ring has a different reserve in Spansh, and a local ring with no reserve only inherits it from a matching Spansh ring. A mocked system with an unknown-reserve local ring and a different Pristine ring showed only the Spansh ring. That does not establish that the local ring was eligible. No live conflicting reserve record or source-authority rule was verified. [`app/nearest_search.py:48–74`](../../app/nearest_search.py#L48)
- **Two buyers in the same system.** The cargo plan can contain two stations in one system. Its route request still sends a system-to-itself leg to Spansh, although the reply overlay deduplicates the names. The current check confirms two ordinary legs with different systems. The live route service’s response to a zero-jump leg was not verified, so this is not counted as a route failure. [`app/cargo_sell_planner.py:50–56,450–459,489–491`](../../app/cargo_sell_planner.py#L450), [`app/route_tab.py:428–433`](../../app/route_tab.py#L428)

## Checks that passed and coverage gaps

All six requested suites passed with temporary config paths. The runner guarded against real VoiceAttack process launches and checked the real config file’s contents and modification time before and after. Nearest emitted SQLite connection warnings and Cargo Sell emitted Tk callback teardown warnings during its tests. Both suites exited successfully.

| Script | Passed | What the passing checks cover and where they stop |
| --- | --- | --- |
| `check_nearest_search.py` | 31 | Pristine and ring-type rules, the local and Spansh merge, radius, local-only fallback, numbered sorting and stale completion. The fake thread runs the worker from the test thread. The whole-number tie test checks the outbound filter only. The Voice Feedback test calls the mocked `announcer.say` directly for its prospector assertion, so it does not exercise a prospector announcement. See lines 148–152, 287–299 and 365–372. |
| `check_cargo_sell_planner.py` | 24 | Demand-limited sales, protected cargo, leftovers, payout order, route distance, cancelled partial results, and voice responses. The fake threads and executor stage ordering without proving worker-thread safety. The busy test repeats a voice search on the same view, and the age test uses effectively UTC timestamps. Neither covers interleaving a newer Nearest search with a busy manual sale search, or different offsets. See lines 252–262, 291–299, 357–364 and 409–437. |
| `check_voiceattack_controls.py` | 18 | Bridge routing and static profile actions. Latest-list routing is tested by setting the ownership flag directly. The suite does not drive both search entry points through a shared sequence or exercise the command-file poller. See lines 283–335. |
| `check_va_reference.py` | 10 | Profile reference categories, visibility, phrase formatting, search and both locales. The bundled DOCX and PDF were checked separately by extracting their text. |
| `check_route_planner.py` | 59 | Next-waypoint isolation, focus and missing-process failure handling, route construction and process arguments. The check named `test_a_voice_request_gets_one_answer_once_voiceattack_has_the_command` asserts `.called` booleans against a mocked send result. It would pass if the same callback ran twice and cannot show that the profile read the file or accepted the plot. See lines 400–422 and 477–494. |
| `check_search_stop.py` | 32 | Normal Stop behavior, generation checks, partial results, and suppression of further requests. It does not cover stale numbered answers after a new search starts or another selected-system plot overwriting the first. |

Additional inspection and targeted reproductions covered the following.

- Tk state for Nearest is captured on the UI thread before the worker starts. Cargo likewise passes a snapshot of cargo and filters to its worker. For the reviewed paths, widget updates are scheduled through `after`, and no worker-side widget read or update was found beyond that scheduling pattern. Cargo’s worker writes `_problem` before posting failure. The reply reads it after the UI completion, and a new cargo search cannot start while `SearchControl.running` is true. No separate race was found in this assignment.
- The ordinary Hotspots progress and error paths keep their default behavior. Nearest ignores favourites and mined-only filters and leaves the ordinary results text alone. A second Nearest start invalidates the first worker. Cargo Stop waits for the worker, can retain or show partial rows in the table, and suppresses those partial results as voice options. Stable completed rows retain their option numbers when sorted. Voice Feedback and the text overlay use their separate settings, and right-click plotting uses its existing UI failure path.
- The selected-system and next-waypoint files are separate, and selected-system plotting leaves the active planner route alone. A busy route planner and a missing ship loadout return a reason before starting, and a two-stop sale passes both destinations and the cargo adjustment for the second leg.
- The shipped `.vap` is parseable UTF-8 XML with BOM and CRLF. The scoped command elements follow `COMMAND_ELEMENT_ORDER`. Their command and action IDs are unique in the profile, and the two plotting commands’ condition pairings are consistent. Expanded bracket alternatives and aliases produced no exact phrase collisions with other enabled spoken commands in the profile. The five spoken actions write the intended payloads. The selected-system macro reads `routePlotSystem.txt`, and the next-waypoint macro reads `routeNextSystem.txt`.
- The five phrases, the Sell alias and the supported Nearest minerals agree across the shipped profile and DOCX/PDF reference. The README and v5.9.5 notes list the intended actions, and the FAQ’s binding-overlap example is consistent with the macro’s use of Galaxy Map and panel controls. Both locales have the new reply keys and help sentence. The German help preserves the English spoken phrases the profile accepts.
- The current code already shares option checking and reply formatting. For simplicity, the clearest gains are to leave the busy cargo handler as a status reply and use one parsed timestamp comparison for sale quotes. The snapshot and generation checks serve distinct purposes.

## What was not verified

- No live VoiceAttack commands, game focus changes, profile imports, TTS playback, overlay rendering or route submissions were performed. The user’s installed-build pass is the live evidence for the tested cases. The `c95e339` help sentence was checked in the locale files, not in a rebuilt installer or a rendered app window.
- No live market data or Spansh pagination was measured during the audit. Malformed and incomplete market data were exercised as fixtures. Neither the frequency of these records nor game-side payouts, carrier docking, spoken recognition of close phrases, and the interaction of the selected-system macro with a running macro was verified live.
