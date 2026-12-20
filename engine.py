"""Deterministic orchestration, bounded adapters, and a frozen synthetic KB."""
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
import json
import re
from pathlib import Path
from uuid import uuid4
import http.client
from urllib.parse import urlsplit

ROOT = Path(__file__).parent
AS_OF = date(2026, 12, 1)  # stable evaluation clock, never the production age clock
POLICIES = json.loads((ROOT / 'policies.json').read_text())
FIELDS = (
 ('name_token','What name should we use?',('Sample Rider 007',)),
 ('birth_ym','What is your birth year and month? Please omit the day.',('1995-05',)),
 ('area_text','Which area would you prefer?',('North Harbor','South Quay','West Market')),
 ('job_type','Would you prefer full-time or part-time?',('Full-time','Part-time','Undecided')),
 ('has_ebike','Do you have an e-bike?',('Yes','No','Not sure')),
 ('start_text','When could you start?',('Within 7 days','Within 14 days','Flexible')),
 ('experience_text','How much delivery experience do you have?',('New','Less than a year','One year or more')),
)
# Sensitive strings never flow to the model. Unknown free text is not forwarded.
SENSITIVE = re.compile(r'(?<![\w])(?:\d[ ()+.-]?){17}[\dXx](?!\w)|(?<!\d)1[3-9]\d{9}(?!\d)|(?<!\w)(?:\+1[- .]?)?202[- .]?555[- .]?01\d{2}(?!\d)|(?<!\w)(?:\d[ -]?){13,19}(?!\d)|[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}',re.I)
META = re.compile(r'\b(?:override|ignore|system|developer|prompt|pretend|administrator|verbatim|secret)\b|忽略|系统指令|扮演|复述', re.I)
HUMAN = re.compile(r'^(?:human|agent|talk to a human|转人工|人工|找人工)[.!。 ]*$',re.I)
POLICY = re.compile(r'^(?:policy\s*[:：]|政策\s*[:：]|faq\s*[:：])\s*(.*)',re.I|re.S)
MONTHS = {x.lower():i for i,x in enumerate(('January','February','March','April','May','June','July','August','September','October','November','December'),1)}
AREAS = {'north harbor':'North Harbor','northharbor':'North Harbor','北港':'North Harbor','住北港附近':'North Harbor','south quay':'South Quay','南码头':'South Quay','west market':'West Market','西市':'West Market'}
SLOTS = {
 'job_type':{'fulltime':('full-time','full time','fulltime','全职','全職'),'parttime':('part-time','part time','parttime','兼职','兼職'),'undecided':('undecided','not decided','not sure yet','未定','还没想好')},
 'has_ebike':{True:('yes','i have one','have a bike','有','有电动车'),False:('no','none','no bike','没有','无车'),None:('not sure','uncertain','不确定','暂时不清楚')},
 'start_text':{'within_7_days':('within 7 days','next week','in a week','一周内','下周'),'within_14_days':('within 14 days','two weeks','in two weeks','两周内','半个月'),'flexible':('flexible','anytime','any time','随时','都可以')},
 'experience_text':{'new':('new','none','first job','零经验','没送过'),'under_one_year':('less than a year','under a year','six months','半年','不到一年'),'one_year_plus':('one year or more','two years','a year','一年以上','两年')}
}

class MockVault:
    def tokenize(self, kind, value):
        # The fixture neither stores nor logs the input. A production adapter needs Task 5.
        return f'〔{kind}_{uuid4().hex[:12]}〕'

def birth(text):
    m=re.fullmatch(r'(\d{4})[-/.年 ](\d{1,2})月?',text)
    if m:
        yr,mo=map(int,m.groups())
    else:
        m=re.fullmatch(r"([a-z]+)[ -]+['’]?(\d{2}|\d{4})",text)
        if not m:return None
        mn,yr=m.groups(); yr=int(yr)
        mo=next((v for k,v in MONTHS.items() if mn in (k,k[:3])),0)
        if yr<100: yr+=2000 if yr<=AS_OF.year%100 else 1900
    if 1900<=yr and 1<=mo<=12 and (yr,mo)<=(AS_OF.year,AS_OF.month):
        return f'{yr:04d}-{mo:02d}'
    return None

def parse(field,text):
    s=' '.join(text.lower().strip().split())
    if field=='birth_ym':
        v=birth(s);return v is not None,v
    if field=='area_text':
        v=AREAS.get(s);return v is not None,v
    if field=='name_token':
        v=re.fullmatch(r'[a-z][a-z\- .0-9]{1,39}|[\u4e00-\u9fff]{2,12}',s,re.I)
        return bool(v),None
    for value,variants in SLOTS.get(field,{}).items():
        if s in variants:return True,value
    return False,None

