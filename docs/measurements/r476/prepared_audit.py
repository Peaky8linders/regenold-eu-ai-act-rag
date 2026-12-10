"""Offline audit of the prepared answers on the released rows: text length and citations.

    python prepared_audit.py RELEASED_ROWS.json BENCH_REPO [KEY=VALUE ...]

Deterministic (provider ``cli``): prepared answers skip Stage-2, so the offline route is
what production serves, except for passes driven by the live classifier (see
``prepared_live.py``). Writes ``prepared_audit.json`` beside this file; the committed
``prepared_audit.before.json`` / ``.after.json`` are two such runs, the first with
``REGENOLD_PREPARED_COMPACT=0``-equivalent code (before R476).
"""
import ast
import json
import os
import sys

os.environ.update(REGENOLD_SKIP_DOTENV="1",P2P_GRAPH_RAG_PROVIDER="cli",OPENAI_API_BASE="http://127.0.0.1:1/v1",REGENOLD_EXTERNAL_EMBEDDINGS="0",P2P_REGENOLD_API_KEY="localtest",NEO4J_AUTO_SEED="0")
for kv in sys.argv[3:]:
    k,v=kv.split("=",1); os.environ[k]=v
from pathlib import Path

sys.path.insert(1,str(Path(sys.argv[2])/'src'))
from fastapi.testclient import TestClient
from ref_scoring import compute_ref_scores

from app.engines._graph_rag_impl import _is_curated_authoritative_intercept as cur
from app.engines.answer_need import ask_shape
from app.main import app
from app.routes import regenold as R

key={int(r['row']):r for r in json.load(open(sys.argv[1],encoding='utf-8'))}
seen={}
orig=R._seeded_verdict_name
def spy(rag_res):
    v=orig(rag_res); seen['v']=v; return v
R._seeded_verdict_name=spy
c=TestClient(app,headers={'X-Regenold-Api-Key':'localtest'})
out=[]
for i,r in sorted(key.items()):
    q=r['question']
    if not cur(q): continue
    seen.clear()
    resp=c.post('/api/v1/regenold/eu-ai-act/ask',json=[{'role':'user','content':q}]).json()
    crit=r['criteria'] if isinstance(r['criteria'],list) else ast.literal_eval(r['criteria'])
    exp=r['refs'] if isinstance(r['refs'],list) else ast.literal_eval(r['refs'])
    expl=[e.strip().lower() for e in exp if e.strip()]
    refs=resp['references']
    rec={'row':i,'verdict':seen.get('v'),'shape':ask_shape(q),'words':len(resp['answer'].split()),'ref_words':len(r['answer'].split()),'k':len(crit),'refs':refs,'expected':exp,'answer':resp['answer'],'question':q,'criteria':crit,'reference':r['answer']}
    if expl:
        s=compute_ref_scores(refs,expl); rec.update(loose=100*s['loose_found_pct'],strict=100*s['strict_found_pct'],rconc=100/(1+s['strict_extra_pct']))
    rec['aconc']=100/max(1,rec['words']/rec['ref_words'])
    out.append(rec)
json.dump(out,open(Path(__file__).with_name('prepared_audit.json'),'w',encoding='utf-8'),indent=1,ensure_ascii=False)
import statistics as st

print(len(out),'prepared rows of',len(key))
print('row verdict                          shape      words/ref aconc | refs -> expected | strict rconc')
for x in out:
    print(f"{x['row']:3d} {str(x['verdict'])[:32]:32s} {x['shape'][0][:1]}{x['shape'][1]} {x['words']:4d}/{x['ref_words']:<4d} {x['aconc']:5.0f} | {x['refs']} -> {x['expected']} | {x.get('strict','-')} {x.get('rconc','-')}")
sc=[x for x in out if 'strict' in x]
print('answer conciseness mean %.1f; scored refs n=%d: loose %.1f strict %.1f ref-conciseness %.1f'%(st.mean(x['aconc'] for x in out),len(sc),st.mean(x['loose'] for x in sc),st.mean(x['strict'] for x in sc),st.mean(x['rconc'] for x in sc)))
