// The settings bar, on top of every page (Nina, 2026-11-20). Every change applies to all pages. Level and
// "transformation events are processing operations" are only set here (not in the configuration form).
// The second row holds the visit settings of `overview/concepts/General/Getting Visits.md` (Nina, 2026-11-29): the
// visits are computed with them in the background, so browsing never waits for them.
// Documented in docs/pages/settings-bar.md.
import { Alert, Badge, Card, Group, Loader, NumberInput, SegmentedControl, Select, Stack, Switch, Text, Tooltip } from "@mantine/core";
import { type ReactNode, useEffect, useState } from "react";
import type { ExcursionDuration, SettingsResult, SettingsUpdate, VisitSettings, VisitStatus } from "../api/locationBasedOcpm";
import { errorText } from "../lib/errors";
import { num } from "../lib/format";
import { useChangeSettings, useGlobalSettings } from "../lib/settings";
import { useVisitStatus } from "../lib/visits";
import { INFO as FORM_INFO, LEVELS, MessageLine } from "./ConfigForm";

/** Hover texts of the settings. */
const INFO = {
  processing: "On: the processing operations P are the selected processing events and all transformation events. Off: only the selected ones.",
  high: "High: the provided high-level locations agg. Low: every location is its own high-level location (identity), on every page.",
  noHigh: "No high-level locations are configured, so every location is its own high-level location (low).",
  ell: "ℓ, the location function of the visits, follows “Locations”: low = loc^k (low-level locations of the selected level), high = hl^k = agg(loc^k).",
  visitHigh: "High-level function of the visits (with ℓ = low): the provided high-level locations agg, or the identity (every location its own high-level location, so a visit is a stay at one low-level location). With ℓ = high the visits are already on high-level locations.",
  kappa: "κ_max: the largest excursion a visit may absorb. 0 = no excursions (a visit is a run of consecutive relations at one location).",
  count: "What κ_max counts: the events of an excursion, or its distinct timestamps (simultaneous events count once).",
  delta: "Δ_max (optional): the longest excursion a visit may absorb in time, in addition to κ_max. Off = no limit.",
  strategy: "How overlapping maximal visits are resolved into the final visits V_map.",
  base: "S4 never lets a vehicle-only visit (all its relations on vehicles) absorb an excursion; every other decision is taken by this base strategy.",
  lam: "λ of S5: weight of a non-conforming relation against one more visit (cost = visits + λ · non-conforming relations). Higher λ = cut more often.",
};

/** The mapping strategies (`visit_mapping/strategies.py`). */
const STRATEGIES = [
  { value: "S1", label: "S1 earlier wins (absorb always)" },
  { value: "S2", label: "S2 absorb never" },
  { value: "S3", label: "S3 vehicle-only absorb" },
  { value: "S4", label: "S4 no vehicle absorption (+ base)" },
  { value: "S5", label: "S5 cost-optimal (λ)" },
];

/** The base strategies of S4 (every strategy but S4). */
const BASE_STRATEGIES = STRATEGIES.filter((s) => s.value !== "S4");

/** Units of Δ_max. */
const UNITS = ["s", "min", "h", "d"];

/**
 * A number input that applies its value only when it is left or Enter is pressed (not at every keystroke, since every
 * change recomputes the visits).
 */
const CommitNumber = ({
  value,
  onCommit,
  min,
  step,
  decimalScale,
  w,
  disabled,
}: {
  value: number;
  onCommit: (v: number) => void;
  min: number;
  step?: number;
  decimalScale?: number;
  w: number;
  disabled?: boolean;
}) => {
  const [draft, setDraft] = useState<number | string>(value);
  useEffect(() => setDraft(value), [value]);
  const commit = () => {
    const v = typeof draft === "number" ? draft : Number.parseFloat(draft);
    if (Number.isFinite(v) && v >= min && v !== value) onCommit(v);
    else setDraft(value);
  };
  return (
    <NumberInput
      size="xs"
      w={w}
      min={min}
      step={step}
      decimalScale={decimalScale}
      value={draft}
      disabled={disabled}
      onChange={setDraft}
      onBlur={commit}
      onKeyDown={(e) => e.key === "Enter" && commit()}
    />
  );
};

