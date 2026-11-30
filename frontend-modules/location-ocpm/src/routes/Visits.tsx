// The page "Visits" (Nina, 2026-11-29: a draft page with an overview of the computed visits; the content is Claude's
// suggestion): key numbers, one row per location and charts of the visits of the settings bar (V_max and V_map).
// Clicking a location selects it on the page "Directly-follows graph" (Nodes: Visits). At the bottom the example visits
// (Nina, 2026-11-30): the most frequent visit variants of all locations or of one. Documented in docs/pages/visits.md.
import { Alert, Group, Loader, Select, SimpleGrid, Stack, Text, Title, Tooltip } from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import { type DataTableSortStatus, DataTable } from "mantine-datatable";
import { useMemo, useState } from "react";
import { getVisitOverview, type VisitLocationRow } from "../api/locationBasedOcpm";
import type { DfgNodes } from "../components/DfgSettings";
import { ExampleVisits } from "../components/ExampleVisits";
import { BOTTOM } from "../components/LocationInspector";
import { ModulePage } from "../components/ModulePage";
import { plotConfig, ThemedPlot } from "../components/plots";
import { errorText } from "../lib/errors";
import { duration, num, pct } from "../lib/format";
import { usePageState } from "../lib/pageState";
import { useVisitStatus } from "../lib/visits";

/** Rows per page of the location table. */
const PAGE_SIZE = 15;
/** Choice "All locations" of the example visits. */
const ALL = "__all__";

/** A key number with an explanation on mouse-over. */
const KeyNumber = ({ label, value, info }: { label: string; value: string; info: string }) => (
  <Tooltip label={info} multiline w={280} withinPortal>
    <Stack gap={0} style={{ cursor: "help" }}>
      <Text size="lg" fw={700}>{value}</Text>
      <Text size="xs" c="dimmed">{label}</Text>
    </Stack>
  </Tooltip>
);

