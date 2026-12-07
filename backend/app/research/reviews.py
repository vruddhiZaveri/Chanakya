from sqlalchemy import select,insert
from app.research.tables import reviews
from app.intelligence.repository import digest
from app.decisions.repository import now
from app.core.errors import BackendError

class ReviewRepository:
    def __init__(self,councils):self.councils=councils;self.database=councils.database
    def history(self,sid,rid):
        self.councils.get(sid,rid)
        with self.database.transaction() as c:
            return [dict(r) for r in c.execute(select(reviews).where(reviews.c.run_id==rid).order_by(reviews.c.revision)).mappings()]
    def append(self,sid,rid,payload):
        with self.database.transaction(write=True) as c:
            run=self.councils._row(c,sid,rid)
            session=self.councils.decisions._session(c,sid)
            if session['revision']!=payload.expected_session_revision or run['brief_revision']!=session['revision']:
                raise BackendError('revision_conflict','Review requires the current brief revision; preserve old runs as history.',409)
            if not run['result']:raise BackendError('result_not_available','Review needs a saved completed result.',409)
            history=[dict(r) for r in c.execute(select(reviews).where(reviews.c.run_id==rid).order_by(reviews.c.revision)).mappings()]
            body=payload.model_dump(mode='json')
            prior=next((x for x in history if x['idempotency_key']==str(payload.idempotency_key)),None)
            if prior:
                if prior['request']!=body:raise BackendError('idempotency_conflict','Review key belongs to different content.',409)
                return prior
            if len(history)!=payload.expected_review_revision:raise BackendError('review_revision_conflict','Reload review history before appending.',409)
            result=run['result'];sources=result['evidence'];disputes={d['id']:d for d in result['consensus'].get('disputes',[])}
            if set(payload.source_aliases)-sources.keys():raise BackendError('unknown_source','Review evidence must belong to this run.',422)
            if payload.shared_origin_alias and payload.shared_origin_alias not in sources:raise BackendError('unknown_source','Shared-origin reference must belong to this run.',422)
            if payload.kind in {'resolve_dispute','reopen_dispute'}:
                if payload.target not in disputes:raise BackendError('unknown_dispute','Review must identify a recorded dispute.',422)
                last=next((x for x in reversed(history) if x['request']['target']==payload.target and x['request']['kind'] in {'resolve_dispute','reopen_dispute'}),None)
                resolved=last is not None and last['request']['kind']=='resolve_dispute'
                if (payload.kind=='reopen_dispute')!=resolved:raise BackendError('invalid_dispute_transition','Resolve an open dispute or reopen a resolved dispute.',409)
            elif payload.kind in {'support_correction','source_context'} and payload.target not in sources:
                raise BackendError('unknown_source','Review target must be a source alias.',422)
            if payload.kind=='support_correction' and payload.target not in payload.source_aliases:
                raise BackendError('invalid_correction','Support correction must include its target source.',422)
            if payload.kind=='decision_review' and payload.target!='decision':raise BackendError('invalid_target','Decision review target must be decision.',422)
            values={'run_id':rid,'revision':len(history)+1,'idempotency_key':str(payload.idempotency_key),'request':body,
                    'created_at':now(),'previous_hash':history[-1]['hash'] if history else '0'*64}
            values['hash']=digest(values);c.execute(insert(reviews).values(**values));return values
    def view(self,sid,rid):
        run=self.councils.get(sid,rid);history=self.history(sid,rid);previous='0'*64;valid=True
        overlay={};disputes={};source_context={};decision=None
        for i,row in enumerate(history,1):
            valid &= row['revision']==i and row['previous_hash']==previous and digest({k:v for k,v in row.items() if k!='hash'})==row['hash']
            previous=row['hash'];r=row['request']
            if r['kind']=='support_correction':overlay[r['target']]=r
            if r['kind']=='source_context':source_context[r['target']]=r
            if r['kind'] in {'resolve_dispute','reopen_dispute'}:disputes[r['target']]={'status':'resolved' if r['kind']=='resolve_dispute' else 'unresolved','review':r}
            if r['kind']=='decision_review':decision=r
        return {'revision':len(history),'items':history,'support_corrections':overlay,'dispute_overlays':disputes,'source_context':source_context,
                'decision_review':decision,'integrity':{'valid':bool(valid),'head_hash':previous,'externally_anchored':False},
                'brief_outdated':self.councils.decisions.get_session(sid).revision!=run['brief_revision'],
                'authority':'Local human-submitted review; identity is not authenticated. Not independent factual verification.',
                'notice':'Overlays preserve original evidence, disputes and model outputs. Re-run to obtain a revised model recommendation.'}
