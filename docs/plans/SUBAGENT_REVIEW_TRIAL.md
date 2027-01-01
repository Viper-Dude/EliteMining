# Independent Review Trial

Goal: decide after about five high-risk tasks whether the default independent review in AGENTS.md is worth its usage. Started 1 January 2027.

Add one row per review. Count a finding as real only after confirming it in the code. Write "unknown" if token usage isn't reported.

| Date | Task | Real findings (worst one) | False positives | Review tokens | Missed bugs found later |
|------|------|---------------------------|-----------------|---------------|-------------------------|
| 1 Jan 2027 | Nearest search stage 2 (threading, VoiceAttack commands) | 1 (searching text said "nearest" instead of "nearest known") | 0; 3 more were already fixed, known or unaffected | 189k | |
| 1 Jan 2027 | Cargo voice search (threading, VoiceAttack commands) | 2 (stopping a voice search read a partial list as complete) | 0; 2 more were accepted behaviour | 121k | Plot option went to the wrong system (fault from v5.9.3, VoiceAttack side) |
| 1 Jan 2027 | Plot selected system (VoiceAttack command) | 0 | 0; 2 known limits noted | unknown | |

## Result

Pending.
