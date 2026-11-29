# Expected results of the running example

Transcribed from the example tables of `overview/Deriving Locations.md` (section "Deriving Current locations" and the flags table); the tests compare the implementation against these files.
An empty cell is ⊥ (no location).

- `levels.csv`: $loc^0$ to $loc^3$ per hu-event relation (table "Overview of all levels").
- `ploc_1.csv`: $puloc$, $before_{loc^1}$ and $ploc^1$ (table of the "Location before an event" example).
- `agreement.csv`: locatedness, agreement and $eloc$ of selected events at selected levels (table of the "Locatedness" example).
- `flags.csv`: flagged handling units, relations and events at Level 3 (F1 to F4 from the flags table of the earlier `Deriving Locations.md`, F5a and F5b from G-AS3 in `General Concepts and Notations.md`).

If the concept's example changes, update these files by hand from the note, then rerun the tests.
