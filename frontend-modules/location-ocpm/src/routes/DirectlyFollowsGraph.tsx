// The page "Directly-follows graph": toolbar and graph on the left (height adjustable by dragging its bottom edge),
// the sidebar "Discovery Settings" on the right, from the top of the toolbar to the bottom of the graph (width
// adjustable by dragging its left edge; shown or hidden by the settings button of the toolbar).
// The switch "Nodes: Activities | Locations | High-level locations" (Nina, 2026-11-29) shows either the activity graph
// or a location graph, whose nodes are the location runs of the handling units (consecutive events at the same
// location, `dfg/location_runs.py`) at loc^k or hl^k; each keeps its own settings.
// Documented in docs/pages/directly-follows-graph.md.
import { Alert, Box, Group, Loader, SegmentedControl, Stack, Tooltip } from "@mantine/core";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { type DfgActivityOption, type DfgRequest, type DirectlyFollowsGraph, getDirectlyFollowsGraph } from "../api/locationBasedOcpm";
import { DfgGraph } from "../components/DfgGraph";
import { arcSettings, DEFAULT_STATE, type DfgNodes, DfgSettings, type DfgState, removeArc, toRequest } from "../components/DfgSettings";
import { DfgSave } from "../components/DfgSave";
import { DfgToolbar } from "../components/DfgToolbar";
import { applyArcSettings, pendingSelection } from "../lib/dfgView";
import { useDebounced } from "../lib/useDebounced";
import type { LaidOutArc } from "../lib/dfgLayout";
import { ModulePage } from "../components/ModulePage";
import { errorText } from "../lib/errors";
import { usePageState } from "../lib/pageState";
import { useGlobalSettings } from "../lib/settings";
import { useObjectTypeColours } from "../lib/objectTypeColours";

/** Default, smallest and largest width of the settings sidebar in pixels. */
const SIDEBAR_WIDTH = { initial: 300, min: 220, max: 640 };
/** Default, smallest and largest height of the drawing area in pixels (adjustable by dragging its bottom edge). */
const GRAPH_HEIGHT = { initial: 760, min: 300, max: 4000 };

/** Waiting time after the last change of a setting before the graph is recalculated (Nina, 2026-11-17). */
const RECALCULATION_DELAY_MS = 2000;

/**
 * True if two states differ only by more arcs removed by hand (`b` removes all arcs that `a` removes, and more).
 *
 * @param a The earlier state.
 * @param b The later state.
 */
const onlyRemovedDiffers = (a: DfgState, b: DfgState) => {
  if (a === b || b.removed.length <= a.removed.length) return false;
  const key = (r: DfgState["removed"][number]) => JSON.stringify([r.object_type, r.source, r.target]);
  const later = new Set(b.removed.map(key));
  return (
    a.removed.every((r) => later.has(key(r))) && JSON.stringify({ ...a, removed: [] }) === JSON.stringify({ ...b, removed: [] })
  );
};

/** Width and visibility of the sidebar (one for all logs). */
type SidebarState = { width: number; hidden: boolean };

/**
 * Grab area on the left edge of the sidebar (a hairline shows on hover): dragging it changes the sidebar's width.
 *
 * @param width The current width.
 * @param onChange Called with the new width while dragging (clamped to `SIDEBAR_WIDTH`).
 */
const ResizeHandle = ({ width, onChange }: { width: number; onChange: (width: number) => void }) => {
  const start = (e: React.PointerEvent) => {
    e.preventDefault();
    const x0 = e.clientX;
    const move = (m: PointerEvent) =>
      onChange(Math.min(SIDEBAR_WIDTH.max, Math.max(SIDEBAR_WIDTH.min, width + x0 - m.clientX)));
    const up = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };
  const [hover, setHover] = useState(false);
  // Invisible 8 px grab area with a hairline in the middle that only shows on hover (a visible bar looked like a scrollbar).
  return (
    <Box
      onPointerDown={start}
      onPointerEnter={() => setHover(true)}
      onPointerLeave={() => setHover(false)}
      role="separator"
      aria-label="Drag to change the width of the settings"
      title="Drag to change the width of the settings"
      style={{ width: 8, alignSelf: "stretch", cursor: "col-resize", flexShrink: 0, display: "flex", justifyContent: "center" }}
    >
      <Box style={{ width: 2, borderRadius: 1, background: hover ? "var(--mantine-color-gray-5)" : "transparent" }} />
    </Box>
  );
};

