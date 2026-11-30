// Visit traces of the instance page: for the selected handling units their relations at ℓ (markers), their
// high-level locations (ribbon), the maximal visits V_max (dashed outlines) and the final visits V_map (filled bars),
// drawn by the backend's `visits/trace_figure.py` and shown with Plotly. The visits are those of the settings bar.
// Documented in docs/pages/instances.md, section "Visits".
import { Alert, Checkbox, Group, Loader, SegmentedControl, Stack, Text } from "@mantine/core";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { getVisitTraces, type VisitTracesRequestAxis } from "../api/locationBasedOcpm";
import { errorText } from "../lib/errors";
import { useVisitStatus } from "../lib/visits";
import { plotConfig, ThemedPlot } from "./plots";

/** Settings of the visit traces (kept per log). */
export type VisitTracesSettings = {
  axis: VisitTracesRequestAxis;
  /** Draw the maximal visits (dashed outlines). */
  showMaximal: boolean;
  /** Draw the resolved visits V_map (filled bars); older stored settings lack it (= shown). */
  showResolved?: boolean;
};

/** Defaults: one column per trace position, maximal visits shown. */
export const DEFAULT_VISIT_TRACES: VisitTracesSettings = { axis: "trace position", showMaximal: true, showResolved: true };

/** The legend, in grey above the chart. */
const Legend = () => (
  <Text fz={11} lh={1.3} c="dimmed">
    Markers: the relations of each handling unit at ℓ (location after the event) · ribbon: their high-level location ·
    dashed outlines m1, m2, …: maximal visits V_max · filled bars v1, v2, …: final visits V_map (settings bar: κ_max,
    Δ_max, strategy). A filled bar covering markers of another location is a visit that absorbed an excursion.
  </Text>
);

/** The settings row: x axis and which visits to draw (maximal, resolved; Nina, 2026-11-29). */
export const VisitTracesSettingsRow = ({ settings, onChange }: { settings: VisitTracesSettings; onChange: (s: VisitTracesSettings) => void }) => (
  <Group gap="md">
    <SegmentedControl
      size="xs"
      data={["trace position", "event order", "time"]}
      value={settings.axis}
      onChange={(v) => onChange({ ...settings, axis: v as VisitTracesRequestAxis })}
    />
    <Checkbox size="xs" label="Maximal visits" checked={settings.showMaximal} onChange={(e) => onChange({ ...settings, showMaximal: e.currentTarget.checked })} />
    <Checkbox
      size="xs"
      label="Resolved visits"
      checked={settings.showResolved ?? true}
      onChange={(e) => onChange({ ...settings, showResolved: e.currentTarget.checked })}
    />
  </Group>
);

/**
 * The visit traces of some handling units. Waits (without blocking the page) until the visits are computed.
 *
 * @param ocelId The log.
 * @param handlingUnits Handling units, top to bottom.
 * @param settings The settings.
 */
export const VisitTracesChart = ({ ocelId, handlingUnits, settings }: { ocelId: string; handlingUnits: string[]; settings: VisitTracesSettings }) => {
  const { data: status } = useVisitStatus(ocelId);
  const ready = status?.state === "ready";
  const request = useMemo(
    () => ({ handling_units: handlingUnits, axis: settings.axis, show_maximal: settings.showMaximal, show_resolved: settings.showResolved ?? true }),
    [handlingUnits, settings],
  );
  const { data, error, isFetching } = useQuery({
    queryKey: ["locationBasedOcpm", "instances", "visit-traces", ocelId, status?.key, request],
    queryFn: ({ signal }) => getVisitTraces(ocelId, request, undefined, undefined, signal),
    enabled: handlingUnits.length > 0 && ready,
    placeholderData: keepPreviousData,
  });
  const figure = useMemo(() => {
    if (!data) return null;
    const { template: _template, width: _width, ...layout } = (data.figure.layout ?? {}) as Record<string, unknown>;
    return { data: (data.figure.data ?? []) as object[], layout: { ...layout, autosize: true } as Record<string, unknown> };
  }, [data]);

  if (status?.state === "failed") return <Alert color="red">{`The visits could not be computed: ${status.error}`}</Alert>;
  if (!ready)
    return (
      <Group gap={6}>
        <Loader size={12} />
        <Text size="sm" c="dimmed">The visits are being computed in the background…</Text>
      </Group>
    );
  if (error) return <Alert color="red">{errorText(error)}</Alert>;
  if (!figure || !data) return <Loader size="sm" />;
  return (
    <Stack gap={4} style={{ opacity: isFetching ? 0.6 : 1 }}>
      <Legend />
      {data.notes.length > 0 && <Text size="xs" c="dimmed">{data.notes.join(" ")}</Text>}
      <ThemedPlot
        data={figure.data as never}
        layout={figure.layout as never}
        config={plotConfig("Visit traces") as never}
        useResizeHandler
        style={{ width: "100%", height: (figure.layout.height as number | undefined) ?? 400 }}
      />
    </Stack>
  );
};
