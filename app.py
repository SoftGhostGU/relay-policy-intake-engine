"""Synthetic FastAPI session service. Binds to loopback in Compose."""
from contextlib import asynccontextmanager
from datetime import datetime,timezone
from os import getenv
from secrets import token_urlsafe,compare_digest
from time import monotonic
from uuid import uuid4
from typing import Annotated, Any
from fastapi import FastAPI, Header
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from engine import Engine, Knowledge, Session, compatible_adapter, install_kb

DSN=getenv('POLICY_DSN','')
PRIMARY=getenv('LOCAL_PRIMARY_BASE_URL','')
BACKUP=getenv('LOCAL_BACKUP_BASE_URL','')
ALLOW_REMOTE=getenv('ALLOW_AUTHORIZED_MODEL_ENDPOINTS','0')=='1'
if (PRIMARY or BACKUP) and not ALLOW_REMOTE:
    raise RuntimeError('Provider endpoints are disabled by default. Explicitly approve and configure your own endpoint before integration.')
engine=Engine(Knowledge(DSN),
  primary=compatible_adapter(PRIMARY,getenv('PRIMARY_MODEL','local-primary')) if PRIMARY else None,
  backup=compatible_adapter(BACKUP,getenv('BACKUP_MODEL','local-backup')) if BACKUP else None)
sessions={}
stations=[
 {'id':'north-demo','name':'North Harbor Demo Station','lat':31.2,'lng':121.4,'open_quota':3,'distance_km':1.4,'slots':['2027-01-07T10:00:00+08:00','2027-01-07T14:00:00+08:00']},
 {'id':'south-demo','name':'South Quay Demo Station','lat':31.1,'lng':121.6,'open_quota':2,'distance_km':3.1,'slots':['2027-01-07T11:00:00+08:00']}]
@asynccontextmanager
async def lifespan(_):
    if DSN:install_kb(DSN)
    yield
app=FastAPI(title='Relay Dialogue Engine · Synthetic Task 1 Sample',version='0.1.0',lifespan=lifespan)

class Input(BaseModel):
    source_channel:Annotated[str,Field(min_length=1,max_length=40,pattern=r'^[a-zA-Z0-9_-]+$')]='fixture'
    city:Annotated[str,Field(max_length=30)]='north-harbor'
class Created(BaseModel):
    session_id:str
    session_token:str
class Message(BaseModel):
    text:Annotated[str,Field(min_length=1,max_length=500)]
class Progress(BaseModel):
    done:int
    total:int
    fields:list[str]
class Reply(BaseModel):
    reply:str
    quick_replies:list[str]
    progress:Progress
    actions:list[str]
    source:dict[str,str]|None=None
    notice:str|None=None
    candidate:dict[str,Any]|None=None
class Error(BaseModel):
    code:str
    message:str
def problem(status,code,message):
    return JSONResponse({'code':code,'message':message},status_code=status)
@app.exception_handler(RequestValidationError)
async def errors(request, exc):
    return problem(422,'invalid_request','Check the documented request format.')
def authorized(sid,authorization):
    record=sessions.get(sid)
    if not record or monotonic()-record[2]>1800:return None
    return record[0] if compare_digest(authorization,'Bearer '+record[1]) else None
@app.get('/health')
def health():
    return {'status':'ok','policy_backend':'pgvector_fts' if DSN else 'fixture','model':'deterministic_local' if not PRIMARY else 'configured'}
@app.post('/api/v1/agent/sessions',status_code=201,response_model=Created,responses={422:{'model':Error}})
def create(x:Input):
    if x.city not in ('north-harbor','south-quay'):return problem(422,'unknown_city','Use a configured fixture city.')
    now=monotonic()
    for k in [k for k,v in sessions.items() if now-v[2]>1800]:sessions.pop(k,None)
    if len(sessions)>=1024:return problem(503,'sample_limit','The synthetic service is at capacity.')
    sid=str(uuid4()); token=token_urlsafe(32)
    sessions[sid]=Session(city=x.city,source_channel=x.source_channel),token,now
    return {'session_id':sid,'session_token':token}
@app.post('/api/v1/agent/sessions/{sid}/messages',response_model=Reply,response_model_exclude_none=True,responses={401:{'model':Error},422:{'model':Error}})
def reply(sid:str,x:Message,authorization:str=Header(default='',max_length=100)):
    s=authorized(sid,authorization)
    if s is None:return problem(401,'invalid_session','A valid applicant session token is required.')
    return engine.submit(s,x.text)
@app.get('/api/v1/agent/sessions/{sid}/stations',responses={401:{'model':Error}})
def lookup(sid:str,authorization:str=Header(default='',max_length=100)):
    s=authorized(sid,authorization)
    if s is None:return problem(401,'invalid_session','A valid applicant session token is required.')
    if s.terminal or len(s.values)!=7:return problem(409,'application_incomplete','Complete registration before looking up a station.')
    return {'stations':stations,'fixture':True}
@app.get('/api/v1/demo/reports/daily')
def report():
    """Read-only anonymous synthetic counters, not the production employee JWT route."""
    return {'date_utc':datetime.now(timezone.utc).date().isoformat(),'synthetic':True,'policy_backend':'pgvector_fts' if DSN else 'fixture','counts':engine.counts,'last_model_calls':engine.calls[-8:]}
