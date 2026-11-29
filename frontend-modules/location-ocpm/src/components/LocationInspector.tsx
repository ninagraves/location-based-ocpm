// The location parts of the page "Directly-follows graph" (Nina, 2026-11-29: the former page "Location graph" merged
// into it; concept claude_notes/location-graph.md):
// - `VisitsGraph`: the graph with Nodes = Visits, the directly-follows graph of the visit-location sequences of V_map
//   (one node per location, the visits of the settings bar), with the treatment of unlocated relations;
// - `LocationInspector`: shown below a location graph (Locations, High-level locations, Visits) when a location is
//   clicked: the DFG of its visits (nodes: activities or low-level locations; with or without excursions), example
//   traces (object traces and visit traces, events coloured by location) and its profile.
// Documented in docs/pages/directly-follows-graph.md, section "Locations and visits".
import { Alert, Card, Group, Loader, MultiSelect, SegmentedControl, SimpleGrid, Stack, Switch, Text, Title, Tooltip } from "@mantine/core";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { type ReactNode, useMemo } from "react";
import {
  type DfgRequest,
  type ExampleTracesRequestAxis,
  type ExampleTracesRequestView,
  getLocationExampleTraces,
  getLocationGraph,
  getLocationProfile,
  getVisitDfg,
  type LocationGraph,
  type LocationGraphRequestUnlocated,
  type VisitDfg,
  type VisitDfgRequestNodes,
} from "../api/locationBasedOcpm";
import { errorText } from "../lib/errors";
import { duration, num, pct } from "../lib/format";
import { usePageState } from "../lib/pageState";
import { useVisitStatus } from "../lib/visits";
import { DEFAULT_STATE, type DfgState, toRequest } from "./DfgSettings";
import { DEFAULT_LOCATION_STATE, DfgWorkbench } from "./DfgWorkbench";
import { plotConfig, ThemedPlot } from "./plots";

/** Node name of unlocated visits (the backend's `location_graph.sequences.BOTTOM`). */
export const BOTTOM = "⊥";

/** Hover texts. */
const INFO = {
  unlocated:
    "Unlocated relations (ℓ = ⊥). Drop: leave out every handling unit with an unlocated relation (default). Project: remove the unlocated visits from the sequences. ⊥: show unlocated visits as the node ⊥.",
  excursions:
    "Off (default): the excursions of the visits and the event moving the handling unit back into the location are removed first, so the graph shows what happens at the location. On: the whole visits; the nodes outside the location are shaded pink by their share of relations outside it.",
  visitNodes:
    "Activities: one node per activity of the visits' relations. Locations: one node per low-level location (ℓ of the settings bar), consecutive relations of a visit at the same location forming one occurrence.",
  graph:
    "One node per location: every handling unit’s trace as the sequence of the locations of its visits (V_map of the settings bar), one node occurrence per visit however long it is. Click a location to see the DFG of its visits, example traces and its profile below.",
  examples:
    "Objects: the whole object traces of the chosen handling units (default: those with the most visits here) with their visits of V_map as bars. Visits: only their visits to this location, one row per visit (“c1 · v2”: the second visit of c1). Every marker is coloured by its location ℓ, so excursions and shifts stand out; the ribbon below shows the high-level location.",
};

/** The location as the backend expects it (⊥ = null). */
const asHighLevel = (node: string) => (node === BOTTOM ? null : node);

/** A Plotly figure from the backend, without its template and fixed width. */
const plotOf = (figure: { data?: unknown; layout?: unknown }) => {
  const { template: _template, width: _width, ...layout } = (figure.layout ?? {}) as Record<string, unknown>;
  return { data: (figure.data ?? []) as object[], layout: { ...layout, autosize: true } as Record<string, unknown> };
};

/** Waits for the visits of the settings bar; renders `children` once they are ready. */
const WhenVisitsReady = ({ ocelId, children }: { ocelId: string; children: (visitKey: string) => ReactNode }) => {
  const { data: status } = useVisitStatus(ocelId);
  if (!status) return <Loader size="sm" />;
  if (status.state === "failed") return <Alert color="red">{`The visits could not be computed: ${status.error}`}</Alert>;
  if (status.state === "not_configured") return <Alert color="gray">Apply a configuration first (page Configuration).</Alert>;
  if (status.state !== "ready")
    return (
      <Group gap={6}>
        <Loader size={14} />
        <Text size="sm" c="dimmed">The visits are being computed in the background (settings bar, row “Visits”)…</Text>
      </Group>
    );
  return <>{children(status.key ?? "")}</>;
};

