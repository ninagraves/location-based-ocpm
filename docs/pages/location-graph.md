# Location graph page

Status: **draft** (2026-11-29), built from Nina's sketch `overview/concepts/General/Location Graph.md`; formalised with a worked example in `claude_notes/location-graph.md` (outside this repo), which also lists the open decisions D1 to D5.
The page needs the visits of the settings bar (`settings-bar.md`, section "Visits"); while they are computed in the background it says so and waits without blocking the other pages.

## Page structure
1. **Location graph**: toolbar (with the switch *Unlocated*: drop HUs | project | ⊥), graph and sidebar "Discovery Settings", the same components as the DFG page (`DfgWorkbench`). One node per location; the activity list of the sidebar selects locations. Above the graph: handling units shown and left out.
2. A **click on a location** selects it (pink outline; a second click unselects it). Below the graph then:
   - **Visits to h**: a second DFG workbench, of the visits to h (one object per visit, "c1 · v1"), with the switch *Include excursions* (default off).
   - **Profile of h**: key numbers and nine charts.

## 1. What the graph shows
Steps (`claude_notes/location-graph.md`, sections 1 to 5):
1. Visit-location sequence $vls(hu) = \langle hl(\nu_1), \dots, hl(\nu_r) \rangle$ of V_map: one entry per visit.
2. Unlocated relations: *drop* every handling unit with a relation at ⊥ (default), *project* the sequences on the located visits, or keep ⊥ as a node.
3. to 5. As on the DFG page: projection on the selected locations (default: most frequent 40 %, 3 to 10, per type), variant threshold (default 80 %), arcs with Arcs (projection) and Arcs (display) applied in the browser.

Example (defaults): vls(c1) = ⟨A, T⟩, vls(c2) = ⟨A, B⟩, vls(c3) = ⟨T, B⟩, vls(c4) = ⟨B⟩, vls(s1) = ⟨A⟩; c5 (⟨⊥⟩) is left out with *drop*.
coil arcs at 100 % variants: ▶ → A 2, ▶ → T 1, ▶ → B 1, A → T 1, A → B 1, T → B 1, T → ■ 1, B → ■ 3.

## 2. Visits to the selected location
Every visit ν of V_map at h is an object of its handling unit's type, with the events of its relations as trace.
With *Include excursions* off, the excursions and the relation right after each excursion (the event moving the handling unit back into h) are removed first.
Example (h = A): c1 · v1 = ⟨e3, e4, e5, e7, e8, e9, e11⟩ with excursions, ⟨e3, e4, e5, e11⟩ without.
All settings of the DFG page apply, including the event categories.

## 3. Profile
Key numbers (visits, handling units, interrupted visits, excursions, internal / external shifts, native share, median and mean duration) and the charts *Excursions per visit*, *Shifts per visit*, *Visit durations*, *Visits per handling unit* (per object type), *Entries and exits* (previous and next visit), *Time on excursions*, *Excursion targets* (all / without vehicles), *Handling units present* (occupancy over time), *Activities during visits* (processing operations in pink).
Definitions and the values for A: `claude_notes/location-graph.md`, section 7.
Rankings show the top 10, without an "other" bar.

## 4. Code
- Backend (`backend-modules/location-ocpm/src/ocelescope_module_location_based_ocpm/`):
  - `location_graph/sequences.py`: `Unlocated`, `visit_location_sequences(visits, relations, unlocated)` → `LocationSequences(steps, dropped)`, `location_graph_frames(sequences)` (a `dfg.graph.LogFrames` with one synthetic event per visit).
  - `location_graph/visit_dfg.py`: `visit_relations_at(resolved, high_level, include_excursions)`, `visit_dfg_frames(derivation, rows)`, `visit_numbers`.
  - `location_graph/profile.py`: one data and one figure function per chart (table in the module docstring), `key_numbers`, `location_profile`.
  - `location_graph_routes.py`: `POST /{ocel_id}/location-graph` (`LocationGraphRequest` = `DfgRequest` + `unlocated` → `LocationGraph`), `POST /{ocel_id}/location-graph/visits` (`VisitDfgRequest` + `high_level`, `include_excursions` → `VisitDfg`), `POST /{ocel_id}/location-graph/profile` (`LocationProfile`); caches per visit key with `dfg_routes._cached`.
- Frontend (`frontend-modules/location-ocpm/src/`): `routes/LocationGraph.tsx` (`LocationGraphContent`, `VisitDfgPanel`, `LocationProfilePanel`), `routes/DirectlyFollowsGraph.tsx` (`DfgWorkbench`), `components/DfgGraph.tsx` (`onSelectActivity`, `selectedActivity`).
- Tests: `tests/test_location_graph.py`.

## 5. How to change
- Another treatment of unlocated relations: a value of `Unlocated` and a branch in `visit_location_sequences`; the control in `LocationGraphContent`.
- Variants before the projection (decision D1): `dfg/graph.included_traces` (shared with the DFG page, so add a switch rather than changing the order for both).
- A new profile chart: a data and a figure function in `profile.py`, an entry in `location_profile`; the page shows every chart it gets.

## 6. Alternatives considered
- A separate graph pipeline for locations: the DFG page's pipeline already has variants, projection, arc filters, layout and downloads; synthetic events per visit reuse all of it.
- Profile charts drawn in the browser: Plotly figures from the backend are the same in the notebooks.
