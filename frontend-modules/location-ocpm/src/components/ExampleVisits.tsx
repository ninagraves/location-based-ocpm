// Example visits (Nina, 2026-11-30): the most frequent visit variants of a location (DFG page, below the location's
// profile) or of all locations (Visits page), each shown by its earliest visit. A variant is the sequence of activities
// of a visit, excursions included; on the Visits page the location is part of it. Two views:
// - Locations: the visit's relations coloured by their location ℓ with the high-level ribbon (Plotly, from the backend);
// - Activities and objects: the visit's events as chevrons with their activity and the other objects involved
//   (`TracesView`, as the object traces of the instance page).
// Backend: `location_graph/example_visits.py`, route getExampleVisits. Documented in docs/pages/directly-follows-graph.md
// and docs/pages/visits.md.
import { Alert, Group, Loader, SegmentedControl, Select, Stack, Text, Tooltip } from "@mantine/core";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { type ExampleVisitsRequestAxis, getExampleVisits } from "../api/locationBasedOcpm";
import { errorText } from "../lib/errors";
import { num } from "../lib/format";
import { useObjectTypeColours } from "../lib/objectTypeColours";
import { usePageState } from "../lib/pageState";
import { DEFAULT_OBJECT_TRACES, type ObjectTracesSettings, TracesView } from "./ObjectTracesChart";
import { plotConfig, ThemedPlot } from "./plots";

/** Settings of the example visits (kept per log and page). */
type ExampleVisitsSettings = {
  view: "locations" | "activities";
  axis: ExampleVisitsRequestAxis;
  variants: number;
  traces: ObjectTracesSettings;
};

const DEFAULTS: ExampleVisitsSettings = { view: "locations", axis: "trace position", variants: 5, traces: DEFAULT_OBJECT_TRACES };

const INFO = {
  view: "Locations: the visit's relations, each marker coloured by its location ℓ, the high-level location as a ribbon below, so excursions and shifts stand out. Activities and objects: the visit's events as chevrons with their activity and the other objects involved.",
  variants:
    "A visit variant is the sequence of activities of a visit, excursions included (on the Visits page: together with its location). The most frequent variants are shown, each by its earliest visit; the row name gives the rank, how many visits have this variant and their share of all visits here.",
};

/** A Plotly figure from the backend, without its template and fixed width. */
const plotOf = (figure: { data?: unknown; layout?: unknown }) => {
  const { template: _template, width: _width, ...layout } = (figure.layout ?? {}) as Record<string, unknown>;
  return { data: (figure.data ?? []) as object[], layout: { ...layout, autosize: true } as Record<string, unknown> };
};

/**
 * The example visits of one location or of all locations.
 *
 * @param ocelId The log.
 * @param location The location (⊥ as `null`); `undefined` = all locations (Visits page).
 * @param visitKey Key of the visits of the settings bar (refetch when they change).
 * @param where Name for the texts, e.g. "A" or "all locations".
 */
export const ExampleVisits = ({
  ocelId,
  location,
  visitKey,
  where,
}: {
  ocelId: string;
  location: string | null | undefined;
  visitKey: string;
  where: string;
}) => {
  const all = location === undefined;
  const [settings, setSettings] = usePageState<ExampleVisitsSettings>(`examples.visits.${all ? "all" : "location"}.${ocelId}`, DEFAULTS);
  const s = { ...DEFAULTS, ...settings };
  const request = useMemo(
    () => ({
      high_level: all ? null : location,
      all_locations: all,
      view: s.view,
      axis: s.axis,
      variants: s.variants,
      excluded_categories: s.view === "activities" ? s.traces.excluded : [],
    }),
    [all, location, s.view, s.axis, s.variants, s.traces.excluded],
  );
  const { data, error, isFetching } = useQuery({
    queryKey: ["locationBasedOcpm", "exampleVisits", ocelId, visitKey, request],
    queryFn: ({ signal }) => getExampleVisits(ocelId, request, undefined, undefined, signal),
    placeholderData: keepPreviousData,
  });
  const { colours } = useObjectTypeColours(ocelId);
  const figure = useMemo(() => (data?.figure ? plotOf(data.figure) : null), [data]);
  if (error) return <Alert color={errorText(error).startsWith("No visits to") ? "gray" : "red"}>{errorText(error)}</Alert>;

  const controls = (
    <Group gap="md" align="center" wrap="wrap">
      <Tooltip label={INFO.view} multiline w={340} withinPortal>
        <SegmentedControl
          size="xs"
          aria-label="View of the example visits"
          value={s.view}
          onChange={(v) => setSettings((p) => ({ ...DEFAULTS, ...p, view: v as ExampleVisitsSettings["view"] }))}
          data={[
            { value: "locations", label: "Locations" },
            { value: "activities", label: "Activities and objects" },
          ]}
        />
      </Tooltip>
      <Tooltip label={INFO.variants} multiline w={340} withinPortal>
        <Select
          size="xs"
          w={150}
          aria-label="Variants shown"
          value={String(s.variants)}
          onChange={(v) => v && setSettings((p) => ({ ...DEFAULTS, ...p, variants: Number(v) }))}
          data={["5", "10", "20"].map((n) => ({ value: n, label: `top ${n} variants` }))}
          allowDeselect={false}
          comboboxProps={{ withinPortal: true }}
        />
      </Tooltip>
      {s.view === "locations" && (
        <SegmentedControl
          size="xs"
          value={s.axis}
          onChange={(v) => setSettings((p) => ({ ...DEFAULTS, ...p, axis: v as ExampleVisitsRequestAxis }))}
          data={["trace position", "event order", "time"]}
        />
      )}
    </Group>
  );
  const summary = data
    ? `${num(data.n_visits)} visits to ${where} in ${num(data.n_variants)} variants; the ${num(data.variants.length)} most frequent, each by its earliest visit (row: rank · visits with this variant (share)).`
    : "";

  if (s.view === "activities")
    return (
      <TracesView
        data={data && !data.figure ? { traces: data.traces ?? [], categories: data.categories ?? [], notes: data.notes ?? [] } : null}
        isFetching={isFetching}
        colours={colours}
        settings={s.traces}
        onChange={(traces) => setSettings((p) => ({ ...DEFAULTS, ...p, traces }))}
        extraControls={controls}
        description={`${summary} Chevron: event with its id and activity · small circle: another object of the event, in the colour of its object type · hover a chevron for the event, its timestamp, location, categories and objects.`}
      />
    );
  return (
    <Stack gap={6} style={{ opacity: isFetching ? 0.6 : 1 }}>
      {controls}
      <Text fz={11} c="dimmed">{`${summary} Markers: relations at ℓ, coloured by location · ribbon: high-level location.`}</Text>
      {!figure ? (
        <Loader size="sm" />
      ) : (
        <ThemedPlot
          data={figure.data as never}
          layout={figure.layout as never}
          config={{ ...plotConfig(`${where} example visits`), displayModeBar: true } as never}
          useResizeHandler
          style={{ width: "100%", height: (figure.layout.height as number | undefined) ?? 400 }}
        />
      )}
    </Stack>
  );
};