/** The overview of the visits of one log (waits for them). */
const VisitsContent = ({ ocelId }: { ocelId: string }) => {
  const { data: status } = useVisitStatus(ocelId);
  const ready = status?.state === "ready";
  const { data, error } = useQuery({
    queryKey: ["locationBasedOcpm", "visits", "overview", ocelId, status?.key],
    queryFn: ({ signal }) => getVisitOverview(ocelId, undefined, undefined, signal),
    enabled: ready,
  });
  const [, setNodes] = usePageState<DfgNodes>(`dfg.nodes.${ocelId}`, "activities");
  const [selected, setSelected] = usePageState<Record<string, string | null>>(`dfg.selected.${ocelId}`, {});
  const [sort, setSort] = useState<DataTableSortStatus<VisitLocationRow>>({ columnAccessor: "visits", direction: "desc" });
  const [page, setPage] = useState(1);
  const [exampleAt, setExampleAt] = usePageState<string>(`visits.examples.location.${ocelId}`, ALL);
  const rows = useMemo(() => {
    const all = [...(data?.locations ?? [])];
    const key = sort.columnAccessor as keyof VisitLocationRow;
    all.sort((a, b) => {
      const x = a[key] ?? -Infinity;
      const y = b[key] ?? -Infinity;
      const order = typeof x === "string" ? String(x).localeCompare(String(y)) : (x as number) - (y as number);
      return sort.direction === "asc" ? order : -order;
    });
    return all;
  }, [data, sort]);
  const charts = useMemo(
    () =>
      (data?.charts ?? []).map((chart) => {
        const { template: _template, width: _width, ...layout } = (chart.figure.layout ?? {}) as Record<string, unknown>;
        return { ...chart, data: (chart.figure.data ?? []) as object[], layout: { ...layout, autosize: true } as Record<string, unknown> };
      }),
    [data],
  );

  if (status?.state === "failed") return <Alert color="red">{`The visits could not be computed: ${status.error}`}</Alert>;
  if (status?.state === "not_configured") return <Alert color="gray">Apply a configuration first (page Configuration).</Alert>;
  if (!ready)
    return (
      <Group gap={6}>
        <Loader size={14} />
        <Text size="sm" c="dimmed">The visits are being computed in the background (settings bar, row “Visits”)…</Text>
      </Group>
    );
  if (error) return <Alert color="red">{errorText(error)}</Alert>;
  if (!data) return <Loader size="sm" />;
  const k = data.key_numbers;
  const chosen = selected.visits ?? null;
  return (
    <Stack gap="md">
      <Text size="xs" c="dimmed">
        Draft. The visits of the settings bar (row “Visits”: ℓ, high-level function, κ_max, Δ_max, strategy): the maximal
        visits V_max and the mapping set V_map chosen from them by the strategy.
      </Text>
      <Group gap="xl">
        <KeyNumber label="maximal visits" value={num(k.n_maximal)} info="|V_max|: maximal visits of all handling units." />
        <KeyNumber label="visits (V_map)" value={num(k.n_visits)} info="|V_map|: the visits chosen by the strategy (the final visits)." />
        <KeyNumber label="handling units" value={num(k.n_handling_units)} info="Handling units with visits." />
        <KeyNumber label="visits per HU" value={k.visits_per_hu == null ? "–" : k.visits_per_hu.toFixed(1)} info="Mean number of visits of V_map per handling unit." />
        <KeyNumber label="HUs resolved" value={num(k.n_resolved_handling_units)} info="Handling units whose maximal visits are not disjoint, so that the strategy had to choose." />
        <KeyNumber label="locations" value={num(k.n_locations)} info="Locations with visits (⊥ not counted)." />
        <KeyNumber label="interrupted visits" value={num(k.n_interrupted)} info="Visits of V_map with an absorbed excursion." />
        <KeyNumber label="excursions" value={num(k.n_excursions)} info="Excursions absorbed by the visits of V_map." />
        <KeyNumber label="internal / external shifts" value={`${num(k.n_internal_shifts)} / ${num(k.n_external_shifts)}`} info="Shifts within the visits of V_map." />
        <KeyNumber label="vehicle-only visits" value={num(k.n_vehicle_only)} info="Visits of V_map whose relations at their location are all on vehicles." />
        <KeyNumber label="unlocated visits" value={num(k.n_unlocated)} info="Visits of V_map to ⊥." />
        <KeyNumber label="native relations" value={pct(k.native_share)} info="Share of the relations of V_map at their visit's location." />
        <KeyNumber label="median duration" value={duration(k.median_duration)} info="Median duration of the visits of V_map (entry to exit)." />
        <KeyNumber label="computed in" value={duration(k.seconds)} info="Time the background computation took." />
      </Group>
      <Title order={4}>Locations</Title>
      <Text size="xs" c="dimmed">
        {chosen ? `Selected on the page “Directly-follows graph” (Nodes: Visits): ${chosen}. ` : ""}
        Click a location to select it there (DFG of its visits, profile and example visits).
      </Text>
      <DataTable<VisitLocationRow>
        withTableBorder
        withColumnBorders
        striped
        highlightOnHover
        fz="xs"
        minHeight={160}
        idAccessor="location"
        records={rows.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE)}
        totalRecords={rows.length}
        page={page}
        onPageChange={setPage}
        recordsPerPage={PAGE_SIZE}
        sortStatus={sort}
        onSortStatusChange={(s) => {
          setSort(s);
          setPage(1);
        }}
        onRowClick={({ record }) => {
          setNodes("visits");
          setSelected((s) => ({ ...s, visits: record.location }));
        }}
        rowStyle={(r) => (r.location === chosen ? { outline: "2px solid #CE108A", outlineOffset: -2 } : undefined)}
        columns={[
          { accessor: "location", title: "Location", sortable: true },
          { accessor: "visits", title: "Visits", sortable: true, textAlign: "right", render: (r) => num(r.visits) },
          { accessor: "handling_units", title: "HUs", sortable: true, textAlign: "right", render: (r) => num(r.handling_units) },
          { accessor: "maximal_visits", title: "Maximal visits", sortable: true, textAlign: "right", render: (r) => num(r.maximal_visits) },
          { accessor: "median_duration", title: "Median duration", sortable: true, textAlign: "right", render: (r) => duration(r.median_duration) },
          { accessor: "mean_duration", title: "Mean duration", sortable: true, textAlign: "right", render: (r) => duration(r.mean_duration) },
          { accessor: "median_events", title: "Median events", sortable: true, textAlign: "right", render: (r) => num(r.median_events) },
          { accessor: "interrupted_share", title: "Interrupted", sortable: true, textAlign: "right", render: (r) => pct(r.interrupted_share) },
          { accessor: "excursions", title: "Excursions", sortable: true, textAlign: "right", render: (r) => num(r.excursions) },
          { accessor: "internal_shifts", title: "Internal shifts", sortable: true, textAlign: "right", render: (r) => num(r.internal_shifts) },
          { accessor: "external_shifts", title: "External shifts", sortable: true, textAlign: "right", render: (r) => num(r.external_shifts) },
          { accessor: "vehicle_only_share", title: "Vehicle-only", sortable: true, textAlign: "right", render: (r) => pct(r.vehicle_only_share) },
          { accessor: "processing_share", title: "With processing", sortable: true, textAlign: "right", render: (r) => pct(r.processing_share) },
        ]}
        paginationText={({ from, to, totalRecords }) => `${num(from)}–${num(to)} of ${num(totalRecords)} locations`}
      />
      <SimpleGrid cols={{ base: 1, lg: 2 }} spacing="lg">
        {charts.map((chart) => (
          <Stack key={chart.id} gap={2} style={{ minWidth: 0 }}>
            <Tooltip label={chart.description} multiline w={320} withinPortal>
              <Text size="sm" fw={600} style={{ cursor: "help", alignSelf: "flex-start" }}>{chart.title}</Text>
            </Tooltip>
            <ThemedPlot
              data={chart.data as never}
              layout={chart.layout as never}
              config={{ ...plotConfig(`visits ${chart.title}`), displayModeBar: true } as never}
              useResizeHandler
              style={{ width: "100%", height: (chart.layout.height as number | undefined) ?? 260 }}
            />
          </Stack>
        ))}
      </SimpleGrid>
      <Group gap="md" align="center">
        <Title order={4}>Example visits</Title>
        <Select
          size="xs"
          w={240}
          aria-label="Location of the example visits"
          searchable
          value={exampleAt}
          onChange={(v) => v && setExampleAt(v)}
          data={[{ value: ALL, label: "All locations" }, ...rows.map((r) => ({ value: r.location, label: r.location }))]}
          allowDeselect={false}
          comboboxProps={{ withinPortal: true }}
        />
      </Group>
      <ExampleVisits
        ocelId={ocelId}
        location={exampleAt === ALL ? undefined : exampleAt === BOTTOM ? null : exampleAt}
        visitKey={status?.key ?? ""}
        where={exampleAt === ALL ? "all locations" : exampleAt}
      />
    </Stack>
  );
};

/** The page. */
export default function VisitsPage() {
  return <ModulePage title="Visits">{({ ocelId }) => <VisitsContent ocelId={ocelId} />}</ModulePage>;
}
