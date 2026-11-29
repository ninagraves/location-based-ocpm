// Layout of the directly-follows graph with ELK (layered). Documented in
// docs/pages/directly-follows-graph.md, section "Layout".
import ELK, { type ElkExtendedEdge, type ElkNode } from "elkjs/lib/elk.bundled.js";
import type { DirectlyFollowsGraph } from "../api/locationBasedOcpm";

export type Direction = "RIGHT" | "DOWN";
export type ArcLabel = "count" | "objects";
/** Shape the layout aims at (setting "Paper"): any, a portrait or a landscape sheet of paper (A4 and every ISO 216 size). */
export type PaperRatio = "off" | "portrait" | "landscape";
type Point = { x: number; y: number };

/** Sizes of the drawing, in pixels. */
export const SIZES = {
  /** Font size of activity names. */
  nameFont: 12,
  /** Line height of activity names. */
  nameLine: 14,
  /** Activity names wrap at this width (never cut). */
  maxNameWidth: 150,
  /** Font size of the frequency in an activity node. */
  frequencyFont: 10,
  /** Diameter of an object-type circle on an activity node. */
  circle: 7,
  /** Gap between object-type circles. */
  circleGap: 2,
  /** Horizontal and vertical padding inside an activity node (tight, Nina 2026-11-14). */
  padX: 5,
  padY: 2,
  /** Diameter of start and end nodes. */
  terminal: 18,
  /** Font size of the object-type name below start and end nodes, and of arc labels. */
  smallFont: 10,
} as const;

/** ELK options: Ocelescope's DIRECTED_ELK_GRAPH_LAYOUT (ocelescope/visualization/default/graph/layouting.py), with the direction as a setting. */
export const ELK_OPTIONS: Record<string, string> = {
  "elk.algorithm": "layered",
  "elk.edgeRouting": "SPLINES",
  "elk.separateConnectedComponents": "true",
  "elk.spacing.nodeNode": "48",
  "elk.spacing.edgeNode": "24",
  "elk.spacing.edgeEdge": "16",
  "elk.spacing.componentComponent": "96",
  "elk.layered.cycleBreaking.strategy": "GREEDY",
  "elk.layered.layering.strategy": "NETWORK_SIMPLEX",
  "elk.layered.crossingMinimization.strategy": "LAYER_SWEEP",
  "elk.layered.nodePlacement.strategy": "NETWORK_SIMPLEX",
  "elk.layered.nodePlacement.favorStraightEdges": "true",
  "elk.layered.spacing.nodeNodeBetweenLayers": "90",
  "elk.layered.spacing.edgeNodeBetweenLayers": "30",
  "elk.layered.spacing.edgeEdgeBetweenLayers": "14",
  "elk.layered.thoroughness": "15",
  "elk.edgeLabels.placement": "CENTER",
  // Labels sit on their arc (the arc runs through the label), as in Ocelescope's earlier view (Nina, 2026-11-14).
  "elk.edgeLabels.inline": "true",
};

/**
 * Spacing of the compact layout (setting "Compact layout"): little white space, e.g. to export the whole graph
 * as a figure for a paper. Replaces the spacing options of `ELK_OPTIONS`.
 */
export const COMPACT_OPTIONS: Record<string, string> = {
  "elk.spacing.nodeNode": "12",
  "elk.spacing.edgeNode": "8",
  "elk.spacing.edgeEdge": "5",
  "elk.spacing.componentComponent": "24",
  "elk.layered.spacing.nodeNodeBetweenLayers": "28",
  "elk.layered.spacing.edgeNodeBetweenLayers": "10",
  "elk.layered.spacing.edgeEdgeBetweenLayers": "5",
};

/** Width-to-height ratio of a sheet of paper (ISO 216: 1 : √2) per orientation. */
export const PAPER_RATIOS: Record<Exclude<PaperRatio, "off">, number> = { portrait: Math.SQRT1_2, landscape: Math.SQRT2 };

/**
 * Options of the setting "Paper" (Nina, 2026-11-23): ELK's graph wrapping cuts the chain of layers into several rows
 * (left to right) or columns (top to bottom) and places them below / next to each other, aiming at the ratio
 * `elk.aspectRatio`; arcs between the parts are routed around. Separate components are packed with the same ratio.
 * Added to the spacing options, so it works with and without "Compact".
 */
