import json
from uuid import uuid4
import httpx
import pytest
from fastapi.testclient import TestClient
from app.research.policy import Budget, stopping, source_groups
from app.research.schemas import Limits, DiscoveryRequest
from app.research.discovery import discover
from app.core.errors import BackendError
from conftest import envelope
from test_intelligence import setup, out


def adaptive_model(req):
    body=json.loads(req.content)
    if 'relation' in body['format'].get('properties',{}):
        content={'relation':'contradicts','quote':'Full deployment is not approved.',
                 'rationale':'The passage explicitly denies full deployment.','scope_limitation':'Only this synthetic policy.'}
    else:
        content=out()
        if 'revision_reason' in body['format']['properties']:
            content|={'revision_reason':'The quoted policy remains controlling evidence.','changed_assumption':''}
    return httpx.Response(200,json=envelope(json.dumps(content)))


def test_adaptive_end_to_end_budget_plan_assessment_replay_reviews(api_factory):
    app,calls=api_factory(chat=adaptive_model)
    with TestClient(app,base_url='http://localhost') as c:
        path,payload,_=setup(c)
        preview=c.post(path+'/investigations/plan',json=payload)
        assert preview.status_code==200,preview.text
        assert len(preview.json()['tasks'])==4
        response=c.post(path+'/investigations',json=payload)
        assert response.status_code==200,response.text
        row=response.json();r=row['result'];rid=row['id']
        assert r['execution_kind']=='evidence_adaptive_investigation'
        assert r['budget']['calls']==5  # assessment + independent drafts + jury + synthesis
        assert not r['uncertainty']['abstained']
        assert r['support_assessments'][0]['relation']=='contradicts'
        assert r['support_assessments'][0]['semantic_support_verified'] is False
        assert len(r['source_context'])==1
        assert r['control_actions'][0]['action']=='evaluate'
        chat_calls=[q for q in calls if q.url.path=='/api/chat']
        for req in chat_calls[1:3]:assert json.loads(json.loads(req.content)['messages'][1]['content'])['prior_arguments']==[]
        count=len(calls);assert c.post(path+'/investigations',json=payload).json()==row
        assert len(calls)==count
        reviews=path+'/council-runs/'+rid+'/reviews'
        review={'expected_review_revision':0,'expected_session_revision':1,'idempotency_key':str(uuid4()),'kind':'support_correction',
                'target':'E1','rationale':'Reviewer confirms explicit denial in the policy.','source_aliases':['E1'],'relation':'contradicts'}
        result=c.post(reviews,json=review)
        assert result.status_code==201,result.text
        assert c.post(reviews,json=review).json()==result.json()
        correction=c.get(reviews).json();assert correction['revision']==1 and correction['integrity']['valid']
        assert correction['support_corrections']['E1']['relation']=='contradicts'
        assert c.get(path+'/council-runs/'+rid+'/verify').json()['valid']
        bad=review|{'idempotency_key':str(uuid4())}
        assert c.post(reviews,json=bad).status_code==409
        assert c.get(path+'/council-runs/'+rid).json()==row


def test_budget_abstains_preserves_partial_and_does_not_claim_consensus(api_factory):
    app,_=api_factory(chat=adaptive_model)
    with TestClient(app,base_url='http://localhost') as c:
        path,payload,_=setup(c)
        payload['limits']={'calls':1,'tokens':24000,'seconds':60,'retrievals':0}
        response=c.post(path+'/investigations',json=payload)
        assert response.status_code==200,response.text
        r=response.json()['result']
        assert r['budget']['calls']==1
        assert r['stop_reason']=='call_budget_exhausted'
        assert r['uncertainty']['abstained'] and r['consensus']['status']=='unresolved'
        assert r['final_brief']['position']=='uncertain'


def test_insufficient_assessment_blocks_confident_adoption(api_factory):
    def insufficient(req):
        response=adaptive_model(req);value=response.json();text=json.loads(value['message']['content'])
        if 'relation' in text:text['relation']='insufficient'
        return httpx.Response(200,json=envelope(json.dumps(text)))
    app,_=api_factory(chat=insufficient)
    with TestClient(app,base_url='http://localhost') as c:
        path,payload,_=setup(c);response=c.post(path+'/investigations',json=payload)
        assert response.status_code==200,response.text
        assert response.json()['result']['uncertainty']['abstained']


