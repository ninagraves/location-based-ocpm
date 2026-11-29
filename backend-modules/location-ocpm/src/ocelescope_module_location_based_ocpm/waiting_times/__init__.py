"""Waiting times (`overview/concepts/General Concepts and Notations.md`, "Waiting Times", DD-W1 to DD-W4).
Not used by any page yet.

Measured per visit (the visits come from `visits`) or, without visits, per whole trace.
- `scopes.py`: the scopes (visits, or whole traces) and their relations.
- `waiting.py`: processing operations, storage removals, the timed pieces (waiting, storage, remaining),
  the per-scope summary and the flag for simultaneous processing operations (DD-W3).
- `durations.py`: optional processing durations deducted from the waiting times (DD-W2).
- `pipeline.py`: everything in one call (`analyse_waiting_times`).
Documented in `docs/resources/waiting-times.md`; demo in `notebooks/waiting_times.ipynb`.
"""