/** An error of a location panel: a location without visits gets a hint instead of a red box. */
const PanelError = ({ error, location }: { error: unknown; location: string }) => {
  const text = errorText(error);
  if (text.startsWith("No visits to"))
    return (
      <Alert color="gray">
        {`No visits to ${location}. The visits are at the locations of the settings bar (row “Visits”: ℓ and the high-level function); a location of another level has none. Choose Nodes “Visits”, or the matching level.`}
      </Alert>
    );
  return <Alert color="red">{text}</Alert>;
};

/** A key number. */
const KeyNumber = ({ label, value }: { label: string; value: string }) => (
  <Stack gap={0}>
    <Text size="lg" fw={700}>{value}</Text>
    <Text size="xs" c="dimmed">{label}</Text>
  </Stack>
);

/**
 * Key numbers and charts of the visits to one location (all its visits of V_map: independent of the variants and
 * activities selected above). Two charts per row (Nina, 2026-11-29); each can be saved as PNG or SVG with the buttons
 * at its top right, and some have a "colour by" menu.
 */
const LocationProfilePanel = ({ ocelId, location, visitKey }: { ocelId: string; location: string; visitKey: string }) => {
  const { data, error } = useQuery({
    queryKey: ["locationBasedOcpm", "locationGraph", "profile", ocelId, visitKey, location],
    queryFn: ({ signal }) => getLocationProfile(ocelId, { high_level: asHighLevel(location) }, undefined, undefined, signal),
  });
  const charts = useMemo(() => (data?.charts ?? []).map((chart) => ({ ...chart, ...plotOf(chart.figure) })), [data]);
  if (error) return <PanelError error={error} location={location} />;
  if (!data) return <Loader size="sm" />;
  const k = data.key_numbers;
  return (
    <Stack gap="sm">
      <Group gap="xl">
        <KeyNumber label="visits" value={num(k.n_visits)} />
        <KeyNumber label="handling units" value={num(k.n_handling_units)} />
        <KeyNumber label="interrupted visits" value={num(k.n_interrupted)} />
        <KeyNumber label="excursions" value={num(k.n_excursions)} />
        <KeyNumber label="internal / external shifts" value={`${num(k.n_internal_shifts)} / ${num(k.n_external_shifts)}`} />
        <KeyNumber label="native relations" value={pct(k.native_share)} />
        <KeyNumber label="median duration" value={duration(k.median_duration)} />
        <KeyNumber label="mean duration" value={duration(k.mean_duration)} />
      </Group>
      <SimpleGrid cols={{ base: 1, lg: 2 }} spacing="lg">
        {charts.map((chart) => (
          <Stack key={chart.id} gap={2} style={{ minWidth: 0 }}>
            <Tooltip label={chart.description} multiline w={320} withinPortal>
              <Text size="sm" fw={600} style={{ cursor: "help", alignSelf: "flex-start" }}>{chart.title}</Text>
            </Tooltip>
            <ThemedPlot
              data={chart.data as never}
              layout={chart.layout as never}
              config={{ ...plotConfig(`${location} ${chart.title}`), displayModeBar: true } as never}
              useResizeHandler
              style={{ width: "100%", height: (chart.layout.height as number | undefined) ?? 260 }}
            />
          </Stack>
        ))}
      </SimpleGrid>
    </Stack>
  );
};

/** Settings of the example traces (kept per log). */
type ExampleSettings = { view: ExampleTracesRequestView; axis: ExampleTracesRequestAxis; chosen: Record<string, string[]> };

