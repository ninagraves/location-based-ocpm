// Module definition: name, label and pages of the module.
import { defineModule, defineModuleRoute } from "@ocelescope/core";
import { MapPinnedIcon } from "lucide-react";
import Configuration from "./routes/Configuration";
import DirectlyFollowsGraph from "./routes/DirectlyFollowsGraph";
import Instances from "./routes/Instances";
import Visits from "./routes/Visits";

const configurationRoute = defineModuleRoute({
  name: "configuration",
  label: "Configuration",
  requiresOcel: true,
  component: Configuration,
});

const dfgRoute = defineModuleRoute({
  name: "dfg",
  label: "Directly-follows graph",
  requiresOcel: true,
  component: DirectlyFollowsGraph,
});

// The page "Location graph" was merged into the DFG page (Nodes: Visits; Nina, 2026-11-29).
const visitsRoute = defineModuleRoute({
  name: "visits",
  label: "Visits",
  requiresOcel: true,
  component: Visits,
});

const instancesRoute = defineModuleRoute({
  name: "instances",
  label: "Instances",
  requiresOcel: true,
  component: Instances,
});

export default defineModule({
  name: "locationBasedOcpm",
  label: "Location-based OCPM",
  description: "Location-based object-centric process mining for production and logistics",
  authors: [{ name: "Nina Graves" }],
  icon: MapPinnedIcon,
  routes: [configurationRoute, dfgRoute, visitsRoute, instancesRoute],
});