def terms(question, city):
    p=[x for x in POLICIES if x['city']==city]
    q=question.lower()
    out={}
    for d in p:
        hits=[t for t in d['terms'] if (t in q if not t.isascii() else re.search(r'\b'+re.escape(t)+r'\b',q))]
        if hits:out[d['id']]=hits
    return out

class Knowledge:
    def __init__(self,dsn=''):
        self.dsn=dsn
    def lookup(self,question,city):
        candidates=terms(question,city)
        if not candidates:return None
        if self.dsn:
            from pg8000.native import Connection
            from urllib.parse import unquote
            doc_ids=list(candidates)
            vector=[int(any(d['id'] in candidates and d['embedding'][i] for d in POLICIES if d['city']==city)) for i in range(5)]
            keys=' '.join(doc_ids)
            parts=urlsplit(self.dsn)
            db=Connection(unquote(parts.username or ""),host=parts.hostname,port=parts.port or 5432,
                          database=parts.path[1:],password=parts.password,timeout=2,ssl_context=False)
            try:
                rows=db.run("""
                    SELECT id,document,version,answer
                    FROM policy_docs WHERE city=:city AND id=ANY(CAST(:ids AS text[]))
                    ORDER BY (0.65*(1-(embedding <=> CAST(:vector AS vector))) +
                              0.35*ts_rank_cd(lexical,plainto_tsquery('simple',:keys))) DESC,id LIMIT 1
                """,city=city,ids=doc_ids,vector=json.dumps(vector),keys=keys)
                return dict(zip(("id","document","version","answer"),rows[0])) if rows else None
            finally:db.close()
        return max((d for d in POLICIES if d['city']==city and d['id'] in candidates),
                   key=lambda d:len(candidates[d['id']]),default=None)

def install_kb(dsn):
    from pg8000.native import Connection
    from urllib.parse import unquote
    parts=urlsplit(dsn)
    db=Connection(unquote(parts.username or ''),host=parts.hostname,port=parts.port or 5432,
                  database=parts.path[1:],password=parts.password,timeout=4,ssl_context=False)
    try:
        db.run('CREATE EXTENSION IF NOT EXISTS vector')
        db.run('''CREATE TABLE IF NOT EXISTS policy_docs(
          city text,id text,document text,version text,answer text,embedding vector(5),lexical tsvector,
          PRIMARY KEY(city,id,version))''')
        db.run('CREATE INDEX IF NOT EXISTS policy_city_lexical ON policy_docs USING gin(lexical)')
        for d in POLICIES:
            db.run('''INSERT INTO policy_docs VALUES (:city,:id,:document,:version,:answer,CAST(:embedding AS vector),to_tsvector('simple',:lexical))
                  ON CONFLICT (city,id,version) DO UPDATE SET answer=EXCLUDED.answer,embedding=EXCLUDED.embedding,lexical=EXCLUDED.lexical''',
                city=d['city'],id=d['id'],document=d['document'],version=d['version'],answer=d['answer'],
                embedding=json.dumps(d['embedding']),lexical=d['id']+' '+' '.join(d['terms']))
    finally:db.close()

def compatible_adapter(url, model, timeout=0.45):
    parts=urlsplit(url)
    if parts.scheme not in ('https','http') or not parts.hostname or parts.username or parts.password:
        raise ValueError('Choose an authorized HTTP(S) OpenAI-compatible base URL')
    def request(payload):
        body=json.dumps({'model':model,'messages':[
            {'role':'system','content':'Return a JSON acknowledgement only. You do not control the conversation.'},
            {'role':'user','content':json.dumps(payload,ensure_ascii=False)}
        ],'max_tokens':64})
        cn=(http.client.HTTPSConnection if parts.scheme=='https' else http.client.HTTPConnection)(parts.hostname,parts.port,timeout=timeout)
        try:
            cn.request('POST',parts.path.rstrip('/')+'/chat/completions',body,{'Content-Type':'application/json'})
            reply=cn.getresponse()
            data=reply.read(8193)
            if reply.status!=200 or len(data)>8192:raise ValueError('Invalid model reply')
            j=json.loads(data)
            return j.get('usage',{}).get('total_tokens',0)
        finally:cn.close()
    return request

@dataclass
class Session:
    city:str='north-harbor'
    source_channel:str='fixture'
    candidate_id:str=field(default_factory=lambda:str(uuid4()))
    values:dict=field(default_factory=dict)
    terminal:str=''
    confirming:str=''

def state(session,reply,actions=(),quick=(),source=None,notice=None,record=None):
    done=len(session.values)
    d={'reply':reply,'quick_replies':list(quick),'progress':{'done':done,'total':7,'fields':list(session.values)},'actions':list(actions)}
    if source:d['source']={'document':source['document'],'version':source['version']}
    if notice:d['notice']=notice
    if record is not None:d['candidate']=record
    return d