/** Example traces of the handling units visiting a location: object traces or visit traces, coloured by location. */
const ExampleTracesPanel = ({ ocelId, location, visitKey }: { ocelId: string; location: string; visitKey: string }) => {
  const [settings, setSettings] = usePageState<ExampleSettings>(`dfg.examples.${ocelId}`, { view: "objects", axis: "trace position", chosen: {} });
  const chosen = settings.chosen[location] ?? [];
  const request = useMemo(
    () => ({ high_level: asHighLevel(location), view: settings.view, axis: settings.axis, handling_units: chosen }),
    [location, settings.view, settings.axis, chosen],
  );
  const { data, error, isFetching } = useQuery({
    queryKey: ["locationBasedOcpm", "locationGraph", "examples", ocelId, visitKey, request],
    queryFn: ({ signal }) => getLocationExampleTraces(ocelId, request, undefined, undefined, signal),
    placeholderData: keepPreviousData,
  });
  const figure = useMemo(() => (data ? plotOf(data.figure) : null), [data]);
  if (error) return <PanelError error={error} location={location} />;
  if (!data || !figure) return <Loader size="sm" />;
  return (
    <Stack gap={6} style={{ opacity: isFetching ? 0.6 : 1 }}>
      <Group gap="md" align="flex-end">
        <Tooltip label={INFO.examples} multiline w={340} withinPortal>
          <SegmentedControl
            size="xs"
            value={settings.view}
            onChange={(v) => setSettings((s) => ({ ...s, view: v as ExampleTracesRequestView }))}
            data={[
              { value: "objects", label: "Object traces" },
              { value: "visits", label: "Visit traces" },
            ]}
          />
        </Tooltip>
        <SegmentedControl
          size="xs"
          value={settings.axis}
          onChange={(v) => setSettings((s) => ({ ...s, axis: v as ExampleTracesRequestAxis }))}
          data={["trace position", "event order", "time"]}
        />
        <MultiSelect
          size="xs"
          style={{ flex: 1, minWidth: 260 }}
          placeholder={`default: the ${num(data.handling_units.length)} with the most visits here`}
          searchable
          clearable
          maxValues={data.max_handling_units ?? 15}
          value={chosen}
          onChange={(units) => setSettings((s) => ({ ...s, chosen: { ...s.chosen, [location]: units } }))}
          data={data.choices.map((c) => ({ value: c.hu, label: `${c.hu} (${c.object_type ?? "?"}, ${c.visits} ${c.visits === 1 ? "visit" : "visits"})` }))}
          comboboxProps={{ withinPortal: true }}
        />
      </Group>
      <Text fz={11} c="dimmed">
        {`${num(data.n_visiting)} handling units visit ${location}. Markers: relations at ℓ, coloured by location · ribbon: high-level location · filled bars: visits of V_map.`}
        {data.notes.length ? ` ${data.notes.join(" ")}` : ""}
      </Text>
      <ThemedPlot
        data={figure.data as never}
        layout={figure.layout as never}
        config={{ ...plotConfig(`${location} example traces`), displayModeBar: true } as never}
        useResizeHandler
        style={{ width: "100%", height: (figure.layout.height as number | undefined) ?? 400 }}
      />
    </Stack>
  );
};

/** The DFG of the visits to the selected location, with "Nodes" (activities or low-level locations) and "Include excursions". */
const VisitDfgPanel = ({ ocelId, location, visitKey }: { ocelId: string; location: string; visitKey: string }) => {
  const [includeExcursions, setIncludeExcursions] = usePageState<boolean>(`locationGraph.excursions.${ocelId}`, false);
  const [nodes, setNodes] = usePageState<VisitDfgRequestNodes>(`locationGraph.visits.nodes.${ocelId}`, "activities");
  const request = useMemo(
    () => (state: DfgState): DfgRequest & { high_level: string | null; include_excursions: boolean } => ({
      ...toRequest(state, nodes === "activities" ? "activities" : "locations"),
      high_level: asHighLevel(location),
      include_excursions: includeExcursions,
    }),
    [location, includeExcursions, nodes],
  );
  const activities = nodes === "activities";
  return (
    <DfgWorkbench<VisitDfg>
      key={`${location}|${includeExcursions}|${nodes}`}
      ocelId={ocelId}
      stateKey={`locationGraph.visits.${activities ? "v1" : "locations.v1"}.${ocelId}`}
      sidebarKey={`locationGraph.visits.sidebar.${nodes}.${ocelId}`}
      viewKey={`locationGraph.visits.view.${ocelId}.${location}.${includeExcursions}.${nodes}`}
      heightKey="locationGraph.visits.height"
      initialHeight={520}
      initial={activities ? DEFAULT_STATE : DEFAULT_LOCATION_STATE}
      queryKey={["locationBasedOcpm", "locationGraph", "visits", ocelId, visitKey, location, includeExcursions, nodes]}
      fetchGraph={(r, signal) => getVisitDfg(ocelId, r as Parameters<typeof getVisitDfg>[1], undefined, undefined, signal)}
      request={request}
      fileName={`visits-${location}`}
      toolbarExtra={
        <Group gap="sm" wrap="nowrap">
          <Tooltip label={INFO.visitNodes} multiline w={320} withinPortal>
            <SegmentedControl
              size="xs"
              aria-label="Nodes of the visit DFG"
              value={nodes}
              onChange={(v) => setNodes(v as VisitDfgRequestNodes)}
              data={[
                { value: "activities", label: "Activities" },
                { value: "locations", label: "Low-level locations" },
              ]}
            />
          </Tooltip>
          <Tooltip label={INFO.excursions} multiline w={320} withinPortal>
            <Switch size="xs" label="Include excursions" checked={includeExcursions} onChange={(e) => setIncludeExcursions(e.currentTarget.checked)} />
          </Tooltip>
        </Group>
      }
      header={(graph) => (
        <Text size="xs" c="dimmed">
          {`${num(graph.visits)} visits to ${location}; each visit is one object (“c1 · v2”: the second visit of c1) of its handling unit’s type. Circles: other object types involved in the events.`}
        </Text>
      )}
    />
  );
};