export const paperOptions = (aspectRatio: number): Record<string, string> => ({
  "elk.layered.wrapping.strategy": "MULTI_EDGE",
  "elk.aspectRatio": aspectRatio.toFixed(3),
});

/** How many ELK runs "Paper" may use to get closer to the ratio (`layoutForPaper`). */
const PAPER_TRIES = 4;

let probe: HTMLSpanElement | null = null;

/**
 * Width of a text in pixels as the browser renders it (an invisible span in the page, so the same font as the
 * nodes; a canvas measurement can differ from the rendered text). Outside the browser: approximated by the
 * number of characters.
 */
export const textWidth = (text: string, fontSize: number, weight = 400): number => {
  if (typeof document === "undefined") return text.length * fontSize * 0.6;
  if (!probe) {
    probe = document.createElement("span");
    Object.assign(probe.style, { position: "absolute", visibility: "hidden", whiteSpace: "pre", left: "-9999px", top: "0" });
    document.body.appendChild(probe);
  }
  probe.style.fontSize = `${fontSize}px`;
  probe.style.fontWeight = String(weight);
  probe.textContent = text;
  return probe.getBoundingClientRect().width;
};

/**
 * Break an activity name into lines of at most `maxWidth` pixels, at spaces (a single word longer than
 * that gets a line of its own). The name is never cut.
 */
export const wrapName = (name: string, maxWidth: number = SIZES.maxNameWidth, weight = 400): string[] => {
  const lines: string[] = [];
  let line = "";
  for (const word of name.split(/\s+/)) {
    const candidate = line ? `${line} ${word}` : word;
    if (line && textWidth(candidate, SIZES.nameFont, weight) > maxWidth) {
      lines.push(line);
      line = word;
    } else line = candidate;
  }
  if (line) lines.push(line);
  return lines.length ? lines : [name];
};

/** Id of the start / end node of an object type. */
export const startId = (objectType: string) => `start:${objectType}`;
export const endId = (objectType: string) => `end:${objectType}`;
const activityId = (activity: string) => `activity:${activity}`;

/** What an activity node shows, with its size. */
export type ActivityNodeData = {
  kind: "activity";
  activity: string;
  lines: string[];
  /** Font weight of the name: bold only in the compact layout (Nina, 2026-11-14). */
  nameWeight: number;
  events: number;
  logEvents: number;
  /** Object types involved in the counted events: selected ones (drawn as arcs) and the others (circles). */
  involved: { objectType: string; events: number; objects: number; selected: boolean }[];
  /** Location nodes (Nina, 2026-11-29, `lib/nodeDecoration.ts`): the line of medians below the frequency, the kind
   * badges after the frequency and the hover lines of the statistics. */
  stat?: string | null;
  badges?: string[];
  statHover?: string[];
  /** Heatmap fill and whether its text is white (set when drawing, not by the layout). */
  fill?: string;
  dark?: boolean;
  width: number;
  height: number;
};

/** What a page adds to the nodes (`lib/nodeDecoration.ts`). */
export type NodeDecoration = (activity: string) => { stat: string | null; badges: string[]; hover: string[] };

/** Width of a kind badge in a node (letter in 9 px plus padding) and the gap before it. */
export const BADGE = { font: 9, pad: 2, gap: 1 } as const;
export const badgeWidth = (letter: string) => textWidth(letter, BADGE.font) + 2 * BADGE.pad;

/** A start or end node of an object type. */
export type TerminalNodeData = { kind: "start" | "end"; objectType: string; width: number; height: number };

export type LaidOutNode = { id: string; x: number; y: number; data: ActivityNodeData | TerminalNodeData };
export type LaidOutArc = {
  id: string;
  source: string;
  target: string;
  objectType: string;
  /** The arc's activities as sent by the backend (null = start / end node), to identify it (e.g. for removing it). */
  sourceActivity: string | null;
  targetActivity: string | null;
  count: number;
  objects: number;
  /** Shown only because of "Stay connected". */
  connecting: boolean;
  label: string;
  path: string;
  labelPosition: Point | null;
};
/** A layout; `generation` changes with every new ELK run (not when a layout is only reduced, `reduceLayout`). */
export type Layout = { nodes: LaidOutNode[]; arcs: LaidOutArc[]; generation: number };

