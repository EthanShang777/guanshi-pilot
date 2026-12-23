"""Build a reproducible candidate batch and import only independently verified facts."""
import argparse
import base64
from datetime import date
import json
from pathlib import Path
import re
import subprocess
import zlib

from site_decision import batch,company_home,accepted,BASES,additional_proof
from site_probe import decode,identity
from site_rank import rank,sources
from website_index import allowed,host,home,keyhash,read,today

def write(p,values):
    p.write_text(json.dumps(values,ensure_ascii=False,sort_keys=True,indent=1)+'\n')

def prepare(root):
    names=read(root/'names.json')
    if not 0<len(names)<=500:
        raise ValueError('Choose 1 to 500 public companies')
    streams=list(sources(root/'local'))
    available=set().union(*(set(c) for t,c in streams))
    if not available==names.keys():
        raise ValueError('Search batch must cover every selected company ID')
    results=rank(names,streams)
    sites={k:[a['host'] for a in rows[:3] if a['score']>=6] for k,rows in results.items()}
    write(root/'rank.json',results)
    write(root/'hosts.json',sites)
    data={k:[v['name'],v['legal'],sites[k]] for k,v in names.items()}
    packed=base64.b64encode(zlib.compress(json.dumps(data,ensure_ascii=False).encode(),9)).decode()
    if len(packed)>64000 or decode(packed)!=data:
        raise ValueError('Split the input into smaller batches')
    print('Company count',len(names),'search responses',len(available),
          'shortlists',sum(bool(v) for v in sites.values()),'origins',sum(map(len,sites.values())))
    return packed

def dispatch(root):
    packed=prepare(root)
    payload=json.dumps(dict(mode='check',batch=packed)).encode()
    subprocess.run(['gh','workflow','run','website-probe.yml','--ref','main','--json'],input=payload,check=True)

def compile_batch(root,run):
    if not re.fullmatch('[0-9]{8,15}',run):raise ValueError('Require a public run ID')
    names=read(root/'names.json')
    rank_rows=read(root/'rank.json')
    probes=read(root/'probe.json')
    sites=read(root/'hosts.json')
    if not names.keys()==sites.keys()==rank_rows.keys()==probes.keys():
        raise ValueError('Incomplete verification')
    for k,r in probes.items():
        if r is None or set(r)!=set(sites[k]):
            raise ValueError('Verification not completed '+k)
    predictions=batch(rank_rows,probes)
    write(root/'predictions.json',predictions)
    facts={}
    for k,x in predictions.items():
        hit=accepted(x)
        if not hit:
            continue
        proof=hit['proof']
        h=host(proof['url'])
        if not h or h.removeprefix('www.')!=hit['host'].removeprefix('www.'):
            raise ValueError('Inconsistent origin')
        if not company_home(h):
            continue
        if not re.fullmatch('[a-f0-9]{64}',proof['hash']):
            raise ValueError('Missing page digest')
        facts[k]=dict(identity=keyhash(identity([names[k]['name'],names[k]['legal']])),
                      method='search_batch',basis=hit['basis'],name=names[k]['name'],url=home(proof['url']),source=proof['url'],
                      checked=today().isoformat(),digest=proof['hash'],**additional_proof(hit))
    checked=today().isoformat()
    attempted={k:keyhash(identity([names[k]['name'],names[k]['legal']])) for k in names}
    data=dict(run=run,checked=len(probes),asOf=checked,lookups=attempted,facts=facts)
    write(root/'accepted.json',data)
    print('Strict, non-conflicting issuer pages',len(facts))
    return data

def import_batches(records,known,folder,checks=None):
    # Append-only. No inferred hosts, search snippets or changes to existing links.
    added=0
    for path in sorted(folder.glob('*.json')):
        data=read(path)
        if not re.fullmatch('[0-9]{8,15}',path.stem) or path.stem!=data['run'] or len(data['facts'])>data['checked']:
            raise ValueError('Invalid batch receipt')
        if len(data['lookups'])!=data['checked'] or date.fromisoformat(data['asOf'])>today():
            raise ValueError('Invalid count or date')
        if checks is not None:
            for k,h in data['lookups'].items():
                if k in records and k not in known and allowed(records[k]) and keyhash(records[k])==h:
                    if k not in checks or checks[k][0]<data['asOf']:
                        checks[k]=[data['asOf'],h,'confirmed' if k in data['facts'] else 'unconfirmed']
        for k,item in data['facts'].items():
            if data['lookups'].get(k)!=item['identity']:
                raise ValueError('Lookup not bound to verified company')
            if (item.get('basis','legal_owner') not in BASES or
                item.get('method')!='search_batch' or not company_home(host(item.get('url',''))) or
                home(item['source'])!=item['url'] or not re.fullmatch('[0-9a-f]{64}',item['digest'])
                or date.fromisoformat(item['checked'])>today()):
                raise ValueError('Incomplete website proof '+k)
            if item.get('basis')=='legal_asset' and (
                    host(item.get('asset',''))!=host(item['url']) or
                    not re.fullmatch('[0-9a-f]{64}',item.get('assetHash',''))):
                raise ValueError('Missing first-party asset evidence')
            if item.get('basis')=='issuer_join' and not re.fullmatch('[0-9a-f]{64}',item.get('issuerClaim','')):
                raise ValueError('Missing publisher fingerprint')
            if k in known or k not in records or not allowed(records[k]) or keyhash(records[k])!=item['identity']:
                continue
            if item.get('name',records[k].get('name'))!=records[k].get('name'):
                continue
            known[k]=dict(item,batch=path.stem)
            added+=1
    return added

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('step',choices=['prepare','dispatch','compile'])
    p.add_argument('folder',type=Path)
    p.add_argument('--run',default='')
    args=p.parse_args()
    if args.step=='compile':compile_batch(args.folder,args.run)
    elif args.step=='dispatch':dispatch(args.folder)
    else:prepare(args.folder)
