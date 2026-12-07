"""Offline metrics only. Scores require labelled data, never agent agreement."""
import math
import random


def probability(value):
    if type(value) not in (int,float) or not math.isfinite(value) or not 0<=value<=1:
        raise ValueError('Probability must be finite and in [0,1]')
    return float(value)


def brier(pairs):
    if not pairs:raise ValueError('No labelled probability predictions')
    for p,y in pairs:
        probability(p)
        if type(y) is not int or y not in (0,1):raise ValueError('Binary truth labels required')
    return sum((p-y)**2 for p,y in pairs)/len(pairs)


def reliability(pairs,bins=5):
    if not 1<=bins<=20:raise ValueError('Invalid bin count')
    brier(pairs)
    groups=[[] for _ in range(bins)]
    for p,y in pairs:groups[min(int(p*bins),bins-1)].append((p,y))
    return [{'bin':i,'count':len(g),'mean_prediction':sum(p for p,y in g)/len(g) if g else None,
             'observed_frequency':sum(y for p,y in g)/len(g) if g else None} for i,g in enumerate(groups)]


def risk_coverage(records):
    """Only evaluated labels count. Abstention is separate from correctness."""
    if not records:return {'coverage':None,'selective_risk':None,'labelled':0}
    if any(type(r['correct']) is not bool or type(r['abstained']) is not bool for r in records):
        raise ValueError('Human correctness and abstention labels must be booleans')
    answered=[r for r in records if not r['abstained']]
    return {'coverage':len(answered)/len(records),'selective_risk':sum(not r['correct'] for r in answered)/len(answered) if answered else None,'labelled':len(records)}


def check_family_separation(datasets):
    owners={}
    for split,rows in datasets.items():
        for row in rows:
            family=row.get('family')
            if not family:raise ValueError('Every case requires a source/question family')
            if family in owners and owners[family]!=split:raise ValueError('Source/question family leaks across splits: '+family)
            owners[family]=split


def fit_calibration(rows):
    """Pool-adjacent-violators isotonic fit on calibration labels only.
    Application requires distinct test families and a justified probability target.
    This does not create probabilities from council agreement.
    """
    if not rows:raise ValueError('Calibration data required')
    brier([(r['probability'],r['label']) for r in rows])
    groups={}
    for r in rows:
        p=probability(r['probability']);total,count=groups.get(p,(0,0));groups[p]=(total+r['label'],count+1)
    blocks=[]
    for p,(total,count) in sorted(groups.items()):
        blocks.append({'low':p,'high':p,'total':total,'count':count})
        while len(blocks)>1 and blocks[-2]['total']/blocks[-2]['count']>blocks[-1]['total']/blocks[-1]['count']:
            b=blocks.pop();a=blocks.pop();blocks.append({'low':a['low'],'high':b['high'],'total':a['total']+b['total'],'count':a['count']+b['count']})
    return {'method':'isotonic-pav-v1','blocks':[{**b,'probability':b['total']/b['count']} for b in blocks],
            'sample_size':len(rows),'calibration_families':sorted({r['family'] for r in rows}),
            'notice':'Fitted on calibration data only; no held-out performance is implied.'}


def calibrated(model,p):
    p=probability(p)
    return min(model['blocks'],key=lambda b:0 if b['low']<=p<=b['high'] else min(abs(b['low']-p),abs(b['high']-p)))['probability']


def paired_interval(differences,seed=37,draws=2000):
    if len(differences)<2:raise ValueError('At least two paired cases required')
    if any(type(x) not in (int,float) or not math.isfinite(x) for x in differences):raise ValueError('Finite paired differences required')
    rng=random.Random(seed);n=len(differences)
    values=sorted(sum(rng.choice(differences) for _ in range(n))/n for _ in range(draws))
    return {'mean_difference':sum(differences)/n,'bootstrap_95_percentile':[values[int(.025*draws)],values[min(draws-1,int(.975*draws))]],'pairs':n,'seed':seed}