/** The state of the visits: computing, |V_max| and |V_map| when ready, or the error. */
const VisitBadge = ({ status }: { status: VisitStatus | undefined }) => {
  if (!status || status.state === "not_configured") return null;
  if (status.state === "running")
    return (
      <Group gap={4} wrap="nowrap">
        <Loader size={12} />
        <Text size="xs" c="dimmed">computing visits…</Text>
      </Group>
    );
  if (status.state === "failed")
    return (
      <Tooltip label={status.error} multiline w={320} withArrow>
        <Badge size="sm" color="red" variant="light">visits failed</Badge>
      </Tooltip>
    );
  return (
    <Tooltip
      label={`${num(status.n_handling_units)} handling units with visits, computed in ${(status.seconds ?? 0).toFixed(1)} s${status.store ? `; stored in ${status.store}` : ""}`}
      multiline
      w={320}
      withArrow
    >
      <Badge size="sm" variant="light" style={{ textTransform: "none" }}>
        {`|V_max| = ${num(status.n_maximal)} · |V_map| = ${num(status.n_mapping)}`}
      </Badge>
    </Tooltip>
  );
};

/**
 * Row "Visits" of the bar: ℓ (from Locations), high-level function, κ_max and what it counts, Δ_max, strategy and
 * λ, and the state of the background computation.
 */
const VisitRow = ({
  ocelId,
  visits,
  highAvailable,
  disabled,
  change,
}: {
  ocelId: string;
  visits: VisitSettings;
  highAvailable: boolean;
  disabled: boolean;
  change: (update: SettingsUpdate) => void;
}) => {
  const { data: status } = useVisitStatus(ocelId);
  const excursion: Required<ExcursionDuration> = { enabled: false, value: 1, unit: "h", ...visits.max_excursion } as Required<ExcursionDuration>;
  const setExcursion = (part: Partial<ExcursionDuration>) => change({ max_excursion: { ...excursion, ...part } });
  const low = (visits.location_mode ?? "low") === "low";
  return (
    <Group gap="lg" wrap="wrap">
      <Text size="sm" fw={600}>
        Visits
      </Text>
      <Setting label="ℓ:" info={INFO.ell}>
        <Text size="xs">{low ? "loc (low)" : "hl (high)"}</Text>
      </Setting>
      {low && (
        <Setting label="High-level function" info={INFO.visitHigh}>
          <SegmentedControl
            size="xs"
            data={[
              { value: "provided", label: "provided", disabled: !highAvailable },
              { value: "identity", label: "identity" },
            ]}
            value={visits.high_level ?? "identity"}
            disabled={disabled}
            onChange={(v) => change({ visit_high_level: v as "provided" | "identity" })}
          />
        </Setting>
      )}
      <Setting label="κ_max" info={INFO.kappa}>
        <CommitNumber value={visits.kappa ?? 2} min={0} step={1} decimalScale={0} w={64} disabled={disabled} onCommit={(v) => change({ kappa: v })} />
        <Tooltip label={INFO.count} multiline w={320} withArrow>
          <SegmentedControl
            size="xs"
            data={[
              { value: "events", label: "events" },
              { value: "timestamps", label: "timestamps" },
            ]}
            value={visits.count_timestamps ? "timestamps" : "events"}
            disabled={disabled}
            onChange={(v) => change({ count_timestamps: v === "timestamps" })}
          />
        </Tooltip>
      </Setting>
      <Setting label="Δ_max" info={INFO.delta}>
        <Switch size="xs" checked={excursion.enabled} disabled={disabled} onChange={(e) => setExcursion({ enabled: e.currentTarget.checked })} />
        {excursion.enabled && (
          <>
            <CommitNumber value={excursion.value} min={0.001} step={1} w={72} disabled={disabled} onCommit={(v) => setExcursion({ value: v })} />
            <Select size="xs" w={70} data={UNITS} value={excursion.unit} allowDeselect={false} disabled={disabled} onChange={(v) => v && setExcursion({ unit: v as ExcursionDuration["unit"] })} />
          </>
        )}
      </Setting>
      <Setting label="Strategy" info={INFO.strategy}>
        <Select
          size="xs"
          w={220}
          data={STRATEGIES}
          value={visits.strategy ?? "S1"}
          allowDeselect={false}
          disabled={disabled}
          onChange={(v) => v && change({ strategy: v as SettingsUpdate["strategy"] })}
        />
        {visits.strategy === "S4" && (
          <Tooltip label={INFO.base} multiline w={320} withArrow>
            <Group gap={4} wrap="nowrap">
              <Text size="xs" c="dimmed">base</Text>
              <Select
                size="xs"
                w={200}
                data={BASE_STRATEGIES}
                value={visits.base_strategy ?? "S1"}
                allowDeselect={false}
                disabled={disabled}
                onChange={(v) => v && change({ base_strategy: v as SettingsUpdate["base_strategy"] })}
              />
            </Group>
          </Tooltip>
        )}
        {(visits.strategy === "S5" || (visits.strategy === "S4" && visits.base_strategy === "S5")) && (
          <Tooltip label={INFO.lam} multiline w={320} withArrow>
            <Group gap={4} wrap="nowrap">
              <Text size="xs" c="dimmed">λ</Text>
              <CommitNumber value={visits.lam ?? 0.75} min={0} step={0.05} decimalScale={3} w={72} disabled={disabled} onCommit={(v) => change({ lam: v })} />
            </Group>
          </Tooltip>
        )}
      </Setting>
      <VisitBadge status={status} />
    </Group>
  );
};

