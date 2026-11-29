"""The global settings of the settings bar (Nina, 2026-11-20): choices that apply to every page of the module.

All stored per log in `GlobalSettings` (Nina, 2026-11-20: level and "transformation events are processing operations"
are not part of the configuration; a new log starts with the defaults):
- **Location function** loc^k: the selected level k (0..3), default 3.
- **Transformation events count as processing operations**: P = selection ∪ T (default) or P = selection.
- **Locations: low | high**: which location function the pages show, loc^k (low) or hat-hl = agg(loc^k) (high).
  Since the visit settings (Nina, 2026-11-29, `overview/concepts/General/Getting Visits.md`) it is also the location
  function ℓ the visits are derived from, and its default is low. Without high-level locations high cannot be chosen.
- **Visits** (`VisitSettings`, Getting Visits): the high-level location function of the visits (the provided one,
  default if high-level locations are configured, or the identity on ℓ), κ_max (default 2) and whether it counts
  events or distinct timestamps, the optional maximum excursion duration Δ_max (default none) and the mapping
  strategy (default S1, Nina 2026-11-29, before S5; λ = 0.75 for S5; S4 with a base strategy, default S1). Changing them does not derive the log again; the visits are computed in the
  background (`visit_jobs.py`).

Every content route reads the derivation of the *effective* configuration (`effective_config`): the applied
configuration with the bar's level and processing choice. The high-level locations stay in it in both modes (until
2026-11-29 low mode dropped them, so that hl^k = loc^k): the visits need agg also when the pages show low-level
locations, and the pages pick loc or hl themselves (`overview.filters.PageFilter.high`). The `level` and
`include_transformations` fields of a stored or uploaded `DerivationConfig` are ignored by the module (the package
functions still take them).
A new setting adds a field to `GlobalSettings`, `SettingsState` and `SettingsUpdate`, and is applied in
`effective_config`, in `visit_settings` (or read from `ModuleState.settings` by the routes that need it).
Documented in docs/pages/settings-bar.md.
"""

from datetime import timedelta
from typing import Literal

from pydantic import BaseModel, Field

from ocelescope_module_location_based_ocpm.derivation.config import (
    DerivationConfig,
    ProcessingOperations,
)

#: Locations: low (the pages show loc^k) or high (they show agg(loc^k)); also the location function ℓ of the visits.
LocationMode = Literal["low", "high"]
#: High-level location function of the visits: the provided agg, or the identity on ℓ (every location of ℓ is its own
#: high-level location).
VisitHighLevel = Literal["provided", "identity"]
#: Mapping strategies offered in the bar (`visit_mapping.strategies.STRATEGIES`).
StrategyKey = Literal["S1", "S2", "S3", "S4", "S5"]
#: Base strategies of S4 (every strategy but S4; `visit_mapping.strategies.no_vehicle_absorption`).
BaseStrategyKey = Literal["S1", "S2", "S3", "S5"]
#: Units of the maximum excursion duration.
DurationUnit = Literal["s", "min", "h", "d"]
#: Seconds per unit.
UNIT_SECONDS: dict[str, int] = {"s": 1, "min": 60, "h": 3600, "d": 86400}
#: Defaults of the visit settings (Nina, 2026-11-29, Getting Visits).
DEFAULT_KAPPA = 2
#: Default strategy S1 (Nina, 2026-11-29: S1 at first; before S5): also the fastest on large logs.
DEFAULT_STRATEGY: StrategyKey = "S1"
DEFAULT_BASE_STRATEGY: BaseStrategyKey = "S1"
DEFAULT_LAMBDA = 0.75


class ExcursionDuration(BaseModel):
    """The optional maximum excursion duration Δ_max of the bar: a number and a unit, switched on or off.

    The number and unit are kept while it is off, so switching it on again restores them.

    Attributes:
        enabled: True if Δ_max applies (default off: no limit).
        value: The number (> 0).
        unit: s, min, h or d.
    """

    enabled: bool = False
    value: float = Field(1.0, gt=0)
    unit: DurationUnit = "h"

    def limit(self) -> timedelta | None:
        """Δ_max as a time span, None if off.

        Example: `ExcursionDuration(enabled=True, value=2, unit="h").limit()` is 2 hours.
        """
        return timedelta(seconds=self.value * UNIT_SECONDS[self.unit]) if self.enabled else None


