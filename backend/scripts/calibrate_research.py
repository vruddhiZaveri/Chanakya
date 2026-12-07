"""Fit only justified binary predictions on family-separated labelled data."""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.research.evaluation import fit_calibration,calibrated,check_family_separation,brier,reliability

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--data',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    if args.output.exists():p.error('Output exists')
    data=json.loads(args.data.read_text());check_family_separation(data)
    if not data.get('calibration') or not data.get('test'):p.error('Distinct calibration and test sets required')
    model=fit_calibration(data['calibration']);test=data['test']
    before=[(r['probability'],r['label']) for r in test];after=[(calibrated(model,r['probability']),r['label']) for r in test]
    result={'model':model,'test_size':len(test),'before_brier':brier(before),'after_brier':brier(after),'test_reliability':reliability(after),
            'notice':'Offline binary-target experiment only. No automatic council confidence is enabled. Report target meaning, sample size, family splits and failures.'}
    args.output.write_text(json.dumps(result,indent=2),encoding='utf-8')
if __name__=='__main__':main()