/**
 * Grab area below the graph (a hairline shows on hover): dragging it down makes the drawing area taller.
 *
 * @param height The current height.
 * @param onChange Called with the new height while dragging (clamped to `GRAPH_HEIGHT`).
 */
const HeightHandle = ({ height, onChange }: { height: number; onChange: (height: number) => void }) => {
  const start = (e: React.PointerEvent) => {
    e.preventDefault();
    const y0 = e.clientY;
    const move = (m: PointerEvent) => onChange(Math.min(GRAPH_HEIGHT.max, Math.max(GRAPH_HEIGHT.min, height + m.clientY - y0)));
    const up = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };
  const [hover, setHover] = useState(false);
  return (
    <Box
      onPointerDown={start}
      onPointerEnter={() => setHover(true)}
      onPointerLeave={() => setHover(false)}
      onDoubleClick={() => onChange(GRAPH_HEIGHT.initial)}
      role="separator"
      aria-label="Drag to change the height of the graph"
      title="Drag to change the height of the graph (double click: default height)"
      style={{ height: 10, cursor: "row-resize", display: "flex", alignItems: "center", justifyContent: "center" }}
    >
      <Box style={{ width: 48, height: 3, borderRadius: 2, background: hover ? "var(--mantine-color-gray-6)" : "var(--mantine-color-gray-4)" }} />
    </Box>
  );
};

/**
 * Deselects an activity for every object type that has it selected (double click on its node).
 * A type without own selection in the state gets its current selection (from the graph's activity options) minus the
 * activity. Example: coil selects crane move, roll, cut; slab cast slab, roll: double click on roll leaves crane move,
 * cut and cast slab.
 *
 * @param state The page state.
 * @param options The activity options of the last graph (`activity_options`).
 * @param activity The activity to deselect.
 * @returns The new state.
 */
export const deselectActivity = (state: DfgState, options: DfgActivityOption[], activity: string): DfgState => {
  const activities = { ...state.activities };
  const types = options.find((o) => o.activity === activity)?.object_types.filter((t) => t.selected_type) ?? [];
  for (const t of types) {
    const current =
      activities[t.object_type] ??
      options.filter((o) => o.object_types.some((x) => x.object_type === t.object_type && x.included)).map((o) => o.activity);
    activities[t.object_type] = current.filter((a) => a !== activity);
  }
  return { ...state, activities };
};

/** Hover text of the switch "Nodes". */
const NODES_INFO =
  "Activities: one node per activity. Locations: one node per (low-level) location. High-level locations: one node per high-level location (only if high-level locations are configured). Consecutive events of a handling unit at the same location form one node occurrence, ⊥ = unlocated. Only handling units have locations, so only their object types are shown; event categories do not apply. The choice here is independent of the settings bar’s Locations switch. Each graph keeps its own settings.";

/** The default state of the location graph: no event categories removed (runs are not events). */
export const DEFAULT_LOCATION_STATE: DfgState = { ...DEFAULT_STATE, excludedCategories: [] };

/** The request of the location DFG. */
/** Page state key prefix and file name of each kind of node (the activity graph keeps its old keys). */
const NODE_KEYS: Record<DfgNodes, { state: string; sidebar: string; view: string; file?: string }> = {
  activities: { state: "dfg.v6", sidebar: "dfg.sidebar", view: "dfg.view" },
  locations: { state: "dfg.locations.v1", sidebar: "dfg.sidebar.locations", view: "dfg.view.locations", file: "location-dfg" },
  high_level_locations: {
    state: "dfg.high_level_locations.v1",
    sidebar: "dfg.sidebar.high_level_locations",
    view: "dfg.view.high_level_locations",
    file: "high-level-location-dfg",
  },
};