def test_conflict_revisions_and_resolution_overlay_cannot_erase_original(api_factory):
    n=0
    def conflict(req):
        nonlocal n
        body=json.loads(req.content)
        if 'relation' in body['format']['properties']:return adaptive_model(req)
        n+=1
        content=out('supports' if n==1 else 'contradicts')
        if 'revision_reason' in body['format']['properties']:
            content|={'revision_reason':'The exact policy quote contradicts the proposed deployment.','changed_assumption':''}
        return httpx.Response(200,json=envelope(json.dumps(content)))
    app,_=api_factory(chat=conflict)
    with TestClient(app,base_url='http://localhost') as c:
        path,payload,_=setup(c);response=c.post(path+'/investigations',json=payload)
        assert response.status_code==200,response.text
        row=response.json();r=row['result'];assert r['consensus']['status']=='contested'
        assert r['argument_revisions'] and r['uncertainty']['abstained']
        review_path=path+'/council-runs/'+row['id']+'/reviews'
        proposal={'expected_review_revision':0,'expected_session_revision':1,'idempotency_key':str(uuid4()),
                  'kind':'resolve_dispute','target':r['consensus']['disputes'][0]['id'],
                  'rationale':'The current policy explicitly rejects full deployment.','source_aliases':['E1'],'dispute_kind':'scope'}
        assert c.post(review_path,json=proposal).status_code==201
        view=c.get(review_path).json();assert view['dispute_overlays'][proposal['target']]['status']=='resolved'
        assert c.get(path+'/council-runs/'+row['id']).json()['result']['consensus']['status']=='contested'
        assert c.post(review_path,json=proposal|{'kind':'reopen_dispute','expected_review_revision':1,'idempotency_key':str(uuid4())}).status_code==201


def test_fabricated_assessor_quote_quarantined(api_factory):
    def bad(req):
        body=json.loads(req.content)
        if 'relation' in body['format']['properties']:
            return httpx.Response(200,json=envelope(json.dumps({'relation':'supports','quote':'Invented approval quotation.',
                'rationale':'Fabricated supporting evidence.','scope_limitation':'None known.'})))
        return adaptive_model(req)
    app,_=api_factory(chat=bad)
    with TestClient(app,base_url='http://localhost') as c:
        path,payload,_=setup(c);response=c.post(path+'/investigations',json=payload)
        assert response.status_code==502,response.text
        rows=c.get(path+'/council-runs').json()['items'];assert rows[0]['status']=='failed'
        events=c.get(path+'/council-runs/'+rows[0]['id']+'/events').json()
        assert len([e for e in events if e['event']=='validation_rejected'])==2


def test_duplicate_detection_and_token_reservations():
    sources={'E1':{'excerpt':'Full deployment is not approved.','document_sha256':'a'},
             'E2':{'excerpt':'Full deployment is not approved.','document_sha256':'b'}}
    assert source_groups(sources)[0]['same_file_or_text']==['E2']
    budget=Budget(Limits(calls=1,tokens=1024));r=budget.reserve(100,100)
    budget.settle(r,{'prompt_eval_count':20,'eval_count':10})
    assert budget.summary()['accounted_tokens']==30
    with pytest.raises(BackendError):budget.reserve(10,100)
    assert stopping([{'relation':'supports'},{'relation':'contradicts'}],[])[0]=='challenge'


def test_discovery_only_fixed_host_and_metadata(monkeypatch):
    import asyncio
    monkeypatch.setattr('app.research.discovery._last_request',0)
    def handler(req):
        assert req.url.host=='api.crossref.org' and req.url.scheme=='https'
        return httpx.Response(200,json={'message':{'items':[{'DOI':'10.1234/example','title':['Test paper'],'publisher':'Publisher'}]}})
    result=asyncio.run(discover(DiscoveryRequest(query='test research',consent_to_external_request=True),httpx.MockTransport(handler)))
    assert result['items'][0]['content_kind']=='bibliographic_metadata'
    assert result['items'][0]['url']=='https://doi.org/10.1234/example'


