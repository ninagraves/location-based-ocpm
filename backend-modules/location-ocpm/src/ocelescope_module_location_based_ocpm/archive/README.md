# Archive

Code that the current concept notes (`overview/concepts/`, restructured by Nina on 2026-11-29) no longer contain.
Nina, 2026-11-29: keep it, since it is likely to be needed again, but leave it out of the tool and the demo notebooks.

Rules for this package:
- Nothing outside `archive/` imports from it; the tool (pages, Overview badges) and the demo notebooks in `notebooks/` do not use it.
- Archived modules import from the active package, so they keep working on its current frames.
- Every archived part keeps its tests (`backend-modules/location-ocpm/tests/archive/`, run in the default suite) and a demo in `notebooks/archive/`.
- Docs of archived parts are in `docs/archive/`.

## What is archived

| part | module | was in | why | tests / demo |
|---|---|---|---|---|
| Former F5 "movement disagreement" (per event) | `flags.py`, `f5_movement_disagreement` | `derivation/flags.py` | replaced by F5a and F5b (G-AS3); F1-F4 and F6-F10 stay (Nina's choice, 2026-11-29) | `test_archive_flags.py` |
| Set metrics ($N^{\nu}$, $p^{r}_{cov}$, $N^{\nu}_{int}$, ...) | `visits/set_metrics.py` | `visits/properties.py` | no metrics in the current concept | `test_archive_visits.py`, `visit_overview.ipynb` |
| Time inside and outside $hl$ | `visits/inside_outside.py` | `visits/dwell.py` | not in the concept | same |
| Visit overview (transfer, target, processing statistics, one row per visit) | `visits/overview.py` | `visits/overview.py` | not in the concept | same |
| Four transfer categories (stay, direct, vehicle, external shift) with DD-S1 | `visits/shifts_four_categories.py` | `visits/shifts.py` | the concept has three (stay, internal, external shift) | same |
| All of the above from one `VisitAnalysis` | `visits/pipeline.py`, `archived_visit_results` | fields of `visits.pipeline.VisitAnalysis` | | same |
| Agreement under the visit mapping $vl_{\mathcal{V}}$ ($p^{e}_{agr}$, $N^{e}_{agr,lost}$, $N^{e}_{agr,gain}$) | `visits/visit_agreement.py` | `visits/visit_location.py`, `VisitAnalysis.agreement`, `.agreement_metrics` | a metric of mapping sets; $vl_{\mathcal{V}}$ itself stays | `test_archive_visit_mapping.py`, `test_archive_visits.py`, `visit_mapping_metrics.ipynb` |
| Strategy S6, integrating domain knowledge | `visit_mapping/strategies.py`, `domain_knowledge`, `S6_CRITERIA` | `visit_mapping/strategies.py` (key "S6", alias "S7") | Nina is redoing S6; S1-S5 stay | `test_archive_visit_mapping.py`, `visit_mapping_metrics.ipynb` |
| Evaluation metrics of mapping sets | `visit_mapping/metrics.py` | `visit_mapping/metrics.py`, `MappingAnalysis.metrics` | "we ignore the metrics" (Nina, 2026-11-29) | same |
| Comparison of strategies by their metrics | `visit_mapping/pipeline.py`, `compare_strategies`, `mapping_set_metrics` | `visit_mapping/pipeline.py` | depends on the metrics | same |

## How to use it

Step by step on the extended running example (`data/mapping_example/`):

1. Derive a visit set as usual: `vmax = visits.pipeline.analyse_visits(relations, "loc", agg, vehicles, 3, P, storage_units=W)`.
2. The old visit outputs: `archived = archive.visits.pipeline.archived_visit_results(vmax)`; then `archived.set_metrics` (24 visits, $p^{r}_{cov} = 1$, ...), `archived.overview` (one row per visit), `archived.transfers` (four categories).
3. S6: `mapping = visit_mapping.pipeline.derive_mapping_set(relations, "loc", agg, vehicles, 3, P, archive.visit_mapping.strategies.domain_knowledge(), W)`; the key `"S6"` no longer exists, the strategy object is accepted everywhere.
4. Its metrics: `archive.visit_mapping.pipeline.mapping_set_metrics(mapping, vehicles, P).pooled` (16 visits, $p^{e}_{agr} = 39/41$, ...).
5. All strategies side by side: `table, analyses = archive.visit_mapping.pipeline.compare_strategies(relations, location="loc", agg=agg, vehicles=vehicles, kappa=3, processing=P, storage_units=W)`.
6. The agreement under $vl_{\mathcal{V}}$ of a mapping set: `archive.visits.visit_agreement.agreement_metrics(agreement_changes(analysis.relations, analysis.visits))` with `analysis = visit_mapping.pipeline.analyse_mapping(mapping, ...)`.
7. The former F5: `archive.flags.f5_movement_disagreement(derivation.relations, level)`.

## How to bring a part back

1. Move the module (or function) back to its old place (`git mv`), and change the relative imports from `...` back to `..`.
2. Add the field back to the dataclass that held it (`VisitAnalysis`, `MappingAnalysis`, `derivation.pipeline.Flags`) and compute it in the pipeline function (`analyse_visit_set`, `derive_mapping_set`, `compute_flags`); for S6, add `"S6": domain_knowledge` to `visit_mapping.strategies.STRATEGIES`; for a flag, add a badge in `overview/flag_badges.py`.
3. Move its tests from `tests/archive/` back next to the other tests and its demo from `notebooks/archive/` into the matching notebook.
4. Move its doc from `docs/archive/` back to `docs/resources/` and update the module notes.
5. Run `uv run pytest` and the notebooks.
