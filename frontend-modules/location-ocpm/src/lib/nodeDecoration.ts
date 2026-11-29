// What the location nodes of a DFG show besides their name and frequency (Nina, 2026-11-29): the medians of their
// occurrences as an extra line (each optional, on by default), kind badges (vehicle-only, processing, transforming;
// optional, off by default) and a fill colour by one statistic, heatmap-style (default: median duration; in the DFG of
// the visits to a location with "Include excursions": the share of relations not at the location).
// The statistics come from the backend (`DirectlyFollowsGraph.node_stats`, `dfg/location_nodes.py`).
import type { DirectlyFollowsGraph, NodeStat } from "../api/locationBasedOcpm";
import { duration } from "./format";

/** The statistics that can colour the nodes, with their label and how a value is written. */
export const COLOUR_STATS = {
  median_duration: { label: "Median duration", text: (v: number) => duration(v) },
  median_events: { label: "Median events", text: (v: number) => `${round(v)} events` },
  median_internal_shifts: { label: "Median internal shifts", text: (v: number) => `${round(v)} internal shifts` },
  median_external_shifts: { label: "Median external shifts", text: (v: number) => `${round(v)} external shifts` },
  processing_share: { label: "Share with processing", text: (v: number) => `${Math.round(v * 100)} % with processing` },
  vehicle_share: { label: "Share vehicle-only", text: (v: number) => `${Math.round(v * 100)} % vehicle-only` },
  external_share: { label: "Share outside the location", text: (v: number) => `${Math.round(v * 100)} % outside the location` },
} as const;
export type ColourStat = keyof typeof COLOUR_STATS;
/** "none": all nodes white; "auto": the default of the graph (`defaultColourBy`). */
export type ColourBy = ColourStat | "none" | "auto";

/** The texts that can be shown in the nodes (Nina, 2026-11-29: all on by default). */
export type NodeTexts = { duration: boolean; events: boolean; shifts: boolean; badges: boolean };
export const DEFAULT_NODE_TEXTS: NodeTexts = { duration: true, events: true, shifts: true, badges: false };

/** Kind badges of the nodes, in this order (as in the location list of the sidebar). */
export const KIND_BADGES = [
  { key: "vehicle_only", letter: "V" },
  { key: "processing", letter: "P" },
  { key: "transformation", letter: "T" },
] as const;

/** A median as written in a node: whole numbers without decimals, others with one. */
const round = (v: number) => (Number.isInteger(v) ? String(v) : v.toFixed(1));

/** The statistics of a graph by node. */
export const statsByNode = (graph: DirectlyFollowsGraph): Map<string, NodeStat> =>
  new Map((graph.node_stats ?? []).map((s) => [s.activity, s]));

/** The statistics with a value at some node of the graph (the choices of "Colour by"). */
export const availableStats = (graph: DirectlyFollowsGraph): ColourStat[] =>
  (Object.keys(COLOUR_STATS) as ColourStat[]).filter((k) => (graph.node_stats ?? []).some((s) => s[k] != null));

/**
 * The default colouring: the share outside the location where some node has one above 0 (DFG of the visits with
 * "Include excursions"), else the median duration where there is one, else none.
 */
export const defaultColourBy = (graph: DirectlyFollowsGraph): ColourStat | "none" => {
  const stats = graph.node_stats ?? [];
  if (stats.some((s) => (s.external_share ?? 0) > 0)) return "external_share";
  if (stats.some((s) => s.median_duration != null)) return "median_duration";
  return "none";
};

/** The colouring in effect ("auto" resolved; a statistic the graph does not have falls back to the default). */
export const effectiveColourBy = (graph: DirectlyFollowsGraph, chosen: ColourBy | undefined): ColourStat | "none" => {
  if (!chosen || chosen === "auto") return defaultColourBy(graph);
  if (chosen === "none") return "none";
  return availableStats(graph).includes(chosen) ? chosen : defaultColourBy(graph);
};

/**
 * The extra line of a node: the medians switched on, e.g. "x̃ 2 h 5 min · 7 ev · 1/0 sh" (shifts: internal /
 * external; only where defined, i.e. for visits).
 */