/** The panels of a selected location: visit DFG, example traces and profile (they wait for the visits). */
export const LocationInspector = ({ ocelId, location }: { ocelId: string; location: string | null }) => {
  if (location === null) return <Text size="sm" c="dimmed">Click a location in the graph to see the DFG of its visits, example traces and its profile.</Text>;
  return (
    <WhenVisitsReady ocelId={ocelId}>
      {(visitKey) => (
        <Stack gap="md">
          <Card withBorder padding="md">
            <Stack gap="sm">
              <Title order={4}>{`Visits to ${location}`}</Title>
              <VisitDfgPanel ocelId={ocelId} location={location} visitKey={visitKey} />
            </Stack>
          </Card>
          <Card withBorder padding="md">
            <Stack gap="sm">
              <Title order={4}>{`Example traces at ${location}`}</Title>
              <ExampleTracesPanel ocelId={ocelId} location={location} visitKey={visitKey} />
            </Stack>
          </Card>
          <Card withBorder padding="md">
            <Stack gap="sm">
              <Title order={4}>{`Profile of ${location}`}</Title>
              <LocationProfilePanel ocelId={ocelId} location={location} visitKey={visitKey} />
            </Stack>
          </Card>
        </Stack>
      )}
    </WhenVisitsReady>
  );
};

/**
 * The graph of Nodes = Visits: the visit-location sequences of V_map.
 *
 * @param nodesSwitch The switch "Nodes" of the page, shown in the toolbar.
 * @param selected The selected location; `onSelect` toggles it.
 */
export const VisitsGraph = ({
  ocelId,
  nodesSwitch,
  selected,
  onSelect,
}: {
  ocelId: string;
  nodesSwitch: ReactNode;
  selected: string | null;
  onSelect: (node: string) => void;
}) => {
  const [unlocated, setUnlocated] = usePageState<LocationGraphRequestUnlocated>(`locationGraph.unlocated.${ocelId}`, "drop");
  const request = useMemo(() => (state: DfgState) => ({ ...toRequest(state), excluded_categories: [], unlocated }), [unlocated]);
  return (
    <WhenVisitsReady ocelId={ocelId}>
      {(visitKey) => (
        <DfgWorkbench<LocationGraph>
          key={unlocated}
          ocelId={ocelId}
          stateKey={`locationGraph.v1.${ocelId}`}
          sidebarKey={`locationGraph.sidebar.${ocelId}`}
          viewKey={`locationGraph.view.${ocelId}.${unlocated}`}
          heightKey="locationGraph.height"
          initialHeight={560}
          initial={DEFAULT_LOCATION_STATE}
          queryKey={["locationBasedOcpm", "locationGraph", "graph", ocelId, visitKey, unlocated]}
          fetchGraph={(r, signal) => getLocationGraph(ocelId, r as Parameters<typeof getLocationGraph>[1], undefined, undefined, signal)}
          request={request}
          fileName="visit-location-graph"
          onSelectActivity={onSelect}
          selectedActivity={selected}
          toolbarExtra={
            <Group gap="sm" wrap="nowrap">
              {nodesSwitch}
              <Tooltip label={INFO.unlocated} multiline w={320} withinPortal>
                <Group gap={4} wrap="nowrap">
                  <Text size="xs" c="dimmed">Unlocated</Text>
                  <SegmentedControl
                    size="xs"
                    value={unlocated}
                    onChange={(v) => setUnlocated(v as LocationGraphRequestUnlocated)}
                    data={[
                      { value: "drop", label: "drop HUs" },
                      { value: "project", label: "project" },
                      { value: "bottom", label: "⊥" },
                    ]}
                  />
                </Group>
              </Tooltip>
            </Group>
          }
          header={(graph) => (
            <Tooltip label={INFO.graph} multiline w={340} withinPortal>
              <Text size="xs" c="dimmed" style={{ cursor: "help", alignSelf: "flex-start" }}>
                {`${num(graph.handling_units)} handling units`}
                {graph.dropped_handling_units ? `, ${num(graph.dropped_handling_units)} left out (unlocated relations)` : ""}
                {" · click a location to inspect it"}
              </Text>
            </Tooltip>
          )}
        />
      )}
    </WhenVisitsReady>
  );
};
