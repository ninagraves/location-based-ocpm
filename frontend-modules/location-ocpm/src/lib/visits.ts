// The visits of the settings bar (V_max and V_map), computed in the backend in the background once a configuration
// is applied or a setting changes (`visit_jobs.py`). Documented in docs/pages/settings-bar.md, section "Visits".
import { useGetVisitStatus, type VisitStatus } from "../api/locationBasedOcpm";

/** How often the status is asked again while the visits are computed (ms). */
export const VISIT_POLL_MS = 1500;

/** True while the visits are computed. */
export const isRunning = (status: VisitStatus | undefined) => status?.state === "running";

/**
 * The state of the visits of a log: not_configured, running, ready or failed (with |V_max|, |V_map| and the
 * computing time once ready). Asks again every `VISIT_POLL_MS` while they are computed, so pages that show visits
 * can wait for `state === "ready"` without blocking anything else.
 */
export const useVisitStatus = (ocelId: string) =>
  useGetVisitStatus(ocelId, undefined, {
    query: {
      enabled: !!ocelId,
      staleTime: 0,
      refetchInterval: (q) => (isRunning(q.state.data) ? VISIT_POLL_MS : false),
    },
  });