/** Counter of ELK runs (`Layout.generation`). */
let generations = 0;

/**
 * Size of an activity node: wrapped name, then one row with the frequency and a circle per unselected type
 * (in the same row, so the node stays flat; Nina, 2026-11-14).
 */
const activitySize = (lines: string[], nameWeight: number, events: number, circles: number, stat: string | null = null, badges: string[] = []) => {
  const nameWidth = Math.max(...lines.map((l) => textWidth(l, SIZES.nameFont, nameWeight)));
  const frequencyWidth = textWidth(events.toLocaleString("en-GB"), SIZES.frequencyFont);
  const circlesWidth = circles ? SIZES.circleGap * 2 + circles * SIZES.circle + (circles - 1) * SIZES.circleGap : 0;
  const badgesWidth = badges.reduce((w, b) => w + BADGE.gap + badgeWidth(b), badges.length ? SIZES.circleGap : 0);
  const statWidth = stat ? textWidth(stat, SIZES.frequencyFont) : 0;
  // + 4: the node's border (1 px each side) and rounding.
  const width = Math.ceil(Math.max(nameWidth, frequencyWidth + badgesWidth + circlesWidth, statWidth, 24) + 2 * SIZES.padX + 4);
  const statHeight = stat ? SIZES.frequencyFont + 3 : 0;
  const height = Math.ceil(2 * SIZES.padY + 3 + lines.length * SIZES.nameLine + Math.max(SIZES.frequencyFont + 3, SIZES.circle) + statHeight);
  return { width, height };
};

/** SVG path of an ELK edge section; with spline routing, ELK's bend points are cubic Bézier control points. */
export const sectionPath = (section: NonNullable<ElkExtendedEdge["sections"]>[number]): string => {
  const points: Point[] = [section.startPoint, ...(section.bendPoints ?? []), section.endPoint];
  const control = [section.startPoint, ...(section.bendPoints ?? [])];
  if ((control.length - 1) % 3 === 2) control.push(section.endPoint);
  if (control.length >= 4 && (control.length - 1) % 3 === 0) {
    let path = `M ${control[0].x},${control[0].y}`;
    for (let i = 1; i + 2 < control.length; i += 3)
      path += ` C ${control[i].x},${control[i].y} ${control[i + 1].x},${control[i + 1].y} ${control[i + 2].x},${control[i + 2].y}`;
    return path;
  }
  return points.map((p, i) => `${i ? "L" : "M"} ${p.x},${p.y}`).join(" ");
};

/**
 * The point halfway along an ELK edge section (by length), drawn as `sectionPath` draws it: cubic Bézier curves for
 * spline routing, straight lines otherwise. Used for the arc labels with "Paper" (no ELK label placement there).
 * Example: the section (0, 0) → (100, 0) without bend points gives (50, 0).
 *
 * @param section The ELK edge section.
 * @returns The midpoint.
 */
export const pathMidpoint = (section: NonNullable<ElkExtendedEdge["sections"]>[number]): Point => {
  const control = [section.startPoint, ...(section.bendPoints ?? [])];
  if ((control.length - 1) % 3 === 2) control.push(section.endPoint);
  const samples: Point[] = [];
  if (control.length >= 4 && (control.length - 1) % 3 === 0) {
    for (let i = 0; i + 3 < control.length; i += 3) {
      const [p0, p1, p2, p3] = control.slice(i, i + 4);
      for (let k = i ? 1 : 0; k <= 16; k += 1) {
        const t = k / 16;
        const u = 1 - t;
        samples.push({
          x: u * u * u * p0.x + 3 * u * u * t * p1.x + 3 * u * t * t * p2.x + t * t * t * p3.x,
          y: u * u * u * p0.y + 3 * u * u * t * p1.y + 3 * u * t * t * p2.y + t * t * t * p3.y,
        });
      }
    }
  } else samples.push(section.startPoint, ...(section.bendPoints ?? []), section.endPoint);
  const lengths = samples.slice(1).map((p, i) => Math.hypot(p.x - samples[i].x, p.y - samples[i].y));
  let remaining = lengths.reduce((a, b) => a + b, 0) / 2;
  for (const [i, length] of lengths.entries()) {
    if (remaining <= length && length > 0) {
      const t = remaining / length;
      return { x: samples[i].x + (samples[i + 1].x - samples[i].x) * t, y: samples[i].y + (samples[i + 1].y - samples[i].y) * t };
    }
    remaining -= length;
  }
  return samples[samples.length - 1];
};

