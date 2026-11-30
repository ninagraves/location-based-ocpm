# Settings bar

Shown on every page of the module, below the title (on the Configuration page below the configuration summary and its notices), once a configuration is applied (Nina, 2026-11-20).
Every change applies to **all pages**: the backend stores the settings per log and every content route derives with them, so no page has its own copy.
The bar will get more settings; how to add one is under "How to change".

## What it shows
Two rows:
`Settings · Location function [Level 3: + transformation locations (default)] · Transformation events are processing operations [on] · Locations: [low | high]`
`Visits · ℓ: loc (low) · High-level function [provided | identity] · κ_max [2] [events | timestamps] · Δ_max [off] · Strategy [S5 cost-optimal (λ)] λ [0.75] · |V_max| = 11 · |V_map| = 9`

| Setting | Values | Default | Effect on every page |
|---|---|---|---|
| Location function | Level 0-3, i.e. the low-level location function $loc^k$ (labels "Level 0: provided locations only" … "Level 3: + transformation locations (default)"; the hover text explains each level) | 3 | current location $loc^k$, previous location $ploc^k$, $eloc$, agreement, locatedness and flags at Level $k$ |
| Transformation events are processing operations | on / off | on (P = selection ∪ T) | on: $P$ = selected processing events ∪ $T$; off: $P$ = selected processing events only (without a selection: $P = \emptyset$) |
| Locations: low \| high | low, high | low (Nina, 2026-11-29, [[Getting Visits]]); high is disabled without high-level locations (hover says why) | high: $\widehat{hl} = agg(loc^k)$ with the provided high-level locations; low: $\widehat{hl} = loc^k$ (the identity as high-level function); also ℓ of the visits |

Hovering a label explains the setting. While a change is computed, the controls are disabled and a small spinner shows; afterwards every page reloads its content.
If deriving with the change gives blocking errors, they are listed in red below the bar and nothing changes.

## How it is calculated
- All settings are stored per log next to the configuration (`GlobalSettings`), **not in it** (Nina, 2026-11-20): the form has no level section and no "and all transformation events" switch, the summary line names neither, and "Download configuration" does not carry them. A new log starts with the defaults (Level 3, on, low, the visit defaults below); re-applying an edited configuration keeps the bar's values.
- Every derivation uses the **effective configuration** (`effective_config`): the applied configuration with the bar's level and with `include_transformations` from the bar (a processing input without selection and "on" stays `None`, i.e. the default P = T). Since 2026-11-29 it keeps the high-level locations in **both** modes (the visits with ℓ = low need agg); the pages pick $loc^k$ or $hl^k$ by the mode (`PageFilter.high`, `derivation.loc` / `derivation.hl`). Before, low mode dropped agg from the derivation. `level` and `include_transformations` in a loaded configuration file are ignored (the package functions such as `derive` still read them from `DerivationConfig`).
- Applying a configuration keeps the Locations choice (it no longer switches to high when high-level locations are added). Without high-level locations the mode is low.
- Every content route reads the derivation through `current_derivation`, which uses the effective configuration; the cache keeps the current and the previous derivation per log, so switching back and forth (e.g. low → high → low) does not derive again.

## Example
Running example with `data/running_example/configuration.json` (high-level locations A1, A2 → A, B1 → B, T unmapped; P = label ∪ T; upload `inputs/locations.csv` first).
Step by step, with the functions involved:
1. Apply the configuration (`apply_config`). `get_settings` → Level 3, transformations on, Locations low, visits with the defaults; the visits start computing in the background.
   Configuration page, overview section, key numbers: "Locations 4" (A1, A2, B1, T); processing operations 4 (cast slab, cut, label, roll). After about 0.1 s the bar shows |V_max| = 11 · |V_map| = 9.
2. Switch Locations to high (`update_settings` with `location_mode="high"`). Nothing is derived again (the derivation already has $hl^k$); every page reloads and the visits are computed again with ℓ = $hl^k$.
   Key numbers: Locations tile "High-level locations 3" (A, B, T). Instances: c1's events e3, e4, e5 have $\widehat{hl}$ = A.
3. Switch back to low: the cached derivation and the cached visits of step 1 are used again.
4. Turn "Transformation events are processing operations" off (`update_settings` with `include_transformations=False`; `updated` changes the stored settings). Processing operations: 1 (label only); in the DFG the category chip "Processing" counts 1 event instead of 4.
5. Choose "Level 1: + forward fill" (`updated` sets `level=1`, `effective_config` passes it to the derivation). Agreed located events: 12 of 17 instead of 15; c1's e3 and e4 become unlocated; the bar shows Level 1 on every page.

