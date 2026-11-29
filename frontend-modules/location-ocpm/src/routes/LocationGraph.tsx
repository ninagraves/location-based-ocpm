// The page "Location graph" (Nina's sketch overview/concepts/General/Location Graph.md; concept
// claude_notes/location-graph.md): the directly-follows graph of the visit-location sequences of V_map (one node per
// location, the visits of the settings bar), with the settings of the DFG page plus the treatment of unlocated
// relations. A click on a location selects it and shows below the DFG of its visits (with or without excursions) and
// its profile. Documented in docs/pages/location-graph.md.
import { Alert, Box, Card, Group, Loader, SegmentedControl, SimpleGrid, Stack, Switch, Text, Title, Tooltip } from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import {
  type DfgRequest,
  getLocationGraph,
  getLocationProfile,
  getVisitDfg,
  type LocationGraph,
  type LocationGraphRequestUnlocated,
  type VisitDfg,
} from "../api/locationBasedOcpm";
import { DEFAULT_STATE, type DfgState, toRequest } from "../components/DfgSettings";
import { duration } from "../components/HuProfileTable";
import { ModulePage } from "../components/ModulePage";
import { plotConfig, ThemedPlot } from "../components/plots";
import { errorText } from "../lib/errors";
import { num, pct } from "../lib/format";
import { usePageState } from "../lib/pageState";
import { useVisitStatus } from "../lib/visits";
import { DEFAULT_LOCATION_STATE, DfgWorkbench } from "./DirectlyFollowsGraph";

/** Node name of unlocated visits (the backend's `location_graph.sequences.BOTTOM`). */
const BOTTOM = "⊥";

/** Hover texts. */
const INFO = {
  unlocated:
    "Unlocated relations (ℓ = ⊥). Drop: leave out every handling unit with an unlocated relation (default). Project: remove the unlocated visits from the sequences. ⊥: show unlocated visits as the node ⊥.",
  excursions:
    "Off (default): the excursions of the visits and the event moving the handling unit back into the location are removed first, so the graph shows what happens at the location. On: the whole visits.",
  graph:
    "One node per location: every handling unit’s trace as the sequence of the locations of its visits (V_map of the settings bar), one node occurrence per visit however long it is. Click a location to see the DFG of its visits and its profile below.",
};

/** The location as the backend expects it (⊥ = null). */
const asHighLevel = (node: string) => (node === BOTTOM ? null : node);

/** A key number. */
const KeyNumber = ({ label, value }: { label: string; value: string }) => (
  <Stack gap={0}>
    <Text size="lg" fw={700}>{value}</Text>
    <Text size="xs" c="dimmed">{label}</Text>
  </Stack>
);

/** Key numbers and charts of the visits to one location. */
const LocationProfilePanel = ({ ocelId, location, visitKey }: { ocelId: string; location: string; visitKey: string }) => {
  const { data, error } = useQuery({
    queryKey: ["locationBasedOcpm", "locationGraph", "profile", ocelId, visitKey, location],
    queryFn: ({ signal }) => getLocationProfile(ocelId, { high_level: asHighLevel(location) }, undefined, undefined, signal),
  });
  const charts = useMemo(
    () =>
      (data?.charts ?? []).map((chart) => {
        const { template: _template, width: _width, ...layout } = (chart.figure.layout ?? {}) as Record<string, unknown>;
        return { ...chart, data: (chart.figure.data ?? []) as object[], layout: { ...layout, autosize: true } as Record<string, unknown> };
      }),
    [data],
  );
  if (error) return <Alert color="red">{errorText(error)}</Alert>;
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
      <SimpleGrid cols={{ base: 1, md: 2, xl: 3 }} spacing="md">
        {charts.map((chart) => (
          <Stack key={chart.id} gap={2}>
            <Tooltip label={chart.description} multiline w={320} withinPortal>
              <Text size="sm" fw={600} style={{ cursor: "help", alignSelf: "flex-start" }}>{chart.title}</Text>
            </Tooltip>
            <ThemedPlot
              data={chart.data as never}
              layout={chart.layout as never}
              config={plotConfig(`${location} ${chart.title}`) as never}
              useResizeHandler
              style={{ width: "100%", height: (chart.layout.height as number | undefined) ?? 260 }}
            />
          </Stack>
        ))}
      </SimpleGrid>
    </Stack>
  );
};