class VisitSettings(BaseModel):
    """The visit settings in effect for a log (Getting Visits): everything the visits depend on apart from the
    derivation.

    Attributes:
        location_mode: ℓ: low = loc^k, high = agg(loc^k) (the bar's Locations switch).
        high_level: The high-level function of the visits: provided agg or the identity on ℓ ("identity" whenever
            no high-level locations are configured).
        kappa: κ_max ≥ 0.
        count_timestamps: κ counts the distinct timestamps of an excursion instead of its events (DD-V1).
        max_excursion: Δ_max (off by default).
        strategy: Mapping strategy S1 to S5.
        base_strategy: The strategy S4 leaves the non-vehicle decisions to (S1, S2, S3 or S5; ignored otherwise).
        lam: λ of S5 (also when S5 is the base of S4; ignored otherwise).
    """

    location_mode: LocationMode = "low"
    high_level: VisitHighLevel = "provided"
    kappa: int = Field(DEFAULT_KAPPA, ge=0)
    count_timestamps: bool = False
    max_excursion: ExcursionDuration = Field(default_factory=ExcursionDuration)
    strategy: StrategyKey = DEFAULT_STRATEGY
    base_strategy: BaseStrategyKey = DEFAULT_BASE_STRATEGY
    lam: float = Field(DEFAULT_LAMBDA, ge=0)


class GlobalSettings(BaseModel):
    """The settings bar of a log (not part of its configuration).

    Attributes:
        level: Selected level k of the location function loc^k.
        include_transformations: True if the transformation events count as processing operations (P ⊇ T).
        location_mode: The user's choice of Locations: low | high. It only takes effect while high-level locations
            are configured (see `effective_location_mode`).
        visit_high_level: The user's choice of the visits' high-level function (see `VisitSettings.high_level`).
        kappa: κ_max of the visits.
        count_timestamps: κ counts distinct timestamps instead of events.
        max_excursion: Δ_max of the visits.
        strategy: Mapping strategy.
        base_strategy: Base strategy of S4.
        lam: λ of S5.
    """

    level: Literal[0, 1, 2, 3] = 3
    include_transformations: bool = True
    location_mode: LocationMode = "low"
    visit_high_level: VisitHighLevel = "provided"
    kappa: int = Field(DEFAULT_KAPPA, ge=0)
    count_timestamps: bool = False
    max_excursion: ExcursionDuration = Field(default_factory=ExcursionDuration)
    strategy: StrategyKey = DEFAULT_STRATEGY
    base_strategy: BaseStrategyKey = DEFAULT_BASE_STRATEGY
    lam: float = Field(DEFAULT_LAMBDA, ge=0)


class SettingsState(BaseModel):
    """The settings bar of a log as the frontend shows it.

    Attributes:
        configured: False while no configuration is applied (the other values are then the defaults).
        level: Selected level k of the location function loc^k.
        include_transformations: True if the transformation events count as processing operations.
        location_mode: Effective Locations: low | high ("low" whenever no high-level locations are configured).
        high_level_available: True if high-level locations are configured, i.e. "high" can be chosen.
        visits: The visit settings in effect.
    """

    configured: bool
    level: int = 3
    include_transformations: bool = True
    location_mode: LocationMode = "low"
    high_level_available: bool = False
    visits: VisitSettings = Field(default_factory=VisitSettings)


class SettingsUpdate(BaseModel):
    """A change in the settings bar; fields left out keep their value.

    Attributes:
        level: New level k (0..3).
        include_transformations: New value of "transformation events count as processing operations".
        location_mode: New Locations: low | high.
        visit_high_level: New high-level function of the visits.
        kappa: New κ_max.
        count_timestamps: New "κ counts timestamps".
        max_excursion: New Δ_max (the whole object: switch, number, unit).
        strategy: New mapping strategy.
        base_strategy: New base strategy of S4.
        lam: New λ of S5.
    """

    level: Literal[0, 1, 2, 3] | None = None
    include_transformations: bool | None = None
    location_mode: LocationMode | None = None
    visit_high_level: VisitHighLevel | None = None
    kappa: int | None = Field(None, ge=0)
    count_timestamps: bool | None = None
    max_excursion: ExcursionDuration | None = None
    strategy: StrategyKey | None = None
    base_strategy: BaseStrategyKey | None = None
    lam: float | None = Field(None, ge=0)

    def changes_derivation(self) -> bool:
        """True if the change needs another derivation (level, processing choice); the other settings only change
        what the pages show or the visits, which are computed from the same derivation."""
        return self.level is not None or self.include_transformations is not None


