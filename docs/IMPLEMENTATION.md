# STATS IA BRAIN: implementation progress

Specification: `docs/STATS_IA_BRAIN.yaml`. Last update: 2026-12-16.

Status values: EXISTING_AND_VERIFIED, EXISTING_BUT_INCOMPLETE, MISSING, IMPLEMENTED, TESTED, BLOCKED.
"TESTED" means automated tests cover it (`backend/tests/test_brain.py`, `backend/tests/test_data.py`).

## Baseline (before any change)

```
cd backend && python -m pytest -q      ->  15 passed
```

## Defect found in the audit (module 26)

`validation.py` wrote the newly trained models (`data/models/nba.json`, `nfl.json`) **before** deciding whether they
passed. A worse retrain could therefore overwrite the production model. Fixed: retraining now produces an immutable
challenger version and production only changes if the challenger beats the champion on the same test data
(`statsia/registry.py`, `validation.run`).

## After the changes

```
cd backend && python -m pytest -q      ->  29 passed   (15 original + 14 new)
```

End-to-end with real data, in a copy that cannot touch production (2026-12-15):
- Weekly validation, real seasons [2025, 2026, 2027 | 2024, 2025, 2026], 94 s: challenger `v1-842556f0` trained,
  evaluated beside champion `v0-98d765a5` on the same test, **rejected: "sin mejora medible: se mantiene el campeón"**.
  Production files unchanged (`git status data/` clean).
- Full daily analysis with the critic (11 s): 15 candidates reviewed, 5 published, all APPROVE; every new prediction
  row carries `stage=PRELIMINARY`, `model_version=v0-98d765a5`, `critic=APPROVE`.
- Integrity check on a local database copy found 2 rows that differ from the git copy (left by a local test run on
  2026-12-14): the check detects tampering as designed.

Real prospective results on the server (`history.json`, 2026-12-15): 13 settled predictions, 8 won / 5 lost,
hit rate 61.5 % vs 75.3 % promised, Brier 0.2477. **13 cases are not enough to claim anything**; the monitor raises a
calibration drift alert automatically once there are ≥ 30 and the gap is statistically clear.

## Audit 2026-12-16 (finalization directive)

Restore point: git tag `restore-2026-12-16`. Tests before: 31 passed. Each finding reproduced on the real log
(`data/log/predictions.jsonl`, 120 rows) and covered by a test that fails on the old code.

| Finding | Reproduced | Root cause | Fix | Test |
|---|---|---|---|---|
| History unreadable on the phone since 2026-12-15 (bar, won/lost gone) | yes: `history.json` had 180 `NaN` | old rows have no stage/model/critic → pandas NaN → invalid JSON | `today._write` / log writes turn NaN into null, `allow_nan=False` | `test_published_files_are_always_valid_json` |
| Duplicate version ids | yes: `2026-12-14 nba:5041955` in the git log, `nba:4397002` in the server database | a replaced pick that came back restarted at v1; picks were also created after tip-off | version = last version of any status + 1; nothing is created or changed once the game started; late rows count as void | `test_no_prediction_after_start_and_versions_never_repeat` |
| Metadata of 61 rows lost on restore | yes: exactly 61 (stage, model_version, critic) | `db.upsert` used only the columns of the first row (an old row without them) | upsert uses every column; `restore_log` refills empty fields from git (never changes predictions) | `test_real_log_restores_completely_and_old_repeats_are_not_tampering` |
| Integrity flagged the old duplicates as tampering | yes | identity was (pick, version) | identity is (pick, version, published_at); old repeats listed apart in `repeated_versions` | same test (real tampering still detected) |
| Memory not used in predictions | yes | by design: no evidence yet | shadow test: every prediction stores the learned bias (`memory_bias`); `learning.shadow` compares error with/without it on real results; status shown in Cerebro; applying it needs ≥ 30 results and gain ≥ 2 SE | `test_shadow_correction_needs_real_evidence_and_never_changes_predictions` |

The 59 rows without stage/model/critic were all published before that code existed (2026-12-14 16:30 →
2026-12-15 05:41); they are kept as they are (history is never rewritten).

Tests after: 33 passed.

## Lab and professional validation (2026-12-16)

