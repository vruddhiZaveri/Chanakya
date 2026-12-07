"""Real-model experiment collector. Does not invent human labels or research accuracy.
Run --help; use fresh output files. Errors are records, not dropped observations.
"""
import argparse
import hashlib
import json
from pathlib import Path
import random
import time
from uuid import uuid4
import httpx

ROOT=Path(__file__).resolve().parents[2]
VARIANTS=['direct','rag','fixed','adaptive','without-support','without-independent-drafts','without-stopping','without-revision']


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--api');parser.add_argument('--cases',type=Path,default=ROOT/'backend/benchmarks/gap_pilot.json')
    parser.add_argument('--output',type=Path,required=True);parser.add_argument('--variants',nargs='+',choices=VARIANTS,default=VARIANTS[:4])
    parser.add_argument('--repeats',type=int,default=1);parser.add_argument('--seed',type=int,default=37)
    args=parser.parse_args()
    if not 1<=args.repeats<=10:parser.error('Use 1–10 repeats')
    if args.output.exists():parser.error('Output exists; choose a new file')
    api=args.api
    if not api:
        runtime=json.loads((ROOT/'.chanakya-runtime.json').read_text())
        if runtime.get('application')!='Chanakya Local Backend':parser.error('Unexpected runtime identity')
        api=runtime['url']
    from urllib.parse import urlsplit
    url=urlsplit(api)
    if url.scheme!='http' or url.hostname not in {'127.0.0.1','localhost','::1'} or url.username or url.password or url.path not in {'','/'} or url.query or url.fragment:parser.error('Use an HTTP loopback API origin')
    cases=json.loads(args.cases.read_text(encoding='utf-8'));rng=random.Random(args.seed)
    seen={}
    for case in cases:
        if case['id'] in seen:parser.error('Duplicate case IDs')
        seen[case['id']]=case
        if not case.get('family') or not case.get('split'):parser.error('Each case needs a family and split')
    import sys
    sys.path.insert(0,str(ROOT/'backend'))
    from app.research.evaluation import check_family_separation
    check_family_separation({split:[c for c in cases if c['split']==split] for split in {c['split'] for c in cases}})
    args.output.parent.mkdir(parents=True,exist_ok=True)
    manifest={'protocol':'gap-evaluation-v1','seed':args.seed,'repeats':args.repeats,'variants':args.variants,
              'dataset_sha256':hashlib.sha256(args.cases.read_bytes()).hexdigest(),'notice':'Pilot/specified splits only. Human annotations required for support, correctness and explainability claims.'}
    with httpx.Client(base_url=api.rstrip('/')+'/api/v1',trust_env=False,timeout=930,follow_redirects=False) as client,args.output.open('x',encoding='utf-8') as output:
        spec=client.get(api.rstrip('/')+'/openapi.json');spec.raise_for_status()
        if spec.json()['info']['title']!='Chanakya Local Backend':raise SystemExit('Wrong backend; no experiment was run')
        health=client.get('/health');health.raise_for_status()
        if not health.json().get('storage_ready'):raise SystemExit('Migrate the Chanakya database first')
        def post(path,payload=None,**kw):
            r=client.post(path,json=payload,**kw) if payload is not None else client.post(path,**kw)
            r.raise_for_status();return r.json()
        for case in cases:
            for repeat in range(args.repeats):
                order=args.variants.copy();rng.shuffle(order)
                # Equal evidence snapshot across RAG/council variants within the paired case/repeat.
                setup_started=time.perf_counter()
                try:
                    sid=post('/sessions',{'query':case['question'],'domain_key':'general','objective':case.get('objective')})['session_id'];path='/sessions/'+sid
                    post(path+'/documents?filename=pilot.txt&expected_session_revision=1',content=case['document'].encode(),headers={'Content-Type':'text/plain'})
                    h=post(path+'/hypotheses',{'expected_session_revision':1,'content':case.get('hypothesis',{'type':'factual','claim':case['claim'],'scope':'Synthetic pilot only.'})})
                    snap=post(path+'/evidence/retrieve',{'expected_session_revision':1,'query':case['question'],'mode':'lexical','limit':2})
                except Exception as error:
                    for variant in order:
                        record={'manifest':manifest,'case_id':case['id'],'family':case['family'],'split':case['split'],
                                'repeat':repeat,'variant':variant,'status':'failed','stage':'case_setup','error_type':type(error).__name__,
                                'elapsed_seconds':round(time.perf_counter()-setup_started,4),
                                'human_review':{'correct':None,'grounded':None,'handles_conflict':None,'notes':''}}
                        output.write(json.dumps(record,ensure_ascii=False)+'\n');output.flush()
                    continue
                for variant in order:
                    record={'manifest':manifest,'case_id':case['id'],'family':case['family'],'split':case['split'],'repeat':repeat,'variant':variant,
                            'session_id':sid,'human_review':{'correct':None,'grounded':None,'handles_conflict':None,'notes':''}}
                    started=time.perf_counter()
                    try:
                        if variant=='direct':result=post('/baseline',{'mode':'direct','question':case['question'],'sources':[]})
                        elif variant=='rag':result=post(path+'/answers',{'expected_session_revision':1,'snapshot_id':snap['snapshot_id'],'idempotency_key':str(uuid4())})
                        else:
                            payload={'expected_session_revision':1,'snapshot_id':snap['snapshot_id'],'hypothesis_id':h['hypothesis_id'],'idempotency_key':str(uuid4()),'allow_one_additional_retrieval':False}
                            if variant!='fixed':
                                payload['limits']={'calls':12,'tokens':24000,'seconds':480,'retrievals':0}
                                for name,field in [('without-support','support_assessment'),('without-independent-drafts','independent_drafts'),('without-stopping','adaptive_stopping'),('without-revision','justified_revision')]:
                                    if variant==name:payload[field]=False
                            result=post(path+('/council-runs' if variant=='fixed' else '/investigations'),payload)
                        record|={'status':'completed','output':result}
                    except Exception as error:
                        record|={'status':'failed','error_type':type(error).__name__}
                        if isinstance(error,httpx.HTTPStatusError):
                            record['http_status']=error.response.status_code
                            try:record['error']=error.response.json()
                            except ValueError:record['error']={'code':'non_json_error_response'}
                    record['elapsed_seconds']=round(time.perf_counter()-started,4)
                    output.write(json.dumps(record,ensure_ascii=False,allow_nan=False)+'\n');output.flush()
                    print(case['id'],repeat,variant,record['status'],record['elapsed_seconds'],flush=True)
    print('Saved real outputs. No accuracy claim is produced until labelled review.')
if __name__=='__main__':main()
