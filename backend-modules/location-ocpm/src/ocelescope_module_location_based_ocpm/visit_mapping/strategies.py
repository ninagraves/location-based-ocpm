"""The predefined strategies S1 to S5 (working note, section 5.1; S1 and S2 also in
`overview/concepts/Visits/Visit mapping.md`, "Strategies") and how a strategy is chosen.

| key | name | kind |
|---|---|---|
| S1 | earlier wins (absorb always) | local rule `sweep.earlier_wins` |
| S2 | absorb never | local rule `sweep.absorb_never` |
| S3 | vehicle-only absorb | local rule `sweep.vehicle_only` |
| S4 | no vehicle absorption: vehicle-only visits never absorb, a base strategy decides the rest | `no_vehicle_absorption(base)` |
| S5 | cost-optimal: n_visits + λ · n_nonconforming | global, weighted (`cost_optimal(lam)`) |

S4 (Nina, 2026-11-29; before: "later wins", still available as the rule `sweep.later_wins`): as few vehicle visits
as possible absorb anything, i.e. a vehicle-only visit (all its relations on vehicles, `Trace.vehicle_only`) never
absorbs an excursion; every other decision is left to a base strategy S1, S2, S3 or S5 (default S1).
Example (htu-20150507 of the steel log, S4 with S1): the crane visit m6 is cut to its first relation instead of
absorbing the excursion to wb_vhwo1, and inside the crane visit m15 the visit m16 is kept (crane, m16, crane).

S6 (integrating domain knowledge) is archived (`archive/visit_mapping/strategies.py`), as Nina is redoing it;
`archive.visit_mapping.strategies.domain_knowledge()` returns a strategy object that every function here
still accepts.
A strategy argument can be one of these keys, a local rule (a function `SweepStep -> bool`), or a
`optimal.GlobalStrategy` (e.g. from `optimal.lexicographic` or `optimal.weighted`: the custom strategies).
"""

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Literal

from .optimal import GlobalStrategy, optimal_segmentation, weighted
from .sweep import (
    Rule,
    Segment,
    SweepStep,
    absorb_never,
    earlier_wins,
    sweep_trace,
    vehicle_only,
)
from .traces import Trace

#: Default λ of S5 (Nina, 2026-11-02): 0.5, with ties broken in favour of longer earlier visits; on the running
#: example this gives the same optima as λ = 0, i.e. exactly S1 (ties in b7, b8). λ ∈ [1.1, 1.4] hits all targets
#: except b6, λ < 1 all except b8 (working note 5.2).
DEFAULT_LAMBDA = 0.5

def cost_optimal(lam: float = DEFAULT_LAMBDA) -> GlobalStrategy:
    """S5 cost-optimal segmentation: minimise number of visits + λ · number of non-conforming relations.

    Args:
        lam: λ ≥ 0, the cost of an absorbed (non-conforming) relation relative to one more visit.

    Returns:
        GlobalStrategy: The weighted strategy.
    """
    return weighted(
        {"n_visits": 1.0, "n_nonconforming": lam}, name=f"S5 cost-optimal (λ = {lam:g})"
    )


@dataclass(frozen=True)
class LocalStrategy:
    """A local strategy: a named rule for the sweep.

    Attributes:
        rule: The rule (True = absorb).
        name: Shown in tables.
    """

    rule: Rule
    name: str


#: The strategies S4 can build on (Nina, 2026-11-29: any but S4 itself).
BaseKey = Literal["S1", "S2", "S3", "S5"]
#: Default base strategy of S4.
DEFAULT_S4_BASE: BaseKey = "S1"


def no_vehicle_absorption(base: "StrategyLike" = DEFAULT_S4_BASE) -> "LocalStrategy | GlobalStrategy":
    """S4 no vehicle absorption: vehicle-only visits never absorb an excursion; `base` decides everything else.

    For a local base the sweep splits at every excursion of a vehicle-only current visit and asks the base's rule
    otherwise; for a global base (S5) the dynamic programme only allows the uninterrupted run as a segment that
    starts in a vehicle-only visit (`GlobalStrategy.vehicle_visits_never_absorb`).

    Args:
        base: The base strategy: a key ("S1", "S2", "S3", "S5"), a rule or a strategy object (not S4).

    Returns:
        LocalStrategy | GlobalStrategy: The strategy, named "S4 no vehicle absorption (base: ...)".
    """
    resolved = resolve_strategy(base)
    name = f"S4 no vehicle absorption (base: {resolved.name})"
    if isinstance(resolved, GlobalStrategy):
        return replace(resolved, vehicle_visits_never_absorb=True, name=name)
    rule = resolved.rule

    def no_vehicle_rule(step: SweepStep) -> bool:
        return not step.trace.vehicle_only(step.current) and rule(step)

    return LocalStrategy(no_vehicle_rule, name)


#: The predefined strategies by key.
STRATEGIES: dict[str, Callable[[], LocalStrategy | GlobalStrategy]] = {
    "S1": lambda: LocalStrategy(earlier_wins, "S1 earlier wins"),
    "S2": lambda: LocalStrategy(absorb_never, "S2 absorb never"),
    "S3": lambda: LocalStrategy(vehicle_only, "S3 vehicle-only"),
    "S4": lambda: no_vehicle_absorption(DEFAULT_S4_BASE),
    "S5": cost_optimal,
}

#: A strategy argument: a key of STRATEGIES, a rule, a LocalStrategy or a GlobalStrategy.
StrategyLike = str | Rule | LocalStrategy | GlobalStrategy


def resolve_strategy(strategy: StrategyLike) -> LocalStrategy | GlobalStrategy:
    """Turn a strategy argument into a strategy object.

    Args:
        strategy: A key of `STRATEGIES` ("S1" to "S5"), a local rule, or a strategy object.

    Returns:
        LocalStrategy | GlobalStrategy: The strategy.
    """
    if isinstance(strategy, LocalStrategy | GlobalStrategy):
        return strategy
    if isinstance(strategy, str):
        if strategy not in STRATEGIES:
            raise ValueError(
                f"Unknown strategy {strategy!r}; use one of {sorted(STRATEGIES)}."
            )
        return STRATEGIES[strategy]()
    if callable(strategy):
        return LocalStrategy(strategy, getattr(strategy, "__name__", "custom rule"))
    raise TypeError(f"Not a strategy: {strategy!r}")


def strategy_name(strategy: StrategyLike) -> str:
    """The display name of a strategy argument."""
    return resolve_strategy(strategy).name


def segment_trace(trace: Trace, strategy: StrategyLike) -> list[Segment]:
    """Segment one trace with any strategy.

    Args:
        trace: The trace of one handling unit.
        strategy: See `resolve_strategy`.

    Returns:
        list[Segment]: The visits of V_map(hu), in trace order.
    """
    resolved = resolve_strategy(strategy)
    if isinstance(resolved, LocalStrategy):
        return sweep_trace(trace, resolved.rule)
    return optimal_segmentation(trace, resolved)[0]
