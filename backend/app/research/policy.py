"""Versioned, deterministic controls. No fabricated source trust or confidence."""
import hashlib
import re
import time
from app.core.errors import BackendError

PROFILES = {
 'literature': ('Grantha', 'Check editions, attribution, textual context and competing interpretations.'),
 'law': ('Nyaya', 'Check jurisdiction, dates, primary authority, exceptions and conflicting authority.'),
 'medical': ('Arogya', 'Check population, study design, limitations and harms; require qualified human review.'),
 'finance': ('Artha', 'Check reporting period, units, assumptions, downside and financial source authority.'),
 'insurance': ('Nivesh', 'Check policy exclusions, eligibility, horizon, risk and suitability assumptions.'),
 'logistics': ('Gati', 'Check capacity, lead time, bottlenecks, operational constraints and trade-offs.'),
 'general': ('General', 'Check scope, primary evidence, exceptions and competing explanations.'),
}
ALIASES = {'grantha':'literature','nyaya':'law','arogya':'medical','healthcare':'medical','artha':'finance',
           'banking':'finance','nivesh':'insurance','investments':'insurance','gati':'logistics'}
QUESTIONS = {
 'factual':['What direct evidence supports the exact proposition?', 'Which exceptions or opposing records limit it?'],
 'causal':['What mechanism and temporal order are proposed?', 'Which confounders and alternative causes remain?'],
 'comparative':['What evidence is comparable for each alternative?', 'Which criteria and trade-offs determine preference?'],
 'predictive':['What outcome and horizon define the prediction?', 'Which observations justify generalisation and uncertainty?'],
 'diagnostic':['Which observations discriminate competing explanations?', 'What base rates and alternative states are missing?'],
 'normative':['Which affected parties and values determine the choice?', 'Which legitimate value conflicts remain?'],
}
RUBRICS = {
 'factual':['direct support','scope and exceptions'], 'causal':['temporal order','mechanism','confounders and identification'],
 'comparative':['comparable alternatives','criteria','trade-offs'], 'predictive':['outcome and horizon','data relevance','calibration limitations'],
 'diagnostic':['competing states','discriminating observations','base rates'], 'normative':['affected parties','values','legitimate conflicts'],
}

def profiles(brief):
    keys = [brief['domain_key'], *brief.get('selected_domains', [])]
    selected = []
    for key in keys:
        key = ALIASES.get(key, key)
        p = PROFILES.get(key, PROFILES['general'])
        if p not in selected: selected.append(p)
    return [{'name':n,'method':m,'expertise_verified':False} for n,m in selected]

def plan(context):
    h = context['hypothesis']; content = h['content']; brief = context['brief']
    questions = [q+' Claim: '+content['claim']+' Scope: '+content['scope'] for q in QUESTIONS[content['type']]]
    tasks = [{'task_id':f'T{i+1}','hypothesis_version_id':h['version_id'],
              'subquestion':q,'evidence_requirement':q,'depends_on':[], 'assigned_role':'specialist'}
             for i,q in enumerate(questions)]
    tasks.extend([
        {'task_id':'T3','hypothesis_version_id':h['version_id'],'subquestion':'Challenge initial analyses and resolve scope differences.', 'depends_on':['T1','T2'],'assigned_role':'refuter'},
        {'task_id':'T4','hypothesis_version_id':h['version_id'],'subquestion':'Evaluate evidence gaps, objections and criteria.', 'depends_on':['T3'],'assigned_role':'jury'}])
    return {'version':'investigation-plan-v1','hypothesis_version_id':h['version_id'], 'tasks':tasks,
            'objective':brief.get('objective'),'constraints':brief.get('constraints',[]),
            'success_criteria':brief.get('success_criteria',[]),'assumptions':content.get('assumptions',[]),
            'clarification_questions':(['What is the objective and how will success be judged?']
                if content['type'] in {'comparative','normative'} and not brief.get('objective') and not brief.get('success_criteria') else []),
            'profiles':profiles(brief), 'rubric':RUBRICS[content['type']],
            'notice':'A server-authored task plan, not generated evidence or proof of task completion.'}

