# Trace figure (draft)

Status: draft for the visit conceptualisation (`overview/concepts/Visit Mappings.md`).
Not used by any page yet; it will be discussed with Nina and changed before it goes into the tool.

## What it shows
The object traces of several handling units, one block per handling unit (top to bottom in the given order; y label: the handling unit and, below it, its object type in brackets):
- **Low-level row**: one marker per hu-event relation, coloured by its current location $loc$ at the selected level.
  Circles for ordinary locations, open circles for vehicles ($V$), diamonds for storage units ($W$), a grey × for ⊥.
  A line joins the relations of the trace; the event id is written at an angle above each marker.
  Processing operations ($e \in P$, column is_processing; Nina 2026-10-31) are stars instead, in the same colour: a star for ordinary locations and storage units (processing overwrites the diamond, Nina 2026-10-31), an open star on vehicles, an asterisk for ⊥; a legend entry "processing operation" explains the shape, the location legend keeps the plain symbols.
- **High-level locations** $\widehat{hl}$, in one of four styles (`high_level_style`; under discussion):
  - "squares": a row of squares below the low-level row, one per relation (grey × for ⊥);
  - "ribbon" (default; Nina's choice, 2026-10-29): a row below with one thick bar per run of consecutive relations with the same high-level location, labelled with its name;
  - "shading": a tinted, outlined box behind the low-level row per run, labelled with its name (no extra row);
  - "outline": the low-level markers get a thick ring in the high-level colour (no extra row).
  - Run labels ("ribbon", "shading") are only shown where they fit (Nina, 2026-10-29); otherwise the legend and the hover name the location.
    Whether a label fits is estimated from `width` (figure width, default 1200 px), `NON_PLOT_WIDTH`, `CHAR_PX` and `LABEL_PADDING_PX`, since plotly in Python does not know the rendered text width; the x range is fixed accordingly.
    In the tool (Plotly.js), the rendered width can be measured instead.
- **Visits** (optional): below the high-level row, one block of lanes per visit group (e.g. "maximal", "resolved").
  The group name is written left of its lanes (κ belongs in the title, not in the group name).
  One bar per visit from its first to its last relation, outlined (filled for the groups in `filled_groups`; dashed outline for the groups in `dashed_groups`, default "maximal", Nina 2026-10-30), coloured by its high-level location; a visit at ⊥ (high_level null; ⊥ visits have κ(⊥) = 0, Nina 2026-10-30) is grey.
  Visits sharing relations are put in different lanes, so contained and overlapping visits are visible.
- Dashed vertical lines join the relations of an event shared by several shown handling units (not for the "trace position" axis).
- Events with the same timestamp get a very light, transparent grey background box (`mark_ties`, colour `TIE_FILL`; Nina 2026-10-30): over the whole figure height on the "event order" and "time" axes; on the "trace position" axis per handling unit only (around the tied relations of that unit, its rows and visit lanes), since tied events of different units do not line up there. A legend entry "same timestamp" explains it.
- Every other handling unit (the first, third, ...) gets a very light grey background band across the plot width (`shade_rows`, colour `ROW_FILL`; Nina 2026-11-02), so that event ids far to the right can still be matched to their handling unit. `shade_rows=False` switches it off.
- A legend group "shape" explains the marker shapes that occur in the figure (Nina 2026-11-02): processing operation (star), processing operation without a location (open asterisk, grey like ⊥), vehicle (open circle), storage unit (diamond). The "location" group keeps naming the locations with their colours.
- Evaluation metrics of the shown visits (optional, both off by default; Nina 2026-11-02), e.g. of a resolved mapping set (the archived metrics, `docs/archive/visit-mapping-metrics.md`): the metrics of the whole set as a block right of the plot, below the legend (`legend_metrics`, title `legend_metrics_title`), and those of each handling unit as a list at the right end of its row (`trace_metrics`; the x axis is extended to make room, its ticks stay at the relations). Every metric shows its definition from Nina's note ("Evaluating mapping sets") and the direction in which it is better (↑, ↓, or – for descriptive metrics; `visit_mapping.metrics.METRIC_DIRECTIONS`) on mouse-over. The figure only shows the texts it is given (text, or (text, explanation)); they come from `visit_mapping.metrics.metric_lines` and `trace_metric_lines`, so nothing is computed in the figure.
- Hover on a relation: event, activity, movement/transformation, handling unit, trace position, time, both locations; on a visit bar: location, group, first and last event and positions.

Low-level and high-level locations share one colour map (ranked by frequency in the figure), so a location mapped to itself has one colour on both rows.

## How it is calculated
$\widehat{hl}((e,hu)) = agg(loc((e,hu)))$, ⊥ if $loc((e,hu)) = \bot$; $agg$ may be partial and is completed by the identity.
The trace position is the index in $otrace(hu)$ (time, then the AS4 group: movements, processing operations, rest; then event id; `order.py`). `relations_for_figure` and `add_x_positions` take `processing` ($P$, default $T$) for this order.

## Settings
- `axis`: "event order" (default; rank of the event among all shown events, so shared events line up), "trace position" (index in $otrace(hu)$, as in the visit definition), or "time" (events with the same timestamp are spread side by side around it in AS4 order, over at most `TIE_SPREAD` = half the smallest gap between timestamps; `add_tie_offsets`).
- `agg`, `vehicles` ($V$), `storage_units` ($W$): until they are inputs of the tool, passed as arguments (in the notebook read from `data/running_example/inputs/locations.csv` with `location_context`).
- `processing`: event ids of the processing operations $P$ (`relations_for_figure` / `add_processing`). If none are given, the transformation events $T$ are used (Nina 2026-10-31: in the concept $P$ is a separate input, the implementation falls back to $T$); an empty collection marks none.
- `visits`: a table with columns hu, high_level (null = ⊥), first_event, last_event, group, and optionally visit_id (Nina 2026-10-30: shown in the middle of the bar and in the hover, to talk about single visits; `show_visit_ids=False` hides it). In filled bars (`filled_groups`, e.g. resolved visits) the bar also names its location (Nina 2026-11-02): "<visit_id> · <hl>" in white bold if it fits, otherwise only $hl$, otherwise nothing; a ⊥ visit shows "⊥". Outlined bars (e.g. maximal visits) keep only their ids. `show_visit_locations=False` switches this off. `notebooks/trace_figure.ipynb` passes a hand-written table (maximal visits at κ = 2, resolved visits) for illustration; computed maximal visits (`docs/resources/visits.md`) can be passed directly after adding a `group` column, as in `notebooks/visits.ipynb`.

## Example
`notebooks/trace_figure.ipynb` (start with `uv run --with jupyter jupyter lab notebooks/trace_figure.ipynb`) demos every function and parameter on the running example (Level 3, $agg$: A1, A2 → A; B1 → B; T unmapped; $V$ = {T}, $W$ = {B1}): the preparation steps, the three axes, visits (outlined and filled), the four high-level styles, label fitting and `width`, and switching labels and links off.

## Filtering
None (draft outside the tool).

## Where it lives in the code
`backend-modules/location-ocpm/src/ocelescope_module_location_based_ocpm/visits/trace_figure.py`, one function per step:
1. `add_high_level_locations(relations, location, agg)` (in `visits/context.py`, imported here): column high_level.
2. `add_location_kinds(relations, location, vehicles, storage_units)`: column location_kind (vehicle wins if a location is in both).
3. `add_processing(relations, processing)`: column is_processing ($e \in P$; default: is_transformation).
4. `add_x_positions(relations, axis, processing)`: columns tie_rank, position and x.
5. `location_colours(names)`: location → colour (module palette, light scheme).
6. `high_level_runs(relations)`: runs of equal high-level location per handling unit (for "ribbon" and "shading").
7. `visit_lanes(visits)`: column lane (greedy interval packing per handling unit and group; containing visits above contained ones).
8. `trace_figure(relations, visits, filled_groups, dashed_groups, high_level_style, show_event_labels, link_shared_events, mark_ties, show_visit_ids, show_visit_locations, shade_rows, title, width, legend_metrics, legend_metrics_title, trace_metrics)`: the plotly figure.
`relations_for_figure(relations, location, handling_units, agg, vehicles, storage_units, axis, processing)` runs steps 1 to 4 on a relations frame (a saved level mapping or `Derivation.relations`).
`visits/context.py`: `location_context(table)` reads $agg$, $V$, $W$ from a table with one row per location (columns location, high_level, is_vehicle, is_storage; draft format), e.g. `data/running_example/inputs/locations.csv`.
Tests: `tests/test_trace_figure.py`.

## How to change it
- Marker shapes: `LOW_SYMBOL`, `HIGH_SYMBOL`, `BOTTOM_SYMBOL`; processing operations: `PROCESSING_SYMBOL`, `BOTTOM_PROCESSING_SYMBOL`, `PROCESSING_SIZE`; vertical spacing: `HIGH_OFFSET`, `LANE`, `BAR`, `GAP`, `LABEL_OFFSET`, `RIBBON`, `SHADE`; trace line: `TRACE`, `TRACE_WIDTH`.
- Metric texts: `METRIC_FONT_SIZE`, `METRIC_CHAR_PX`, `METRIC_COLOUR`, `METRIC_LINE_PX`; the block of the whole set is placed below the legend by an estimate (`LEGEND_ITEM_PX`, `LEGEND_GROUP_PX`), since plotly in Python does not know the rendered legend height; the figure gets taller if the block would not fit.
- Colours: `CATEGORICAL` is a copy of the light slots of `frontend-modules/location-ocpm/src/lib/palette.ts`.
- In the tool, the figure will be drawn in the frontend (Plotly.js, like the other charts); the Python steps 1 to 5 then become the backend's data preparation.

## Alternatives
- Playground figure (`VisitFigure.tsx` of material_flow_analysis): same idea (dots for locations, squares for high-level locations, visit bars in lanes, guides), x axis per-HU position or time only. Added here: event-order axis with shared-event lines, vehicle/storage symbols, ⊥ markers, visit groups as parameters.