export const statLine = (stat: NodeStat | undefined, texts: NodeTexts): string | null => {
  if (!stat) return null;
  const parts: string[] = [];
  if (texts.duration && stat.median_duration != null) parts.push(duration(stat.median_duration));
  if (texts.events && stat.median_events != null) parts.push(`${round(stat.median_events)} ev`);
  if (texts.shifts && stat.median_internal_shifts != null && stat.median_external_shifts != null)
    parts.push(`${round(stat.median_internal_shifts)}/${round(stat.median_external_shifts)} sh`);
  return parts.length ? `x̃ ${parts.join(" · ")}` : null;
};

/** The hover lines of a node's statistics. */
export const statHover = (stat: NodeStat | undefined): string[] => {
  if (!stat) return [];
  const lines = [`${stat.occurrences.toLocaleString("en-GB")} occurrences in the log`];
  for (const [key, meta] of Object.entries(COLOUR_STATS) as [ColourStat, (typeof COLOUR_STATS)[ColourStat]][]) {
    const value = stat[key];
    if (value != null) lines.push(`${meta.label}: ${meta.text(value)}`);
  }
  return lines;
};

/** Linear interpolation between two hex colours. */
const mix = (a: string, b: string, t: number) => {
  const pa = [1, 3, 5].map((i) => Number.parseInt(a.slice(i, i + 2), 16));
  const pb = [1, 3, 5].map((i) => Number.parseInt(b.slice(i, i + 2), 16));
  return `#${pa.map((x, i) => Math.round(x + (pb[i] - x) * t).toString(16).padStart(2, "0")).join("")}`;
};

/** Heatmap stops: white to petrol (light to dark: low to high), pink for the share outside the location. */
const SCALES: Record<"petrol" | "pink", string[]> = {
  petrol: ["#ffffff", "#a1dfd7", "#0098A1"],
  pink: ["#ffffff", "#f6c4e2", "#e15fb0"],
};

/** The colour of a position 0..1 on a scale. */
export const scaleColour = (t: number, scale: "petrol" | "pink" = "petrol") => {
  const stops = SCALES[scale];
  const x = Math.min(1, Math.max(0, t)) * (stops.length - 1);
  const i = Math.min(stops.length - 2, Math.floor(x));
  return mix(stops[i], stops[i + 1], x - i);
};

/**
 * The fill colour of every shown node for a statistic. Medians are coloured by their rank among the shown nodes (robust
 * to skewed durations: the lightest node has the smallest value, the darkest the largest); shares by their value (0 %
 * white, 100 % full colour), so that nodes only at the location stay white.
 *
 * @returns Node -> colour, and whether the text should be white (dark fills).
 */
export const nodeFills = (
  graph: DirectlyFollowsGraph,
  by: ColourStat | "none",
): Map<string, { fill: string; dark: boolean }> => {
  const fills = new Map<string, { fill: string; dark: boolean }>();
  if (by === "none") return fills;
  const stats = statsByNode(graph);
  const values = graph.activities
    .map((a) => [a.activity, stats.get(a.activity)?.[by]] as const)
    .filter((x): x is readonly [string, number] => x[1] != null);
  const share = by.endsWith("_share");
  const sorted = [...new Set(values.map(([, v]) => v))].sort((x, y) => x - y);
  for (const [node, value] of values) {
    const t = share ? value : sorted.length > 1 ? sorted.indexOf(value) / (sorted.length - 1) : 0.5;
    fills.set(node, { fill: scaleColour(t, by === "external_share" ? "pink" : "petrol"), dark: t > 0.8 });
  }
  return fills;
};

/** The legend text of a colouring. */
export const colourLegend = (by: ColourStat | "none") =>
  by === "none"
    ? ""
    : by.endsWith("_share")
      ? `Node colour: ${COLOUR_STATS[by].label.toLowerCase()} (white 0 %, full colour 100 %).`
      : `Node colour: ${COLOUR_STATS[by].label.toLowerCase()}, by rank among the shown nodes (lightest: smallest, darkest: largest).`;
