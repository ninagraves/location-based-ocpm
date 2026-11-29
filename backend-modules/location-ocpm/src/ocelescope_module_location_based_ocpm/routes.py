"""API routes of the module."""

from importlib.metadata import version

from fastapi import APIRouter
from pydantic import BaseModel

from ocelescope_module_location_based_ocpm.configuration_routes import router as configuration_router
from ocelescope_module_location_based_ocpm.dfg_routes import router as dfg_router
from ocelescope_module_location_based_ocpm.instance_routes import router as instance_router
from ocelescope_module_location_based_ocpm.location_graph_routes import router as location_graph_router
from ocelescope_module_location_based_ocpm.object_type_routes import router as object_type_router
from ocelescope_module_location_based_ocpm.overview_routes import router as overview_router
from ocelescope_module_location_based_ocpm.settings_routes import router as settings_router
from ocelescope_module_location_based_ocpm.visit_routes import router as visit_router

router = APIRouter()
router.include_router(configuration_router)
router.include_router(settings_router)
router.include_router(overview_router)
router.include_router(dfg_router)
router.include_router(instance_router)
router.include_router(object_type_router)
router.include_router(visit_router)
router.include_router(location_graph_router)


class StatusResponse(BaseModel):
    """Versions of the running backend, shown on the pages to confirm the connection."""

    module_version: str
    ocelescope_version: str


@router.get("/status", operation_id="getStatus", response_model=StatusResponse)
def get_status() -> StatusResponse:
    """Report that the backend module is running, with the installed versions.

    Returns:
        StatusResponse: Version of this module and of the `ocelescope` library.
    """
    return StatusResponse(
        module_version=version("ocelescope-module-location-based-ocpm"),
        ocelescope_version=version("ocelescope"),
    )
