"""Run a real local-model investigation through the running project API."""
import json
from pathlib import Path
from uuid import uuid4
import httpx

def main():
    root=Path(__file__).resolve().parents[2]
    runtime=json.loads((root/'.chanakya-runtime.json').read_text())
    if runtime.get('application')!='Chanakya Local Backend':raise SystemExit('Start the project launcher first')
    api=runtime['url']
    with httpx.Client(base_url=api+'/api/v1',trust_env=False,follow_redirects=False,timeout=930) as c:
        spec=c.get(api+'/openapi.json');spec.raise_for_status()
        if spec.json()['info']['title']!='Chanakya Local Backend':raise SystemExit('Wrong application; stopped')
        def post(path,payload=None,**kw):
            response=c.post(path,json=payload,**kw) if payload is not None else c.post(path,**kw)
            if response.is_error:
                print(response.text);response.raise_for_status()
            return response.json()
        sid=post('/sessions',{'query':'Is full deployment approved?','domain_key':'general'})['session_id'];base='/sessions/'+sid
        h=post(base+'/hypotheses',{'expected_session_revision':1,'content':{'type':'factual','claim':'Full deployment is approved.','scope':'Synthetic policy check only.'}})
        post(base+'/documents?filename=synthetic-policy.txt&expected_session_revision=1',content=b'Only a library pilot is approved. Full deployment is not approved.',headers={'Content-Type':'text/plain'})
        snapshot=post(base+'/evidence/search',{'query':'full deployment approved','expected_session_revision':1,'limit':1})
        payload={'expected_session_revision':1,'hypothesis_id':h['hypothesis_id'],'snapshot_id':snapshot['snapshot_id'],'idempotency_key':str(uuid4())}
        print('Running genuine Qwen calls. Keep Ollama and the backend running.',flush=True)
        row=post(base+'/investigations',payload);r=row['result']
        if row['status']!='completed':raise SystemExit('Investigation did not complete')
        replay=post(base+'/investigations',payload)
        if replay!=row:raise SystemExit('Idempotent replay mismatch')
        verify=c.get(base+'/council-runs/'+row['id']+'/verify').json()
        if not verify['valid']:raise SystemExit('Audit verification failed')
        check={'session_id':sid,'run_id':row['id'],'head_hash':verify['head_hash'],'result':r}
        destination=root/'backend/data/adaptive-smoke-check.json';destination.parent.mkdir(exist_ok=True)
        destination.write_text(json.dumps(check,indent=2),encoding='utf-8')
        print(json.dumps({'run_id':row['id'],'stop_reason':r['stop_reason'],'budget':r['budget'],'assessments':r['support_assessments'],'recommendation':r['final_brief']['recommendation'],'abstained':r['uncertainty']['abstained']},indent=2))
        print('Inspect semantic support manually. A successful execution is not independent factual verification.')
        print('Saved restart check:',destination)
if __name__=='__main__':main()