const elk = new ELK();

/**
 * Lay out the graph with ELK: one node per shown activity, a start and an end node per selected object type
 * that has a kept start / end arc, one edge per kept arc (labelled with its count or its objects).
 * Start and end nodes get no layer constraint, so ELK places them next to their first / last activities
 * instead of all in the first / last layer.
 * `compact` replaces the spacing by `COMPACT_OPTIONS` and sets activity names in bold; `paper` aims the layout at the
 * ratio of a sheet of paper (`layoutForPaper`).
 */
export const layoutGraph = async (
  graph: DirectlyFollowsGraph,
  direction: Direction,
  arcLabel: ArcLabel,
  compact = false,
  paper: PaperRatio = "off",
  decorate?: NodeDecoration,
): Promise<Layout> => {
  const selected = new Set(graph.object_types.filter((t) => t.selected).map((t) => t.object_type));
  const data = new Map<string, ActivityNodeData | TerminalNodeData>();

  for (const a of graph.activities) {
    const nameWeight = compact ? 600 : 400;
    const lines = wrapName(a.activity, SIZES.maxNameWidth, nameWeight);
    const involved = a.object_types.map((t) => ({
      objectType: t.object_type,
      events: t.events,
      objects: t.objects,
      selected: selected.has(t.object_type),
    }));
    const circles = involved.filter((t) => !t.selected).length;
    const extra = decorate?.(a.activity);
    data.set(activityId(a.activity), {
      kind: "activity",
      activity: a.activity,
      lines,
      nameWeight,
      events: a.events,
      logEvents: a.log_events,
      involved,
      stat: extra?.stat ?? null,
      badges: extra?.badges ?? [],
      statHover: extra?.hover ?? [],
      ...activitySize(lines, nameWeight, a.events, circles, extra?.stat ?? null, extra?.badges ?? []),
    });
  }
  const terminal = (kind: "start" | "end", objectType: string) => {
    const id = kind === "start" ? startId(objectType) : endId(objectType);
    if (!data.has(id)) data.set(id, { kind, objectType, width: SIZES.terminal, height: SIZES.terminal });
    return id;
  };

  const arcs = graph.arcs.map((arc, index) => {
    const source = arc.source == null ? terminal("start", arc.object_type) : activityId(arc.source);
    const target = arc.target == null ? terminal("end", arc.object_type) : activityId(arc.target);
    const label = (arcLabel === "count" ? arc.count : arc.objects).toLocaleString("en-GB");
    return { id: `arc:${index}`, source, target, arc, label };
  });

  const root: ElkNode = {
    id: "root",
    layoutOptions: { ...ELK_OPTIONS, ...(compact ? COMPACT_OPTIONS : {}), "elk.direction": direction },
    children: [...data.entries()].map(([id, d]) => ({
      id,
      width: d.width,
      height: d.height,
      ...(d.kind === "activity"
        ? {}
        : {
            labels: [{ text: d.objectType, width: textWidth(d.objectType, SIZES.smallFont) + 4, height: SIZES.smallFont + 4 }],
            layoutOptions: { "elk.nodeLabels.placement": "OUTSIDE V_BOTTOM H_CENTER" },
          }),
    })),
    edges: arcs.map((a) => ({
      id: a.id,
      sources: [a.source],
      targets: [a.target],
      // ELK (0.12) fails on graph wrapping with spline routing and edge labels: with "Paper", the labels are placed
      // halfway along the arcs afterwards (`pathMidpoint`).
      labels:
        paper === "off"
          ? [
              {
                text: a.label,
                width: textWidth(a.label, SIZES.smallFont) + 6,
                height: SIZES.smallFont + 2,
                layoutOptions: { "elk.edgeLabels.inline": "true" },
              },
            ]
          : [],
    })),
  };
  const result = paper === "off" ? await elk.layout(root) : await layoutForPaper(root, PAPER_RATIOS[paper]);

  const nodes: LaidOutNode[] = (result.children ?? []).map((n) => ({
    id: n.id,
    x: n.x ?? 0,
    y: n.y ?? 0,
    data: data.get(n.id) as ActivityNodeData | TerminalNodeData,
  }));
  const routed = new Map((result.edges ?? []).map((e) => [e.id, e]));
  generations += 1;
  return {
    generation: generations,
    nodes,
    arcs: arcs.map((a) => {
      const edge = routed.get(a.id);
      const section = edge?.sections?.[0];
      const label = edge?.labels?.[0];
      return {
        id: a.id,
        source: a.source,
        target: a.target,
        objectType: a.arc.object_type,
        sourceActivity: a.arc.source ?? null,
        targetActivity: a.arc.target ?? null,
        count: a.arc.count,
        objects: a.arc.objects,
        connecting: a.arc.connecting ?? false,
        label: a.label,
        path: section ? sectionPath(section) : "",
        labelPosition:
          label?.x != null && label?.y != null
            ? { x: label.x + (label.width ?? 0) / 2, y: label.y + (label.height ?? 0) / 2 }
            : section && paper !== "off"
              ? pathMidpoint(section)
              : null,
      };
    }),
  };
};

