from uuid import UUID
from fastapi import APIRouter, Request
from app.research.schemas import InvestigationRequest, ReviewRequest, DiscoveryRequest
from app.research.discovery import discover
from app.research.policy import plan
router=APIRouter(prefix='/api/v1/sessions/{session_id}',tags=['Research gaps'])

@router.post('/investigations')
async def investigate(session_id:UUID,payload:InvestigationRequest,request:Request):
    return await request.app.state.investigations.run(str(session_id),payload)

@router.post('/investigations/plan')
def preview(session_id:UUID,payload:InvestigationRequest,request:Request):
    context=request.app.state.councils.context(str(session_id),payload)
    return plan(context)

@router.get('/council-runs/{run_id}/reviews')
def reviews(session_id:UUID,run_id:UUID,request:Request):
    return request.app.state.reviews.view(str(session_id),str(run_id))

@router.post('/council-runs/{run_id}/reviews',status_code=201)
def review(session_id:UUID,run_id:UUID,payload:ReviewRequest,request:Request):
    return request.app.state.reviews.append(str(session_id),str(run_id),payload)

@router.post('/sources/discover')
async def discovery(session_id:UUID,payload:DiscoveryRequest,request:Request):
    request.app.state.decisions.get_session(str(session_id))
    return await discover(payload)