def source_groups(sources):
    normalized = {a:re.sub(r'\s+',' ',p['excerpt']).strip().casefold() for a,p in sources.items()}
    result=[]
    for a,p in sources.items():
        same=[b for b,q in sources.items() if a!=b and
              (p['document_sha256']==q['document_sha256'] or normalized[a]==normalized[b])]
        words=set(re.findall(r'\w+',normalized[a]))
        near=[]
        for b,other in normalized.items():
            if b==a or b in same: continue
            w=set(re.findall(r'\w+',other))
            if words|w and len(words&w)/len(words|w)>=.85: near.append(b)
        result.append({'alias':a,'content_hash':hashlib.sha256(normalized[a].encode()).hexdigest(),
                       'same_file_or_text':same,'near_duplicate_candidates':near,
                       'authority':'unknown','date':None,'jurisdiction':None,'independence':'not_established'})
    return result

class Budget:
    def __init__(self, limits):
        self.limits=limits;self.started=time.monotonic();self.calls=0;self.tokens=0;self.retrievals=0
        self.actual_input=0;self.actual_output=0;self.telemetry_complete=True;self.records=[];self.pending=0
    def reserve(self, prompt_bytes, output_tokens):
        reserve=prompt_bytes+output_tokens+256
        if self.calls>=self.limits.calls: raise BackendError('call_budget_exhausted','Model call budget exhausted.',409)
        if self.tokens+reserve>self.limits.tokens: raise BackendError('token_budget_exhausted','Conservative token reservation exceeds the run budget.',409)
        if time.monotonic()-self.started>=self.limits.seconds: raise BackendError('time_budget_exhausted','Investigation time budget exhausted.',409)
        self.calls+=1;self.tokens+=reserve;self.pending+=1
        return reserve
    def settle(self, reserved, data):
        self.pending-=1
        a,b=data.get('prompt_eval_count'),data.get('eval_count')
        known=type(a) is int and type(b) is int and a>=0 and b>=0
        self.records.append({'call':self.calls,'input_tokens':a if known else None,'output_tokens':b if known else None,'reserved_tokens':reserved})
        if known:
            self.actual_input+=a;self.actual_output+=b;self.tokens+=a+b-reserved
        else:self.telemetry_complete=False
    def retrieval(self):
        if self.retrievals>=self.limits.retrievals: raise BackendError('retrieval_budget_exhausted','Retrieval budget exhausted.',409)
        self.retrievals+=1
    def summary(self):
        return {'limits':self.limits.model_dump(),'calls':self.calls,'accounted_tokens':self.tokens,
                'input_tokens':self.actual_input if self.telemetry_complete and not self.pending else None,
                'output_tokens':self.actual_output if self.telemetry_complete and not self.pending else None,
                'telemetry_complete':self.telemetry_complete and not self.pending,'retrievals':self.retrievals,
                'elapsed_seconds':round(time.monotonic()-self.started,4),'attempts':self.records,
                'reservation_method':'UTF-8 byte ceiling plus configured output and template allowance; failed/unknown calls retain reservations.'}

def stopping(assessments, turns, new_evidence=None):
    relations={a['relation'] for a in assessments}
    positions={t['output']['position'] for t in turns if t['role'] in {'evidence_specialist','domain_specialist'}}
    if {'supports','contradicts'}<=relations or {'supports','contradicts'}<=positions:
        return 'challenge', 'Conflicting evidence assessments or initial positions require challenge.'
    if relations and relations<={'insufficient','irrelevant'}:
        return 'retrieve', 'Available passages do not establish support; search for missing evidence.'
    if new_evidence is False:return 'stop', 'Additional retrieval produced no new passage; evidence-gain heuristic stopped repetition.'
    if len(positions)==1 and 'uncertain' not in positions and relations in ({'supports'},{'contradicts'}):
        return 'evaluate','Initial positions align with model-assessed evidence; skip redundant debate, not human review.'
    return 'challenge','Uncertainty or missing assessment requires explicit challenge.'
