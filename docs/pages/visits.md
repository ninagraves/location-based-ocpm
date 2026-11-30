# Visits page

Status: **draft** (2026-11-29). Nina asked for "a draft page for the visits page in which we get an overview of the computed visits"; the content below is Claude's suggestion, to be reviewed.
The page shows the visits of the settings bar (`settings-bar.md`, section "Visits"): the maximal visits V_max and the mapping set V_map chosen from them by the strategy.
While the visits are computed in the background it says so and waits.

## Page structure
1. Settings bar, a line saying what the page shows.
2. **Key numbers** (hover for the definition).
3. **Locations**: one row per location of V_map (⊥ for unlocated visits), sortable, 15 per page; a click on a row selects the location on the DFG page (Nodes: Visits; it opens there with the DFG of its visits, its profile and example visits, `location-graph.md`).
4. **Charts**, two per row, each saveable as PNG or SVG (buttons at its top right).
5. **Example visits** (Nina, 2026-11-30): the most frequent visit variants of all locations (default) or of the location chosen in the menu next to the title, as on the DFG page (`location-graph.md`, section "Example visits"). With all locations the location is part of the variant, and the line below each row name says where the visit is ("c7 · v2 at B").

## 1. Key numbers
`visit_overview.key_numbers(results)`:

| Key number | Meaning |
|---|---|
| maximal visits | $|\mathcal{V}_{max}|$ over all handling units |
| visits (V_map) | $|\mathcal{V}_{map}|$ |
| handling units | handling units with visits |
| visits per HU | mean $|\mathcal{V}_{map}(hu)|$ |
| HUs resolved | handling units whose $\mathcal{V}_{max}(hu)$ is not disjoint (`set_properties.is_disjoint`), so the strategy had to choose |
| locations | locations with visits (⊥ not counted) |
| interrupted visits | visits of V_map with an absorbed excursion |
| excursions | excursions absorbed by V_map |
| internal / external shifts | summed over V_map |
| vehicle-only visits | visits whose relations at their location are all on vehicles |
| unlocated visits | visits to ⊥ |
| native relations | share of the relations of V_map at their visit's location |
| median duration | entry to exit |
| computed in | time of the background job |

Example (running example, defaults: ℓ = loc, provided high-level function, κ_max = 2, S1): 11 maximal visits, 9 visits of 6 handling units (1.5 per HU), 3 locations, 2 interrupted visits with 2 excursions, 2 / 2 shifts, 2 vehicle-only visits (T), 1 unlocated visit (c5).

## 2. Locations
`visit_overview.location_table(results)`: per location its visits, handling units, maximal visits, median and mean duration, median events (relations per visit), the share of interrupted visits, excursions, internal and external shifts, and the shares of vehicle-only visits and of visits with a processing operation at the location.
Example: A 3 visits (c1, c2, s1), 67 % interrupted, 2 excursions; B 3; T 2 (100 % vehicle-only); ⊥ 1.

## 3. Charts
`visit_overview.overview_charts(results)`:
- *Visits per location*: the 25 locations with the most visits (no "other" bar), with a "colour by" menu (object type, with / without excursions, vehicle-only, processing; `location_graph.profile.COLOUR_OPTIONS`).
- *Visit durations*, *Events per visit*: histograms with the same menu.
- *Visits per handling unit*: histogram by object type.
- *Maximal visits*: V_max by their relation to the other maximal visits of their handling unit (contained in another, overlapping another, neither); only the contained and overlapping ones need the strategy.

## 4. Filtering
None: the page uses all visits of the settings bar (the overview filter bar does not apply).

## 5. Code
- Backend: `visit_overview.py` (`key_numbers`, `location_table`, `maximal_relations`, `locations_figure`, `visits_per_hu`, `overview_charts`; reuses `location_graph/profile.py`: `visit_groups`, `coloured_figure`, `duration_figure`), route `GET /{ocel_id}/visits/overview` in `visit_routes.py` (`VisitOverview(key_numbers, locations, charts)`). Test: `tests/test_location_graph.py::test_visit_overview`.
- Frontend: `routes/Visits.tsx` (`VisitsContent`; page state `dfg.nodes.<log>` and `dfg.selected.<log>` for the click on a location, `visits.examples.location.<log>` for the location of the example visits; `components/ExampleVisits.tsx`); registered in `index.ts` (`visitsRoute`).

## 6. How to change
- Another key number: a value in `key_numbers`, a field in `VisitKeyNumbers` (`visit_routes.py`), `pnpm run build:modules`, a `KeyNumber` in `Visits.tsx`.
- Another column: an aggregation in `location_table`, a field in `VisitLocationRow`, a column in `Visits.tsx`.
- Another chart: an entry in `overview_charts`; the page shows every chart it gets.

## 7. Alternatives considered
- Showing the archived visit overview (`archive/visits/overview.py`): it depends on the four archived transfer categories, so the page starts from what the current concept has.