/** What a page built on `DfgWorkbench` passes: where its state is kept and how its graph is fetched. */
export type WorkbenchProps<G extends DirectlyFollowsGraph> = {
  ocelId: string;
  /** Key of the page state (settings), e.g. `dfg.v6.<log id>`. */
  stateKey: string;
  /** Keys of the sidebar's own state and of the kept layout and view. */
  sidebarKey: string;
  viewKey: string;
  /** Key of the graph's height. */
  heightKey?: string;
  initialHeight?: number;
  initial: DfgState;
  /** Query key of the graph (the request is appended). */
  queryKey: unknown[];
  /** Fetches the graph of a request. */
  fetchGraph: (request: DfgRequest, signal?: AbortSignal) => Promise<G>;
  /** Turns the state into the request (default `toRequest`). */
  request?: (state: DfgState) => DfgRequest;
  /** Shown left of the event categories in the toolbar. */
  toolbarExtra?: React.ReactNode;
  /** Shown at the end of the sidebar (e.g. "Save to session"). */
  footer?: (base: G, applied: DfgState, pending: boolean) => React.ReactNode;
  /** Shown above the graph (e.g. notes of the answer). */
  header?: (graph: G) => React.ReactNode;
  onSelectActivity?: (activity: string) => void;
  selectedActivity?: string | null;
  fileName?: string;
};

/**
 * Toolbar, graph and sidebar "Discovery Settings" of a directly-follows graph, with the page's settings kept per log:
 * the activity DFG and the location DFG of this page, and both graphs of the page "Location graph".
 */