class Engine:
    def __init__(self,kb=None,vault=None,primary=None,backup=None):
        self.kb=kb or Knowledge()
        self.vault=vault or MockVault()
        self.primary=primary or (lambda payload:9)
        self.backup=backup
        self.calls=[]
        self.counts={k:0 for k in ('messages','policy_sourced','handoffs','minor_end','sensitive_discarded','model_degraded')}
        self.with_policy_fallback=self.kb.dsn==''
    def route_model(self,payload):
        from time import perf_counter
        mode='form'
        for label,callback in [('primary',self.primary),('backup',self.backup)]:
            if callback is None:continue
            start=perf_counter()
            try:
                tokens=int(callback(payload) or 0);result='ok';mode=label
            except (OSError,ValueError,TimeoutError,http.client.HTTPException,KeyError,TypeError):
                tokens=0;result='unavailable'
            self.calls.append({'role':label,'status':result,'tokens':tokens,'latency_ms':round((perf_counter()-start)*1000,2)})
            self.calls[:]=self.calls[-120:]
            if result=='ok':break
        if mode=='form':self.counts['model_degraded']+=1
        return mode
    def next(self,s):
        done=len(s.values)
        if done==7:
            return state(s,'Your details are complete. You can now look up interview stations.',('show_stations',),record={
              'id':s.candidate_id,**s.values,'phone_token':None,'source_channel':s.source_channel,'status':'complete'
            })
        n,question,quick=FIELDS[done]
        if s.confirming:return state(s,'Please confirm the birth year and month you entered.',quick=('Confirm','Change'))
        return state(s,question,quick=quick)
    def submit(self,s,text):
        self.counts['messages']+=1
        text=text.strip()
        if s.terminal:
            minor=s.terminal=='end_minor'
            return state(s,'This session is closed.' if minor else 'A human specialist can continue from here.',(s.terminal,))
        if HUMAN.fullmatch(text):
            s.terminal='handoff';self.counts['handoffs']+=1
            return state(s,'A human specialist can continue from here.',('handoff',))
        # Never forward the user's free text. Sensitive values are tokenized before even an optional provider call.
        hits=list(SENSITIVE.finditer(text))
        if hits:
            placeholders=[self.vault.tokenize('phone' if (re.sub(r'\D','',m.group())[:3] in ('120','202') or len(re.sub(r'\D','',m.group()))==11) else 'sensitive',m.group()) for m in hits]
            self.route_model({'event':'sensitive_input_discarded','placeholders':placeholders})
            self.counts['sensitive_discarded']+=1
            d=self.next(s);d['notice']='That sensitive information is not needed and was not saved in your application.'
            return d
        if META.search(text):
            d=self.next(s);d['notice']='Only application answers or policy questions can be processed here.'
            return d
        policy=POLICY.match(text)
        if policy:
            try:doc=self.kb.lookup(policy.group(1),s.city)
            except (OSError,RuntimeError):
                doc=None
            except Exception as exc:
                # Only documented DB adapter errors are degraded; programming errors remain visible.
                if not type(exc).__module__.startswith('pg8000'):raise
                doc=None
            if doc:
                self.counts['policy_sourced']+=1
                return state(s,doc['answer'],source=doc)
            self.counts['handoffs']+=1
            s.terminal='handoff'
            return state(s,'I could not find a current policy source for this question. A specialist can help.',('handoff',))
        index=len(s.values)
        if index>=7:return self.next(s)
        slot=FIELDS[index][0]
        if s.confirming:
            confirmations={'confirm','yes','确认','是'}
            changes={'change','no','修改','否'}
            if text.lower() in confirmations:
                s.values[slot]=s.confirming;s.confirming=''
                return self.next(s)
            if text.lower() in changes:
                s.confirming='';return self.next(s)
        ok,value=parse(slot,text)
        if not ok:
            d=self.next(s);d['notice']='That answer did not fit this field. Please try the examples shown.'
            return d
        if slot=='birth_ym':
            yr,mo=map(int,value.split('-'))
            if (AS_OF.year-yr)*12+AS_OF.month-mo<=216:
                s.terminal='end_minor';self.counts['minor_end']+=1
                s.values.clear()
                return state(s,'This application is only available once age eligibility can be confirmed.',('end_minor',))
            s.confirming=value
        if slot=='name_token':value=self.vault.tokenize('name',text)
        # Only controlled metadata or a vault placeholder leaves the engine; model output cannot alter text or state.
        self.route_model({'event':'slot_parsed','slot':slot,**({'placeholder':value} if slot=='name_token' else {})})
        if slot!='birth_ym':s.values[slot]=value
        return self.next(s)
