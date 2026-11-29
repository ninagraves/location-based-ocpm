// Module definition: name, label and pages of the module.
import { defineModule, defineModuleRoute } from "@ocelescope/core";
import { MapPinnedIcon } from "lucide-react";
import Configuration from "./routes/Configuration";
import DirectlyFollowsGraph from "./routes/DirectlyFollowsGraph";
import Instances from "./routes/Instances";
import LocationGraph from "./routes/LocationGraph";
import Overview from "./routes/Overview";

const configurationRoute = defineModuleRoute({
  name: "configuration",
  label: "Configuration",
  requiresOcel: true,
  component: Configuration,
});

const overviewRoute = defineModuleRoute({
  name: "overview",
  label: "Overview",
  requiresOcel: true,
  component: Overview,
});

const dfgRoute = defineModuleRoute({
  name: "dfg",
  label: "Directly-follows graph",
  requiresOcel: true,
  component: DirectlyFollowsGraph,
});

const locationGraphRoute = defineModuleRoute({
  name: "location-graph",
  label: "Location graph",
  requiresOcel: true,
  component: LocationGraph,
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
  routes: [configurationRoute, overviewRoute, dfgRoute, locationGraphRoute, instancesRoute],
});