/**
 * Lay out `root` with graph wrapping (`paperOptions`) so that its width-to-height ratio comes close to `target`. ELK
 * reaches the requested ratio only roughly (it cuts between whole layers), so the request is corrected by the ratio
 * reached and laid out again, at most `PAPER_TRIES` times; the result closest to the target (by the factor between
 * the ratios) is kept.
 * Example: target 0.707 (portrait); a first run gives 1.03, the second asks for 0.707 × 0.707 / 1.03 = 0.485 and gets
 * 0.74, which is kept unless a later run comes closer.
 *
 * @param root The ELK graph with its layout options.
 * @param target Width divided by height, e.g. `PAPER_RATIOS.portrait`.
 * @returns The laid-out graph closest to the ratio.
 */
export const layoutForPaper = async (root: ElkNode, target: number): Promise<ElkNode> => {
  let request = target;
  let best: { node: ElkNode; error: number } | null = null;
  for (let i = 0; i < PAPER_TRIES; i += 1) {
    const node = await elk.layout(structuredClone({ ...root, layoutOptions: { ...root.layoutOptions, ...paperOptions(request) } }));
    const ratio = (node.width ?? 1) / Math.max(node.height ?? 1, 1);
    const error = Math.abs(Math.log(ratio / target));
    if (!best || error < best.error) best = { node, error };
    // Within 10 %, or the graph cannot be wrapped further: stop.
    if (error < Math.log(1.1)) break;
    request = Math.min(20, Math.max(0.05, (request * target) / ratio));
  }
  return (best as { node: ElkNode }).node;
};

/** Key of an arc: object type, source and target activity (null = start / end). */
const arcIdentity = (objectType: string, source: string | null | undefined, target: string | null | undefined) =>
  JSON.stringify([objectType, source ?? null, target ?? null]);

/**
 * Reuse a layout for a graph whose arcs are a subset of the laid-out ones (e.g. after removing an arc by hand; Nina,
 * 2026-11-17): the laid-out arcs that are still in the graph keep their routes, nodes without arcs are dropped, and
 * nothing moves. Returns null if the graph has an arc that is not laid out (then a new layout is needed).
 *
 * Example: removing load truck → unload truck keeps every other arc and node where it was; if that leaves
 * unload truck without arcs, its node disappears and leaves a gap.
 *
 * @param layout The current layout.
 * @param graph The new graph (arcs already filtered by the arc settings).
 * @returns The reduced layout, or null.
 */
export const reduceLayout = (layout: Layout, graph: DirectlyFollowsGraph): Layout | null => {
  const laidOut = new Map(layout.arcs.map((a) => [arcIdentity(a.objectType, a.sourceActivity, a.targetActivity), a]));
  const arcs: LaidOutArc[] = [];
  for (const arc of graph.arcs) {
    const known = laidOut.get(arcIdentity(arc.object_type, arc.source, arc.target));
    if (!known) return null;
    arcs.push({ ...known, connecting: arc.connecting ?? false });
  }
  const used = new Set(arcs.flatMap((a) => [a.source, a.target]));
  return { nodes: layout.nodes.filter((n) => used.has(n.id)), arcs, generation: layout.generation };
};