def effective_location_mode(config: DerivationConfig, settings: GlobalSettings | None) -> LocationMode:
    """The Locations: low | high mode that is in effect.

    Example: with high-level locations from "locations.csv" and no choice yet, "high"; without high-level
    locations always "low", whatever was chosen before.

    Args:
        config: The applied configuration.
        settings: The log's settings; None means the defaults.

    Returns:
        LocationMode: "high" only if high-level locations are configured and the user did not choose "low".
    """
    if config.high_level_locations is None:
        return "low"
    return (settings or GlobalSettings()).location_mode


def effective_config(config: DerivationConfig, settings: GlobalSettings | None) -> DerivationConfig:
    """The configuration every page derives with: the bar's level and processing choice.

    The high-level locations stay in both Locations modes (the pages choose loc or hl; the visits need agg in both).

    Example: the running example configuration with high-level locations from "locations.csv" and processing
    operations "label", under `GlobalSettings(level=1, include_transformations=False, location_mode="low")`, gives
    the same configuration with `level=1` and `processing_operations=ProcessingOperations(selection=label,
    include_transformations=False)` (P = events of label).

    Args:
        config: The applied configuration.
        settings: The log's settings; None means the defaults.

    Returns:
        DerivationConfig: A copy of `config` with the settings applied.
    """
    settings = settings or GlobalSettings()
    changes: dict = {"level": settings.level}
    processing = config.processing_operations
    if processing is not None or not settings.include_transformations:
        # Without a processing input and with the default (P = T), None stays None ("default" in the key numbers).
        changes["processing_operations"] = (processing or ProcessingOperations()).model_copy(
            update={"include_transformations": settings.include_transformations}
        )
    return config.model_copy(update=changes)


def visit_settings(config: DerivationConfig, settings: GlobalSettings | None) -> VisitSettings:
    """The visit settings in effect for a log.

    Example: without high-level locations in the configuration the high-level function is the identity, whatever was
    chosen; with them and no choice, `VisitSettings()` (ℓ = loc^k, provided agg, κ_max = 2, events, no Δ_max, S5 with
    λ = 0.75).

    Args:
        config: The applied configuration.
        settings: The log's settings; None means the defaults.

    Returns:
        VisitSettings: The effective visit settings.
    """
    settings = settings or GlobalSettings()
    return VisitSettings(
        location_mode=effective_location_mode(config, settings),
        high_level=settings.visit_high_level if config.high_level_locations is not None else "identity",
        kappa=settings.kappa,
        count_timestamps=settings.count_timestamps,
        max_excursion=settings.max_excursion,
        strategy=settings.strategy,
        base_strategy=settings.base_strategy,
        lam=settings.lam,
    )


def updated(settings: GlobalSettings | None, update: SettingsUpdate) -> GlobalSettings:
    """The settings after a change in the bar.

    Example: `updated(None, SettingsUpdate(level=1))` gives Level 1 with the other defaults.

    Args:
        settings: The log's settings; None means the defaults.
        update: The change; fields left out keep their value.

    Returns:
        GlobalSettings: A new settings object.
    """
    changes = {key: value for key, value in update.model_dump().items() if value is not None}
    return (settings or GlobalSettings()).model_copy(update=changes)


def settings_state(config: DerivationConfig | None, settings: GlobalSettings | None) -> SettingsState:
    """The settings bar's values for a log.

    Args:
        config: The applied configuration; None if none is applied yet.
        settings: The log's settings; None means the defaults.

    Returns:
        SettingsState: Level, transformations as processing and the effective location mode.
    """
    if config is None:
        return SettingsState(configured=False)
    settings = settings or GlobalSettings()
    return SettingsState(
        configured=True,
        level=settings.level,
        include_transformations=settings.include_transformations,
        location_mode=effective_location_mode(config, settings),
        high_level_available=config.high_level_locations is not None,
        visits=visit_settings(config, settings),
    )