def test_review_restart_cross_session_and_export(api_factory):
    from app.main import create_app
    from app.core.config import Settings
    app,_=api_factory(chat=adaptive_model)
    with TestClient(app,base_url='http://localhost') as c:
        path,payload,_=setup(c);response=c.post(path+'/investigations',json=payload)
        assert response.status_code==200,response.text
        row=response.json();rid=row['id'];url=path+'/council-runs/'+rid+'/reviews'
        r={'expected_review_revision':0,'expected_session_revision':1,'idempotency_key':str(uuid4()),
           'kind':'decision_review','target':'decision','rationale':'I reviewed the original policy and the limitations.','decision':'request_changes'}
        assert c.post(url,json=r).status_code==201
        report=c.get(path+'/council-runs/'+rid+'/report')
        assert 'Claim-level support assessments' in report.text and 'Human review overlays' in report.text
        other=c.post('/api/v1/sessions',json={'query':'Is another deployment permitted?'}).json()['session_id']
        assert c.get('/api/v1/sessions/'+other+'/council-runs/'+rid+'/reviews').status_code==404
    with TestClient(create_app(Settings(_env_file=None)),base_url='http://localhost') as c:
        assert c.get(url).json()['revision']==1
        assert c.get(path+'/council-runs/'+rid+'/verify').json()['valid']


def test_metrics_calibration_family_leakage_and_missing_labels():
    from app.research.evaluation import brier,risk_coverage,fit_calibration,calibrated,check_family_separation,paired_interval
    assert brier([(1.,1),(0.,0)])==0
    with pytest.raises(ValueError):brier([(float('nan'),0)])
    with pytest.raises(ValueError):risk_coverage([{'correct':None,'abstained':False}])
    assert risk_coverage([{'correct':False,'abstained':True}])['selective_risk'] is None
    rows=[{'probability':.2,'label':1,'family':'a'},{'probability':.8,'label':0,'family':'b'}]
    model=fit_calibration(rows)
    assert calibrated(model,.5)==.5
    with pytest.raises(ValueError):check_family_separation({'calibration':rows,'test':rows})
    interval=paired_interval([1,1,1])
    assert interval['bootstrap_95_percentile']==[1,1]


def test_unknown_telemetry_keeps_reservation_and_never_reports_zero_usage():
    budget=Budget(Limits());r=budget.reserve(100,100)
    assert budget.summary()['input_tokens'] is None
    budget.settle(r,{})
    assert budget.summary()['accounted_tokens']==456 and not budget.summary()['telemetry_complete']


def test_discovery_denies_redirects_and_missing_consent(monkeypatch):
    import asyncio
    from pydantic import ValidationError
    with pytest.raises(ValidationError):DiscoveryRequest(query='test')
    monkeypatch.setattr('app.research.discovery._last_request',0)
    transport=httpx.MockTransport(lambda req:httpx.Response(302,headers={'Location':'http://127.0.0.1/private'}))
    with pytest.raises(BackendError):asyncio.run(discover(DiscoveryRequest(query='test',consent_to_external_request=True),transport))


def test_schema_role_capability_and_jury_identity_order(api_factory):
    app,calls=api_factory(chat=adaptive_model)
    with TestClient(app,base_url='http://localhost') as c:
        path,payload,_=setup(c);payload['jury_order']='reversed'
        response=c.post(path+'/investigations',json=payload);assert response.status_code==200,response.text
        events=c.get(path+'/council-runs/'+response.json()['id']+'/events').json()
        requests=[e['payload'] for e in events if e['event']=='model_request']
        jury=next(e for e in requests if e['role']=='jury')
        arguments=json.loads(jury['messages'][1]['content'])['prior_arguments']
        assert all('role' not in a for a in arguments)
        assert jury['schema']['properties']['next_query']['enum']==['']
