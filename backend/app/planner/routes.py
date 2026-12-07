from uuid import UUID
from typing import Annotated
from fastapi import APIRouter, Request, Query
from app.planner.schemas import (
    PlannerRequest,
    PlannerRun,
    PlannerPage,
    AdoptionRequest,
    Adoption,
)

router = APIRouter(
    prefix="/api/v1/sessions/{session_id}/planner-runs", tags=["Typed planner"]
)


@router.post("", response_model=PlannerRun)
async def plan(session_id: UUID, payload: PlannerRequest, request: Request):
    return await request.app.state.planner_service.run(
        str(session_id), payload, request.state.request_id
    )


@router.get("", response_model=PlannerPage)
def listing(
    session_id: UUID,
    request: Request,
    limit: Annotated[int, Query(ge=1, le=20)] = 10,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
):
    return request.app.state.planner.listing(str(session_id), limit, offset)


@router.get("/{run_id}", response_model=PlannerRun)
def get(session_id: UUID, run_id: UUID, request: Request):
    return request.app.state.planner.get(str(session_id), str(run_id))


@router.get("/{run_id}/events")
def history(session_id: UUID, run_id: UUID, request: Request):
    return request.app.state.planner.history(str(session_id), str(run_id))


@router.post("/{run_id}/adopt", response_model=Adoption)
def adopt(session_id: UUID, run_id: UUID, payload: AdoptionRequest, request: Request):
    return request.app.state.planner.adopt(
        str(session_id), str(run_id), payload.expected_session_revision
    )