## Visits (Nina, 2026-11-29, [[Getting Visits]])
The second row sets how V_max and V_map are determined for the pages that show visits (Instances: visit columns, unfolded visits, visit traces; the page "Visits"; the DFG page with Nodes "Visits" and the panels of a selected location).

| Setting | Values | Default | Meaning |
|---|---|---|---|
| ℓ | from Locations | low | low: $\ell = loc^k$; high: $\ell = hl^k = agg(loc^k)$ (V and W then lifted through agg) |
| High-level function (ℓ = low only) | provided, identity | provided if high-level locations are configured, else identity | the $h\ell$ of the visits: $agg$, or every location its own high-level location |
| κ_max | integer ≥ 0, plus events / timestamps | 2, events | largest excursion a visit may absorb, counted in events or in distinct timestamps |
| Δ_max | off, or a number with s / min / h / d | off | optional bound on the duration of an excursion, on top of κ_max |
| Strategy | S1 to S5; for S4 a base strategy (S1, S2, S3 or S5); λ for S5 | S1 (Nina, 2026-11-29: fast; before S5), base S1, λ = 0.75 | how overlapping maximal visits are resolved into V_map (`visit_mapping/strategies.py`). S4 "no vehicle absorption" (Nina, 2026-11-29): a vehicle-only visit (all its own relations on vehicles) never absorbs anything; every other choice is the base strategy's (`no_vehicle_absorption(base)`, `docs/resources/visit-mapping.md`) |

**Background computation (`visit_jobs.py`).**
- Whenever a derivation becomes current (`_cache_derivation`) and after every change in the bar (`update_settings`), `visit_jobs.schedule` starts the visits in a thread pool (2 workers) and returns at once: the pages that do not need visits never wait.
- Jobs are keyed by derivation key + visit settings (`visit_key`); the 2 most recent per log are kept (`RECENT_PER_LOG`), so switching back is instant; a job that has not started yet is cancelled when another one is scheduled.
- `current_visits` (waits, only in the calling request), `ready_visits` (never waits), `visit_status` → `VisitStatus(state: not_configured | running | ready | failed, key, settings, n_maximal, n_mapping, n_handling_units, seconds, error, store)`; route `GET /{ocel_id}/visits/status` (`visit_routes.py`). The bar shows the status (spinner, |V_max| and |V_map|, or the error) and polls while running (`lib/visits.ts`, `useVisitStatus`).
- **DuckDB store** for the later Location Overview and location-based DFG: every finished job writes `<key>.duckdb` in the background after the visits are ready (`_write_store_later`, one extra thread; since 2026-11-30, so the pages get the visits about 5 s earlier on the steel log; `VisitResults.store_written` is its future, `VisitStatus.store` is empty until it is written) (folder `LOCATION_OCPM_VISIT_STORE`, default `<tmp>/location-based-ocpm/visits`; written to `.partial`, then renamed) with the tables `relations`, `maximal_visits`, `mapping_visits`, `maximal_excursions`, `mapping_excursions`, `mapping_transfers`, `maximal_pairs`, `settings`; durations as seconds (DuckDB intervals do not read back into polars). Read with `visit_jobs.read_store(path, table)`.
- Computed per job: `derive_mapping_set` (with `count_timestamps`, `max_excursion_duration`) and `analyse_mapping` (V_map), without waiting times. The analysis of V_max (`analyse_visit_set`, `VisitResults.maximal`) is computed on first use (Visits page, instance page visit columns, DuckDB file), not before the visits are ready (Nina, 2026-11-30: too slow; about 6 s of 23 s on the steel log). Running example: 0.1 s.

**Draft choices to check.** ℓ = high lifts V and W through agg and uses the identity as $h\ell$ (equivalent to "provided" on $hl^k$). Number inputs (κ_max, Δ_max, λ) apply when they lose focus or on Enter, since every change recomputes the visits.

## Filtering
The settings are not filters. The overview filter bar keeps its values when a setting changes; it is evaluated on low-level locations in both modes (a high-level filter value stands for its preimage, see `overview.md`, section 0).