/** The DFG of the visits to the selected location, with the switch "Include excursions". */
const VisitDfgPanel = ({ ocelId, location, visitKey }: { ocelId: string; location: string; visitKey: string }) => {
  const [includeExcursions, setIncludeExcursions] = usePageState<boolean>(`locationGraph.excursions.${ocelId}`, false);
  const request = useMemo(
    () => (state: DfgState): DfgRequest & { high_level: string | null; include_excursions: boolean } => ({
      ...toRequest(state),
      high_level: asHighLevel(location),
      include_excursions: includeExcursions,
    }),
    [location, includeExcursions],
  );
  return (
    <DfgWorkbench<VisitDfg>
      key={`${location}|${includeExcursions}`}
      ocelId={ocelId}
      stateKey={`locationGraph.visits.v1.${ocelId}`}
      sidebarKey={`locationGraph.visits.sidebar.${ocelId}`}
      viewKey={`locationGraph.visits.view.${ocelId}.${location}.${includeExcursions}`}
      heightKey="locationGraph.visits.height"
      initialHeight={520}
      initial={DEFAULT_STATE}
      queryKey={["locationBasedOcpm", "locationGraph", "visits", ocelId, visitKey, location, includeExcursions]}
      fetchGraph={(r, signal) => getVisitDfg(ocelId, r as Parameters<typeof getVisitDfg>[1], undefined, undefined, signal)}
      request={request}
      fileName={`visits-${location}`}
      toolbarExtra={
        <Tooltip label={INFO.excursions} multiline w={320} withinPortal>
          <Switch
            size="xs"
            label="Include excursions"
            checked={includeExcursions}
            onChange={(e) => setIncludeExcursions(e.currentTarget.checked)}
          />
        </Tooltip>
      }
      header={(graph) => (
        <Text size="xs" c="dimmed">
          {`${num(graph.visits)} visits to ${location}; each visit is one object (“c1 · v2”: the second visit of c1) of its handling unit’s type.`}
        </Text>
      )}
    />
  );
};

/** The content of the page for one log. */
const LocationGraphContent = ({ ocelId }: { ocelId: string }) => {
  const { data: status } = useVisitStatus(ocelId);
  const [unlocated, setUnlocated] = usePageState<LocationGraphRequestUnlocated>(`locationGraph.unlocated.${ocelId}`, "drop");
  const [selected, setSelected] = usePageState<string | null>(`locationGraph.selected.${ocelId}`, null);
  const request = useMemo(() => (state: DfgState) => ({ ...toRequest(state), excluded_categories: [], unlocated }), [unlocated]);
  if (!status) return <Loader size="sm" />;
  if (status.state === "failed") return <Alert color="red">{`The visits could not be computed: ${status.error}`}</Alert>;
  if (status.state !== "ready")
    return (
      <Group gap={6}>
        <Loader size={14} />
        <Text size="sm" c="dimmed">The visits are being computed in the background (settings bar, row “Visits”)…</Text>
      </Group>
    );
  const visitKey = status.key ?? "";
  return (
    <Stack gap="md">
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
        fileName="location-graph"
        onSelectActivity={(node) => setSelected((s) => (s === node ? null : node))}
        selectedActivity={selected}
        toolbarExtra={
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
      {selected === null ? (
        <Text size="sm" c="dimmed">Click a location in the graph to see the DFG of its visits and its profile.</Text>
      ) : (
        <>
          <Card withBorder padding="md">
            <Stack gap="sm">
              <Title order={4}>{`Visits to ${selected}`}</Title>
              <VisitDfgPanel ocelId={ocelId} location={selected} visitKey={visitKey} />
            </Stack>
          </Card>
          <Card withBorder padding="md">
            <Stack gap="sm">
              <Title order={4}>{`Profile of ${selected}`}</Title>
              <Box>
                <LocationProfilePanel ocelId={ocelId} location={selected} visitKey={visitKey} />
              </Box>
            </Stack>
          </Card>
        </>
      )}
    </Stack>
  );
};

/** The page. */
export default function LocationGraphPage() {
  return <ModulePage title="Location graph">{({ ocelId }) => <LocationGraphContent ocelId={ocelId} />}</ModulePage>;
}