/** A labelled control of the bar, with its hover text. */
const Setting = ({ label, info, children }: { label: string; info: ReactNode; children: ReactNode }) => (
  <Group gap={6} wrap="nowrap">
    <Tooltip label={info} multiline w={320} withArrow>
      <Text size="xs" c="dimmed" style={{ cursor: "help" }}>
        {label}
      </Text>
    </Tooltip>
    {children}
  </Group>
);

/**
 * The settings bar of a log: location function (Level 0-3), "Transformation events are processing operations" and
 * "Locations: low | high" (high only if high-level locations are configured; default low), and a second row with the
 * visit settings and the state of the visits. A change is sent
 * to the backend (`PUT /{ocel_id}/settings`), which derives with it; every page then reloads its content. Blocking
 * errors of a change are shown below the bar, and the previous settings stay.
 */
export const SettingsBar = ({ ocelId }: { ocelId: string }) => {
  const { data: settings, error } = useGlobalSettings(ocelId);
  const [result, setResult] = useState<SettingsResult | null>(null);
  const { change, isPending, error: changeError } = useChangeSettings(ocelId, setResult);
  if (error) return <Alert color="red">{errorText(error)}</Alert>;
  if (!settings?.configured) return null;
  const highAvailable = !!settings.high_level_available;
  const mode = (
    <SegmentedControl
      size="xs"
      data={[
        { value: "low", label: "low" },
        { value: "high", label: "high", disabled: !highAvailable },
      ]}
      value={settings.location_mode ?? "low"}
      disabled={isPending}
      onChange={(v) => change({ location_mode: v as "low" | "high" })}
    />
  );
  return (
    <Card withBorder padding="xs">
      <Stack gap={4}>
        <Group gap="lg" wrap="wrap">
          <Text size="sm" fw={600}>
            Settings
          </Text>
          <Setting label="Location function" info={FORM_INFO.level}>
            <Select
              size="xs"
              w={300}
              data={LEVELS}
              value={String(settings.level ?? 3)}
              disabled={isPending}
              allowDeselect={false}
              onChange={(v) => v !== null && change({ level: Number(v) as 0 | 1 | 2 | 3 })}
            />
          </Setting>
          <Setting label="Transformation events are processing operations" info={INFO.processing}>
            <Switch
              size="xs"
              checked={settings.include_transformations ?? true}
              disabled={isPending}
              onChange={(e) => change({ include_transformations: e.currentTarget.checked })}
            />
          </Setting>
          <Setting label="Locations:" info={highAvailable ? INFO.high : INFO.noHigh}>
            {highAvailable ? (
              mode
            ) : (
              <Tooltip label={INFO.noHigh} multiline w={320} withArrow>
                <span>{mode}</span>
              </Tooltip>
            )}
          </Setting>
          {isPending && <Loader size="xs" />}
        </Group>
        {settings.visits && (
          <VisitRow ocelId={ocelId} visits={settings.visits} highAvailable={highAvailable} disabled={isPending} change={change} />
        )}
        {changeError && (
          <Text size="sm" c="red">
            {errorText(changeError)}
          </Text>
        )}
        {result && !result.applied && (
          <Stack gap={2}>
            <Text size="sm" c="red">
              The change was not applied:
            </Text>
            {result.errors?.map((e) => <MessageLine key={e.code + e.message} message={e} colour="red" />)}
          </Stack>
        )}
      </Stack>
    </Card>
  );
};