export function DfgWorkbench<G extends DirectlyFollowsGraph>({
  ocelId,
  stateKey,
  sidebarKey,
  viewKey,
  heightKey = "dfg.height",
  initialHeight = GRAPH_HEIGHT.initial,
  initial,
  queryKey,
  fetchGraph,
  request: makeRequest = toRequest,
  toolbarExtra,
  footer,
  header,
  onSelectActivity,
  selectedActivity,
  fileName,
}: WorkbenchProps<G>) {
  const [stored, setStored] = usePageState<DfgState>(stateKey, initial);
  // Settings saved by an older version may lack fields: fill them with the defaults.
  const state = useMemo(() => ({ ...initial, ...stored }), [stored, initial]);
  const setState = useCallback(
    (update: (s: DfgState) => DfgState) => setStored((s) => update({ ...initial, ...s })),
    [setStored, initial],
  );
  const [sidebar, setSidebar] = usePageState<SidebarState>("dfg.sidebar", { width: SIDEBAR_WIDTH.initial, hidden: false });
  const [height, setHeight] = usePageState<number>(heightKey, initialHeight);
  // Double click on an arc removes it (Nina, 2026-11-15; double click since 2026-11-20), at once and without a new layout if nothing else waits
  // (Nina, 2026-11-17): it only takes arcs out, in the browser.
  const removeNow = useRef(false);
  const onRemoveArc = useCallback(
    (arc: LaidOutArc) => {
      removeNow.current = true;
      setState((s) => removeArc(s, { object_type: arc.objectType, source: arc.sourceActivity, target: arc.targetActivity }));
    },
    [setState],
  );
  // Double click on an activity node deselects it for every object type (Nina, 2026-11-19); applied after the usual
  // 2 s wait, like a checkbox in the sidebar.
  const options = useRef<DfgActivityOption[]>([]);
  const onDeselectActivity = useCallback(
    (activity: string) => setState((s) => deselectActivity(s, options.current, activity)),
    [setState],
  );
  // The graph follows the settings 2 s after the last change, so that several can be changed first (Nina,
  // 2026-11-17); the controls show the new values at once. "Update now" in the toolbar skips the wait.
  const [applied, pending, applyNow] = useDebounced(state, RECALCULATION_DELAY_MS);
  const lastApplied = useRef(applied);
  useEffect(() => {
    if (!removeNow.current) return;
    removeNow.current = false;
    // Apply a removal at once only if it is the only change waiting.
    if (onlyRemovedDiffers(lastApplied.current, state)) applyNow();
  }, [state, applyNow]);
  // Only arcs removed by hand changed since the last drawing: keep the layout (`DfgGraph`, `keepLayout`).
  const keepLayout = useMemo(() => onlyRemovedDiffers(lastApplied.current, applied), [applied]);
  useEffect(() => {
    lastApplied.current = applied;
  }, [applied]);
  const request = useMemo(() => makeRequest(applied), [applied, makeRequest]);
  const { data: base, error, isFetching } = useQuery({
    queryKey: [...queryKey, request],
    queryFn: ({ signal }) => fetchGraph(request, signal),
    placeholderData: keepPreviousData,
  });
  // Arc threshold, arc count, removed arcs and Stay connected: in the browser, without a request (Nina, 2026-11-15).
  const arcs = useMemo(() => arcSettings(applied), [applied]);
  const data = useMemo(() => (base ? applyArcSettings(base, arcs) : undefined), [base, arcs]);
  options.current = data?.activity_options ?? [];
  // Object type colours from the module-wide order, the same on every page (Nina, 2026-11-23): handling-unit types
  // get the signature colours first, the other types paler colours (Nina, 2026-11-15).
  // Downloads are always light (white background), so they get the light colours (Nina, 2026-11-23).
  const { colours, exportColours } = useObjectTypeColours(ocelId, true);

  // The sidebar's checkboxes show the current selection while the graph still shows the applied one.
  const sidebarGraph = useMemo(
    () => (data ? pendingSelection(data, state.objectTypes, state.activities) : undefined),
    [data, state.objectTypes, state.activities],
  );

  if (error) return <Alert color="red">{errorText(error)}</Alert>;
  if (!data || !sidebarGraph) return <Loader size="sm" />;
  return (
    <Group align="stretch" wrap="nowrap" gap={6}>
      <Stack gap={6} style={{ flex: 1, minWidth: 0 }}>
        <DfgToolbar
          graph={data}
          state={state}
          setState={setState}
          pending={pending}
          onApplyNow={applyNow}
          sidebarHidden={sidebar.hidden}
          onToggleSidebar={() => setSidebar((s) => ({ ...s, hidden: !s.hidden }))}
          nodesSwitch={toolbarExtra}
        />
        {base && header?.(base)}
        <Box style={{ opacity: isFetching ? 0.6 : 1 }}>
          <DfgGraph
            graph={data}
            colours={colours}
            exportColours={exportColours}
            direction={applied.direction}
            arcLabel={applied.arcLabel}
            compact={applied.compact}
            paper={applied.paper}
            height={height}
            onRemoveArc={onRemoveArc}
            onDeselectActivity={onDeselectActivity}
            onSelectActivity={onSelectActivity}
            selectedActivity={selectedActivity}
            fileName={fileName}
            keepLayout={keepLayout}
            stateKey={viewKey}
          />
          <HeightHandle height={height} onChange={setHeight} />
        </Box>
      </Stack>
      {!sidebar.hidden && (
        <>
          <ResizeHandle width={sidebar.width} onChange={(width) => setSidebar((s) => ({ ...s, width }))} />
          {/* Ends with the bottom of the graph (above the height grab bar, 10 px). */}
          <Box w={sidebar.width} mb={10} style={{ flexShrink: 0, minHeight: 0, position: "relative" }}>
            <Box style={{ position: "absolute", inset: 0 }}>
              <DfgSettings
                graph={sidebarGraph}
                baseArcs={base?.arcs ?? []}
                colours={colours}
                state={state}
                setState={setState}
                footer={base && footer?.(base, applied, pending)}
                stateKey={sidebarKey}
              />
            </Box>
          </Box>
        </>
      )}
    </Group>
  );
}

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
        ]}
      />
    </Tooltip>
  );
  const activities = nodes === "activities";
  const keys = NODE_KEYS[nodes];
  const makeRequest = useCallback((state: DfgState) => toRequest(state, nodes), [nodes]);
  return (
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
    />
  );
};

/** The page. */
export default function DirectlyFollowsGraphPage() {
  return <ModulePage title="Directly-follows graph">{({ ocelId }) => <DfgPage ocelId={ocelId} />}</ModulePage>;
}