## Code
- Backend `backend-modules/location-ocpm/src/ocelescope_module_location_based_ocpm/`:
  - `global_settings.py`: `LocationMode`; visit types `VisitHighLevel`, `StrategyKey`, `DurationUnit`, `ExcursionDuration(enabled, value, unit).limit()`, `VisitSettings`, `visit_settings(config, settings)` (the visit settings in effect, "identity" without agg); `GlobalSettings(level, include_transformations, location_mode, visit_high_level, kappa, count_timestamps, max_excursion, strategy, base_strategy, lam)` (stored per log); `SettingsState(configured, level, include_transformations, location_mode, high_level_available)` (what the bar shows); `SettingsUpdate(level, include_transformations, location_mode)` (a change, fields left out stay); `effective_location_mode(config, settings)` ("low" without high-level locations); `effective_config(config, settings)` (applies level and processing choice); `updated(settings, update)` (the settings after a change); `settings_state(config, settings)`.
  - `settings_routes.py`: `GET /{ocel_id}/settings` (`getSettings`, `get_settings`), `PUT /{ocel_id}/settings` (`updateSettings`, `update_settings` → `SettingsResult(applied, settings, errors, notices)`; 409 without configuration, 422 for high without high-level locations). It derives right away (or recalls a cached derivation), so errors show at the bar and pages open without waiting.
  - `state.py`: `ModuleState.settings` (per log), `ModuleState.recent`, `remember`, `recall`, `RECENT_PER_LOG`, `ModuleState.visit_jobs` (`VisitJob`).
  - `visit_jobs.py`, `visit_routes.py`: the visits (section "Visits").
  - `configuration_routes.py`: `current_derivation` (effective configuration, recent cache), `apply_config` (derives with the current settings, defaults for a new log; sets high when high-level locations are added).
  - `overview_routes.get_page_filter`: fills `PageFilter.location_mode` from the settings (no query parameter any more).
- Frontend `frontend-modules/location-ocpm/src/`: `components/SettingsBar.tsx` (`SettingsBar`, `Setting`, `VisitRow`, `CommitNumber`, `VisitBadge`, hover texts `INFO`), `lib/visits.ts` (`useVisitStatus`), `lib/settings.ts` (`useGlobalSettings`, `useChangeSettings`: refetches every query of the log after a change), `components/ModulePage.tsx` (places the bar on every page), `lib/filters.ts` (`useLocationContext` reads the mode from the settings). Level labels: `LEVELS` in `components/ConfigForm.tsx`.
- Tests: `backend-modules/location-ocpm/tests/test_global_settings.py` (the example above), `tests/test_visit_jobs.py` (defaults, background jobs, store, reuse, visit columns, routes).

## How to change
- **A new setting that is an input of the derivation** (like the level): a field in `GlobalSettings`, `SettingsState` and `SettingsUpdate`, apply it in `effective_config`, read it in `settings_state`; `pnpm run build:modules`; a control in `SettingsBar`; a test in `test_global_settings.py`. The cache key covers the whole effective configuration.
- **A new setting that only changes how pages compute or show things** (like Locations): a field in `GlobalSettings`, `SettingsState` and `SettingsUpdate`; set it in `update_settings`; either apply it in `effective_config` (if it can be expressed as a configuration change) or read `state.settings[ocel_id]` in the routes that need it (as `get_page_filter` does). If it changes the derivation, include it in the cache key (`fingerprint` is computed over the effective configuration).
- Other default for Locations: `GlobalSettings.location_mode`.
- Other visit defaults: `DEFAULT_KAPPA`, `DEFAULT_STRATEGY`, `DEFAULT_BASE_STRATEGY`, `DEFAULT_LAMBDA` in `global_settings.py`. A new visit setting: a field in `VisitSettings`, `GlobalSettings`, `SettingsUpdate`, `visit_settings`, used in `visit_jobs.compute_visits`; the visit key covers all of `VisitSettings`.
- More visit results kept per log: `RECENT_PER_LOG`; more parallel jobs: `visit_jobs.EXECUTOR`.
- More derivations kept per log (instant switching between more combinations): `RECENT_PER_LOG` in `state.py` (each one holds all level columns of the log).

## Alternatives considered
- Keeping the settings in the browser and sending them as query parameters to every route (as the filter was): every route and every new setting would need the parameters, and the backend's precomputations (e.g. the default DFG) could not know them.
- Keeping the level and the transformations switch also in the form (first version, PR #40): two places for one value; Nina removed them from the configuration (2026-11-20). Consequence: a downloaded configuration does not say which level an analysis used.
- Low mode by dropping agg from the effective configuration (until 2026-11-29): simple, but the visits with ℓ = low and the provided agg need agg in the derivation, so both modes now keep it and the pages pick the column.
- Computing the visits on request only: the first page that needs them would wait; computing them inside the derivation: every derivation (also for pages without visits) would wait.
