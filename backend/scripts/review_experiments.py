"""Prepare anonymised human review forms or summarise completed review labels."""
import argparse,json,random,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.research.evaluation import risk_coverage

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=['prepare','score']);p.add_argument('--input',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--seed',type=int,default=37)
    a=p.parse_args()
    if a.output.exists():p.error('Output exists')
    if a.action=='prepare':
        records=[json.loads(s) for s in a.input.read_text().splitlines() if s.strip()]
        random.Random(a.seed).shuffle(records);forms=[];key=[]
        for i,r in enumerate(records,1):
            identity=f'R{i:05}';o=r.get('output',{});result=o.get('result',{}) or {};response=o.get('response',o)
            text=result.get('final_brief',{}).get('recommendation') or response.get('assessment',{}).get('answer','No completed output.')
            assessment=response.get('assessment',{})
            abstained=result.get('uncertainty',{}).get('abstained',assessment.get('insufficient_evidence'))
            if abstained is None and result:abstained=result.get('final_brief',{}).get('position')=='uncertain'
            forms.append({'review_id':identity,'case_id':r['case_id'],'answer':text,'execution_status':r['status'],
                          'correct':None,'grounded':None,'handles_conflict':None,'abstained':abstained,'notes':''})
            key.append({'review_id':identity,'variant':r['variant'],'case_id':r['case_id'],'repeat':r['repeat'],'family':r['family'],'status':r['status'],'elapsed_seconds':r['elapsed_seconds']})
        keypath=a.output.with_suffix('.key.json')
        if keypath.exists():p.error('Review key exists')
        a.output.write_text(json.dumps(forms,indent=2),encoding='utf-8');keypath.write_text(json.dumps(key,indent=2),encoding='utf-8')
        print('Review form saved. Keep the key hidden from reviewers; supply case/source materials separately.')
    else:
        forms=json.loads(a.input.read_text());keypath=a.input.with_suffix('.key.json');key=json.loads(keypath.read_text());by_id={r['review_id']:r for r in key};groups={}
        if len({r['review_id'] for r in forms})!=len(forms):p.error('Duplicate review IDs')
        for r in forms:
            if r['review_id'] not in by_id:p.error('Unknown review ID')
            groups.setdefault(by_id[r['review_id']]['variant'],[]).append((r,by_id[r['review_id']]))
        result={}
        for variant,rows in groups.items():
            labelled=[r for r,k in rows if k['status']=='completed' and type(r.get('correct')) is bool and type(r.get('abstained')) is bool]
            result[variant]={'attempts':len(rows),'execution_failures':sum(k['status']!='completed' for r,k in rows),
                'reviewed_completed':len(labelled),'pending_review':sum(k['status']=='completed' for r,k in rows)-len(labelled),
                'risk_coverage':risk_coverage(labelled),
                'mean_elapsed_seconds':sum(k['elapsed_seconds'] for r,k in rows)/len(rows)}
        a.output.write_text(json.dumps({'variants':result,'notice':'Descriptive human-labelled summaries only. Repeated cases/families are not independent samples; paired family-level analysis is required for research conclusions.'},indent=2),encoding='utf-8')
if __name__=='__main__':main()
