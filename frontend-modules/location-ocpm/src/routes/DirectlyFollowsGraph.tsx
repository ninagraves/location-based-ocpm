// The page "Directly-follows graph": toolbar and graph on the left (height adjustable by dragging its bottom edge),
// the sidebar "Discovery Settings" on the right, from the top of the toolbar to the bottom of the graph (width
// adjustable by dragging its left edge; shown or hidden by the settings button of the toolbar).
// The switch "Nodes: Activities | Locations | High-level locations | Visits" (Nina, 2026-11-29) shows the activity
// graph, a location graph whose nodes are the location runs of the handling units (consecutive events at the same
// location, `dfg/location_runs.py`) at loc^k or hl^k, or the graph of the visit-location sequences of V_map (the former
// page "Location graph", merged into this one on Nina's decision); each keeps its own settings. In the location graphs
// a click on a location shows the DFG of its visits, its profile and example visits below (`LocationInspector`).
// Documented in docs/pages/directly-follows-graph.md.
import { SegmentedControl, Stack, Tooltip } from "@mantine/core";
import { useCallback } from "react";
import { getDirectlyFollowsGraph } from "../api/locationBasedOcpm";
import { DEFAULT_STATE, type DfgNodes, type DfgState, toRequest } from "../components/DfgSettings";
import { DfgSave } from "../components/DfgSave";
import { DEFAULT_LOCATION_STATE, DfgWorkbench } from "../components/DfgWorkbench";
import { LocationInspector, VisitsGraph } from "../components/LocationInspector";
import { ModulePage } from "../components/ModulePage";
import { usePageState } from "../lib/pageState";
import { useGlobalSettings } from "../lib/settings";

/** Hover text of the switch "Nodes". */
const NODES_INFO =
  "Activities: one node per activity. Locations: one node per (low-level) location. High-level locations: one node per high-level location (only if high-level locations are configured). Consecutive events of a handling unit at the same location form one node occurrence, ⊥ = unlocated. Only handling units have locations, so only their object types are shown; event categories do not apply. The choice here is independent of the settings bar’s Locations switch. Visits: one node per location of the visits of the settings bar (row “Visits”), every handling unit’s trace as the sequence of the locations of its visits V_map. In the location graphs, click a location for the DFG of its visits, its profile and example visits below. Each graph keeps its own settings.";

/** Page state key prefix and file name of each kind of node (the activity graph keeps its old keys). */
const NODE_KEYS: Record<Exclude<DfgNodes, "visits">, { state: string; sidebar: string; view: string; file?: string }> = {
  activities: { state: "dfg.v6", sidebar: "dfg.sidebar", view: "dfg.view" },
  locations: { state: "dfg.locations.v1", sidebar: "dfg.sidebar.locations", view: "dfg.view.locations", file: "location-dfg" },
  high_level_locations: {
    state: "dfg.high_level_locations.v1",
    sidebar: "dfg.sidebar.high_level_locations",
    view: "dfg.view.high_level_locations",
    file: "high-level-location-dfg",
  },
};

/** The switch "Nodes: activities | locations | high-level locations" and the graph it selects (one content per kind, own settings each). */
const DfgPage = ({ ocelId }: { ocelId: string }) => {
  const [stored, setNodes] = usePageState<DfgNodes>(`dfg.nodes.${ocelId}`, "activities");
  const { data: settings } = useGlobalSettings(ocelId);
  const highAvailable = !!settings?.high_level_available;
  // Without high-level locations hl^k is the identity: fall back to the low-level locations.
  const nodes: DfgNodes = stored === "high_level_locations" && settings && !highAvailable ? "locations" : stored;
  const nodesSwitch = (
    <Tooltip label={NODES_INFO} multiline w={340} withinPortal>
      <SegmentedControl
        size="xs"
        aria-label="Nodes"
        value={nodes}
        onChange={(v) => setNodes(v as DfgNodes)}
        data={[
          { value: "activities", label: "Activities" },
          { value: "locations", label: "Locations" },
          { value: "high_level_locations", label: "High-level locations", disabled: !highAvailable },
          { value: "visits", label: "Visits" },
        ]}
      />
    </Tooltip>
  );
  const [selected, setSelected] = usePageState<Record<string, string | null>>(`dfg.selected.${ocelId}`, {});
  const chosen = selected[nodes] ?? null;
  const toggle = useCallback(
    (node: string) => setSelected((s) => ({ ...s, [nodes]: s[nodes] === node ? null : node })),
    [nodes, setSelected],
  );
  const runs = nodes === "visits" ? "locations" : nodes;
  const makeRequest = useCallback((state: DfgState) => toRequest(state, runs), [runs]);
  if (nodes === "visits")
    return (
      <Stack gap="md">
        <VisitsGraph ocelId={ocelId} nodesSwitch={nodesSwitch} selected={chosen} onSelect={toggle} />
        <LocationInspector ocelId={ocelId} location={chosen} />
      </Stack>
    );
  const activities = nodes === "activities";
  const keys = NODE_KEYS[nodes];
  const graph = (
    <DfgWorkbench
      key={nodes}
      ocelId={ocelId}
      stateKey={`${keys.state}.${ocelId}`}
      sidebarKey={`${keys.sidebar}.${ocelId}`}
      viewKey={`${keys.view}.${ocelId}`}
      initial={activities ? DEFAULT_STATE : DEFAULT_LOCATION_STATE}
      queryKey={["locationBasedOcpm", "dfg", ocelId, nodes]}
      fetchGraph={(request, signal) => getDirectlyFollowsGraph(ocelId, request, undefined, undefined, signal)}
      request={makeRequest}
      toolbarExtra={nodesSwitch}
      footer={(base, applied, pending) => <DfgSave ocelId={ocelId} base={base} applied={applied} pending={pending} nodes={nodes} />}
      fileName={keys.file}
      onSelectActivity={activities ? undefined : toggle}
      selectedActivity={activities ? undefined : chosen}
    />
  );
  if (activities) return graph;
  return (
    <Stack gap="md">
      {graph}
      <LocationInspector ocelId={ocelId} location={chosen} />
    </Stack>
  );
};

/** The page. */
export default function DirectlyFollowsGraphPage() {
  return <ModulePage title="Directly-follows graph">{({ ocelId }) => <DfgPage ocelId={ocelId} />}</ModulePage>;
}