- **Lab (module 13, bounded):** every weekly validation also trains variants of `prior_min` (30 / 60 / 120 minutes of
  position average mixed into each player's rate) as challengers on the same test. A variant reaches production only
  through the registry gate with a stricter minimum gain (MIN_GAIN × number of variants, multiple-testing control).
  Results: `data/models/lab.json`, registry versions, `experiments` table, Cerebro tab. Real run on a copy (158 s):
  30 and 120 rejected ("sin mejora medible"); production unchanged.
- **Validation (module 15):** per stat, 80 % prediction-interval coverage (discrete PIT), Brier gain over the simple
  model with a 95 % block bootstrap by game, and month-by-month stability (fixed parameters, not a refitting
  walk-forward). Real result, NBA test 2027: the model beats the simple one in every stat (CI excludes 0) and every
  month (3/3); interval coverage pts 74 %, PRA 76 % (too narrow: overconfident), reb 82 %, ast 85 %, 3pm 87 %.
- Not done: refitting walk-forward, quantile loss, lab variants of HALFLIFE (needs features per variant),
  prospective recalibration from real results (real hit rate 58 % vs 75 % promised over 19 cases).

Tests: 35 passed.

## Learned caution from real results (2026-12-16)

`learning.recalibration`: from every settled published pick (evaluations), the logit shift that would make the promised
probability match the real hit rate (smoothed), weighted n / (n + 50) and only downwards (never inflates). It is learned
on the uncorrected probability (`predictions.recal_shift`), so it cannot undo itself. `today._choose_line` applies it to
every line before the 65 % threshold and the Top 5; the Trabajo tab applies the same shift (`math.recal`) and still
matches the server. Real numbers today: 19 results, promised 75.4 %, real 57.9 % → shift −0.23 (75 % → 70.5 %).
Tests: `test_recalibration_*` (37 passed).

## 28-module matrix

| # | Module | Status | Evidence / blocker |
|---|--------|--------|--------------------|
| 01 | Primary mission | EXISTING_BUT_INCOMPLETE | Loop collect → predict → critic → publish → settle → evaluate → memory → patterns runs every cycle; models improve only through the gated weekly challenger. Research lab (13) missing. |
| 02 | Central architecture | EXISTING_BUT_INCOMPLETE | DATA (espn, nba, nfl, kalshi, db), MATH/NBA/NFL (nba_model, nfl_model), PARTICIPATION (minutes / opportunities models), CONTEXT (defense, pace, usage, rest, spread), MEMORY+ERROR (`learning.py`, TESTED), CRITIC (`critic.py`, TESTED), VALIDATION (backtest, validation), MODEL_REGISTRY (`registry.py`, TESTED), MONITOR (`monitor.py`, TESTED). Missing: TACTICAL_ENGINE, RESEARCH_LAB. |
| 03 | Real data sources | EXISTING_BUT_INCOMPLETE | ESPN (schedules, box scores, rosters, injuries, depth charts), nflverse (snaps, opportunities, injury reports, spread/total, weather fields), Kalshi (markets). Source status + time published in `today.json`. Missing: per-record publication time and verification status; coaching changes, trades and public statements (no authorized structured source configured). |
| 04 | Complete player coverage | EXISTING_AND_VERIFIED | `coverage` in today.json: identified / analyzed / out / pending / insufficient + %; all roster players, not by fame. |
| 05 | Advanced NBA engine | EXISTING_BUT_INCOMPLETE | minutes × recency-weighted rate with shrinkage, opponent defense by position, pace, teammate usage, home, B2B, return from absence; PTS, REB, AST, 3PM, PRA. Missing: PR, PA, RA; TS%, usage rate, 3/15/30-game windows. |
| 06 | NBA minutes prediction | EXISTING_BUT_INCOMPLETE | Normal(μ, σ) clipped [0, 48], blowout, trend, return from absence; backtest minutes MAE/bias. NEW: per-player learned minutes bias (`player_memory.minutes_bias`) and minutes drift alert (TESTED). Missing: quantiles/scenarios published, interval coverage, coach-level bias, foul trouble / overtime. |
| 07 | Advanced NFL engine | EXISTING_AND_VERIFIED (core) | opportunities (NegBin) × efficiency; Binomial receptions, Gamma yards, Poisson TD; game script via spread/total; snaps. Missing: routes, red-zone usage, completions, QB rushing, OL/pressure. |
| 08 | Permanent individual memory | IMPLEMENTED, TESTED | SQLite tables `predictions`, `results`, `evaluations`, `player_memory` (shrunk bias, k = 5), `patterns`, `experiments`; predictions also append-only in git (`data/log/predictions.jsonl`, restore tested). DB persists in the Actions cache. Missing: team/coach profiles; separate backup of the DB beyond the cache (evaluations and memory are fully rebuildable from predictions + results). |
| 09 | Learning from errors and successes | IMPLEMENTED, TESTED (steps 1–9; step 10 as shadow test) | `learning.evaluate`: signed/absolute/squared error, Brier term, participation error, cause (minutes, snaps, efficiency, variance, availability, success) from real evidence; incremental; never touches predictions. Patterns need n ≥ 5 and \|t\| ≥ 2; each proposes an experiment. Steps 10–11 (validating and adopting corrections) BLOCKED by module 13. |
| 10 | Critic | IMPLEMENTED, TESTED | `critic.review` before publishing: availability, validation, data quality, sample size, impossible projection, overconfidence, easy line, player's own record vs the line, role change (minutes), out-of-distribution, failed sources → APPROVE / FLAG_UNCERTAINTY / REJECT. Rejected never enter; flagged go last; Top 5 never filled artificially. RECALCULATE / MARK_PRELIMINARY not used (stages cover preliminary). |
| 11 | Multiple mathematical models | MISSING | Only the parametric engine + simple 10-game baseline. XGBoost/LightGBM/RF need new dependencies and compute; not added autonomously. |
| 12 | Monte Carlo | EXISTING_AND_VERIFIED | NBA: exact Gauss–Hermite integration (server) and 20 000-simulation replica (Trabajo tab, matches server within MC noise); NFL analytical distributions kept. |
| 13 | Stats IA Lab | IMPLEMENTED, TESTED (bounded: prior_min variants) | `validation.lab`: weekly variants as challengers, stricter gate for multiple testing, `lab.json` + `experiments` + Cerebro. Missing: more settings (HALFLIFE), other model families. |
| 14 | Champion–challenger | IMPLEMENTED, TESTED | `registry.py`: immutable versions with sha256, same-test evaluation, no lost validations, per-stat degradation limit (TOL 0.002 Brier), measurable gain required, promote/reject/rollback (`cli models`, `cli rollback`), tampered versions refused. Real e2e run rejected an equal challenger. Missing: shadow / gradual deployment, multiple-testing control, automatic rollback on prospective deterioration. |
| 15 | Professional validation | IMPLEMENTED, TESTED (partial: no refitting walk-forward) | Chronological fit / calibration / untouched test seasons; MAE, RMSE, bias, Brier, log loss, ECE, reliability table, favorites ≥ 65 %. NEW: prospective windows 7/30/90/180 from real results (`brain.json`). Missing: walk-forward, block bootstrap, quantile loss, interval coverage, 365-day window. |
| 16 | Deterioration detection | IMPLEMENTED, TESTED (partial) | `monitor.drift`: calibration drift (n ≥ 30, z ≥ 2) and minutes drift, last 30 days. Missing: data/concept drift, role/trade/depth-chart drift. |
| 17 | Daily Top 5 | EXISTING_AND_VERIFIED + critic | ≤ 5 unique players, NBA + NFL, validated stats only, p ≥ 65 %, no easy lines, fewer than 5 when needed; Kalshi only for links. |
| 18 | Intelligent updates | IMPLEMENTED, TESTED (partial) | Continuous cycle re-analyzes every ~95 s (more often than 120/60/30/15). NEW: stage per version PRELIMINARY / UPDATED / FINAL_PRE_GAME, stage change creates a revision; the settled version is the last one before start (frozen). Injury-change trigger and ntfy notifications exist. |
| 19 | Cloud autonomy | EXISTING_BUT_INCOMPLETE | GitHub Actions: 320-min loop, self-relaunch, hourly cron backup, concurrency group, data published to the `data` branch. Server ran continuously on 2026-12-14/15. Not formally verified with every user device off; no task queue / dead-letter; DB lives in the Actions cache (evicted after 7 days unused). No paid services used. |
| 20 | Automatic evolution cycle | EXISTING_BUT_INCOMPLETE | Every cycle: collect, verify sources, analyze, critic, publish, settle, evaluate, memory, patterns, monitor. Weekly: train challenger, validate, promote only if better. Missing: experiments (13). |
| 21 | Immutable prediction history | IMPLEMENTED, TESTED | Append-only versions with reason, NEW stage / model_version / critic columns (backward-compatible migration), `history.integrity` detects altered or deleted versions. Statuses won / lost / void / pending / replaced. Missing: CANCELLED / DISPUTED, prediction intervals and feature snapshot per row. |
| 22 | Brain dashboard | IMPLEMENTED | "Cerebro" tab, dark mode, only `brain.json` data: status (live dot only if last run < 15 min), model + events, learning causes / patterns / experiments, real performance 7/30/90/180, error evolution, real calibration, drift, integrity, critic. Checked in the browser (no errors). Missing: model comparison and NFL participation charts. |
| 23 | Player interface | EXISTING_AND_VERIFIED | Photo, logos, AM/PM time + countdown, target, projection, probability, participation, availability, data quality, last update, last 5/10 per stat, distribution, factors, draggable target with the model's probability. Missing: prediction interval, reasons for changes in the card. |
| 24 | Kalshi integration | EXISTING_AND_VERIFIED | Match by player, team, date, stat, line, status; verified link or "sin mercado"; never used in probabilities. |
| 25 | Security and stability | EXISTING_BUT_INCOMPLETE | No secrets in the frontend; GitHub token only in Actions; model artifacts hashed; history integrity check; timeouts and retries in HTTP. Missing: pinned dependency versions (requirements use >=), vulnerability scanning. |
| 26 | Audit and testing | IMPLEMENTED | Audit done; defect fixed; 15 → 29 tests; real e2e validation and analysis runs recorded above; browser checks of every section in ES/EN. |
| 27 | Final report | IMPLEMENTED | This document. |
| 28 | Permanent intelligence directive | EXISTING_BUT_INCOMPLETE | Enforced: append-only history, integrity check, gated reversible promotions, no fabricated data. Autonomous research (13) still missing. |

## Next steps (in priority order)

1. Module 13 + 09 steps 10–11: a bounded weekly lab job that tests the proposed corrections (e.g. per-player bias) as
   challengers through the same registry gate.
2. Module 11: a second model family evaluated as a challenger (no new heavy dependencies unless approved).
3. Module 15: walk-forward evaluation and prediction-interval coverage.
4. Module 19: back up `history.db` outside the Actions cache.
