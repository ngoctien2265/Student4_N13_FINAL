"""Student 4: Figure 2-16 feedback loop, Figure 2-17 zone aggregation, Jade repair."""
import argparse
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.request import urlopen, Request

ROOT = Path(__file__).resolve().parent
DEFAULTS = dict(interval=1, timeout=.5, failure_threshold=2, cooldown=2,
                max_restarts=3, startup_grace=3, latency_limit_ms=250,
                error_increase_limit=3, threads_limit=20)


def validate(config):
    c = dict(DEFAULTS, **config)
    for k in DEFAULTS:
        v = c[k]
        if type(v) not in (int, float) or not math.isfinite(v) or v < 0:
            raise ValueError(f'invalid {k}')
    for k in ('interval', 'timeout', 'failure_threshold', 'max_restarts', 'threads_limit', 'error_increase_limit'):
        if c[k] <= 0: raise ValueError(f'{k} must be positive')
    for k in ('failure_threshold', 'max_restarts', 'threads_limit', 'error_increase_limit'):
        if type(c[k]) is not int: raise ValueError(f'{k} must be integer')
    ids=set()
    if not c.get('nodes'): raise ValueError('nodes required')
    for n in c['nodes']:
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,40}', n['id']) or n['id'] in ids:
            raise ValueError('invalid or duplicate node id')
        ids.add(n['id'])
        if not n['url'].startswith(('http://','https://')): raise ValueError('invalid URL')
        if n.get('launch') or n.get('auto_restart'):
            if not isinstance(n.get('command'),list) or not n['command'] or not all(isinstance(x,str) and x for x in n['command']):
                raise ValueError('managed node requires command list')
        if n.get('auto_restart') and not n.get('launch'): raise ValueError('restart requires managed launch')
        if n.get('auto_isolate') and not all(isinstance(n.get(k),str) and n[k].startswith('/') and not n[k].startswith('//') for k in ('isolate_path','resume_path')):
            raise ValueError('isolation requires explicit isolate_path and resume_path')
    return c


def metric_record(data):
    for k in ('active_threads','error_count'):
        if type(data[k]) is not int or data[k]<0: raise ValueError(k)
    v=data['request_latency_ms']
    if v is not None and (type(v) not in (int,float) or not math.isfinite(v) or v<0): raise ValueError('latency')
    if type(data['ready']) is not bool: raise ValueError('ready')
    if 'isolated' in data and type(data['isolated']) is not bool: raise ValueError('isolated')
    return {k:data[k] for k in ('active_threads','error_count','request_latency_ms','ready','isolated') if k in data}


def probe(node, timeout):
    start=time.monotonic()
    try:
        url=node['url'].rstrip('/')+node.get('metrics_path','/metrics')
        with urlopen(url,timeout=timeout) as r:
            raw=r.read(65537)
            if len(raw)>65536: raise ValueError('metrics too large')
            data=metric_record(json.loads(raw))
        return dict(data, reachable=True, probe_ms=(time.monotonic()-start)*1000)
    except Exception as e:
        return dict(reachable=False,reason=str(e))


def aggregate(rows):
    """Single zone, current valid records only. No missing-as-zero."""
    valid=[r for r in rows if r['reachable']]
    lat=[r['request_latency_ms'] for r in valid if r['request_latency_ms'] is not None]
    return dict(total=len(rows), sampled=len(valid), latency_samples=len(lat),
        up=sum(r['status']=='UP' for r in rows), down=sum(r['status']=='DOWN' for r in rows),
        isolated=sum(r['status']=='ISOLATED' for r in rows),
        suspect=sum(r['status']=='SUSPECT' for r in rows), recovering=sum(r['status']=='RECOVERING' for r in rows),
        total_threads=sum(r['active_threads'] for r in valid) if valid else None,
        avg_threads=sum(r['active_threads'] for r in valid)/len(valid) if valid else None,
        avg_latency=sum(lat)/len(lat) if lat else None,
        total_errors=sum(r['error_count'] for r in valid) if valid else None)


class FeedbackAnalysis:
    def __init__(self,c): self.c=c
    def evaluate(self,r,s):
        if not r['reachable']:
            s['misses']+=1
            return ('DOWN' if s['misses']>=self.c['failure_threshold'] else 'SUSPECT'), []
        s['misses']=0
        alerts=[]
        if r['active_threads']>self.c['threads_limit']: alerts.append('THREAD_LIMIT')
        if r['request_latency_ms'] is not None and r['request_latency_ms']>self.c['latency_limit_ms']: alerts.append('LATENCY_LIMIT')
        previous=s.get('errors'); current=r['error_count']; s['errors']=current
        if previous is not None and current>=previous and current-previous>=self.c['error_increase_limit']: alerts.append('ERROR_INCREASE')
        return ('UP' if r['ready'] else 'RECOVERING'),alerts


class NodeManager:
    def __init__(self,root): self.root=root; self.processes={}
    def start(self,node):
        name=node['id']; p=self.processes.get(name)
        if p is not None and p.poll() is None: raise RuntimeError('process already running')
        args=[sys.executable if x=='{python}' else x for x in node['command']]
        with (self.root/(name+'.log')).open('a',encoding='utf8') as out:
            self.processes[name]=subprocess.Popen(args,cwd=self.root,stdout=out,stderr=subprocess.STDOUT)
    def set_isolation(self,node,enabled,timeout):
        path=node['isolate_path' if enabled else 'resume_path']
        with urlopen(Request(node['url'].rstrip('/')+path,method='POST'),timeout=timeout) as response:
            data=json.loads(response.read(4096))
        if data.get('isolated') is not enabled:
            raise ValueError('isolation not acknowledged')
    def exited(self,name):
        p=self.processes.get(name)
        return p is not None and p.poll() is not None
    def close(self):
        for p in self.processes.values():
            if p.poll() is None: p.terminate()
        for p in self.processes.values():
            try: p.wait(timeout=3)
            except subprocess.TimeoutExpired: p.kill(); p.wait()


class RepairPolicy:
    def __init__(self,c): self.c=c
    def decide(self,node,row,state,exited,now):
        if not node.get('auto_restart') or row['status']!='DOWN' or not exited: return False
        return state['attempts']<self.c['max_restarts'] and now-state['last_action']>=self.c['cooldown']


    def should_isolate(self,node,status,exited):
        return bool(node.get('auto_isolate') and status=='DOWN' and not exited)


class Monitor:
    def __init__(self,config,root=ROOT):
        self.c=validate(config); self.nodes=self.c['nodes']; self.root=Path(root)
        self.manager=NodeManager(self.root); self.analysis=FeedbackAnalysis(self.c); self.policy=RepairPolicy(self.c)
        self.events=deque(maxlen=10)
        self.state={n['id']:dict(misses=0,attempts=0,last_action=float('-inf'),status='UNKNOWN',pending=False,started=float('-inf'),alerts=[],isolated=False) for n in self.nodes}
    def event(self,msg):
        line=time.strftime('%H:%M:%S')+' '+msg; self.events.append(line)
        with (self.root/'monitor.log').open('a',encoding='utf8') as f:f.write(line+'\n')
    def launch(self):
        for n in self.nodes:
            if n.get('launch'):
                self.manager.start(n); self.state[n['id']]['started']=time.monotonic(); self.event('START '+n['id'])
    def cycle(self):
        with ThreadPoolExecutor(max_workers=min(32,len(self.nodes))) as pool:
            rows=list(pool.map(lambda n:probe(n,self.c['timeout']),self.nodes))
        for n,r in zip(self.nodes,rows):
            name=n['id']; s=self.state[name]; now=time.monotonic(); exited=self.manager.exited(name)
            status,alerts=self.analysis.evaluate(r,s)
            if not r['reachable'] and not exited and s['status'] in ('UNKNOWN','RECOVERING') and now-s['started']<self.c['startup_grace']:
                status='RECOVERING'; s['misses']=0
            # Timeout does not prove process death. Control endpoint gates new business requests.
            if r.get('isolated') is True:
                s['isolated']=True
            if s['isolated'] and not exited and r['reachable'] and r['ready'] and n.get('auto_isolate'):
                try:
                    self.manager.set_isolation(n,False,self.c['timeout'])
                    s['isolated']=False; r['isolated']=False
                    self.event('VERIFY ready; RESUME '+name)
                except Exception as e:
                    alerts.append('RESUME_FAILED')
                    self.event('RESUME failed '+name+': '+str(e))
            elif not s['isolated'] and self.policy.should_isolate(n,status,exited):
                try:
                    self.event('TRIGGER '+name+': sustained loss of metrics; isolate')
                    self.manager.set_isolation(n,True,self.c['timeout'])
                    s['isolated']=True; r['isolated']=True
                    self.event('REPAIR isolated '+name)
                except Exception as e:
                    alerts.append('ISOLATION_FAILED')
                    self.event('ISOLATE failed '+name+': '+str(e))
            if s['isolated'] and not exited:
                status='ISOLATED'
            if status!=s['status']: self.event(f'STATUS {name}: {s["status"]} -> {status}')
            if alerts!=s['alerts'] and alerts: self.event(f'ANALYSIS {name}: '+', '.join(alerts))
            s['alerts']=alerts; s['status']=status
            r.update(id=name,status=status,alerts=alerts,attempts=s['attempts'])
            if status=='UP': s['started']=float('-inf')
            if status=='UP' and s['pending']:
                self.event('VERIFY recovered '+name); s['pending']=False
            if self.policy.decide(n,r,s,exited,now):
                s['attempts']+=1; s['last_action']=now; s['pending']=True; s['errors']=None
                self.event(f'TRIGGER {name}: confirmed managed process exit; attempt {s["attempts"]}')
                try:
                    self.manager.start(n); s['started']=time.monotonic(); s['misses']=0; s['isolated']=False
                    self.event('REPAIR restarted '+name+'; awaiting readiness')
                except (OSError,RuntimeError) as e: self.event('REPAIR failed '+name+': '+str(e))
                r['attempts']=s['attempts']
            elif status=='DOWN' and exited and n.get('auto_restart') and s['attempts']>=self.c['max_restarts']:
                r['alerts'].append('RESTART_LIMIT')
            elif status=='DOWN' and not exited:
                r['alerts'].append('NO_CONFIRMED_EXIT')
        return rows
    def dashboard(self,rows,clear=False):
        def fmt(v): return '-' if v is None else f'{v:.2f}' if isinstance(v,float) else str(v)
        if clear: print('\033[2J\033[H',end='')
        print('\n=== STUDENT 4 | ASTROLABE / ZONE '+self.c.get('zone','demo')+' | '+time.strftime('%H:%M:%S')+' ===')
        print(f'{"NODE":<18}{"STATUS":<13}{"THREADS":>8}{"LAT ms":>12}{"ERRORS":>9}  ALERTS / ATTEMPTS')
        for r in rows:
            print(f'{r["id"]:<18}{r["status"]:<13}{fmt(r.get("active_threads")):>8}{fmt(r.get("request_latency_ms")):>12}{fmt(r.get("error_count")):>9}  {",".join(r["alerts"]) or "-"} / {r["attempts"]}')
        a=aggregate(rows)
        print('ZONE aggregation: '+' | '.join(f'{k}={fmt(v)}' for k,v in a.items()))
        print('REFERENCE: '+ ' | '.join(f'{k}={self.c[k]}' for k in ('failure_threshold','latency_limit_ms','threads_limit','error_increase_limit','max_restarts')))
        print('FEEDBACK / JADE EVENTS\n'+'\n'.join(self.events),flush=True)
    def close(self): self.manager.close()


def main():
    p=argparse.ArgumentParser(); p.add_argument('--config',default=str(ROOT/'demo.json')); p.add_argument('--cycles',type=int,default=0); p.add_argument('--demo-crash',action='store_true'); p.add_argument('--no-clear',action='store_true'); a=p.parse_args()
    m=Monitor(json.loads(Path(a.config).read_text(encoding='utf8')))
    try:
        m.launch(); i=0
        while not a.cycles or i<a.cycles:
            if a.demo_crash and i==4:
                target=next((n for n in m.nodes if n.get('demo_fault')),None)
                if target:
                    proc=m.manager.processes[target['id']]; proc.kill(); proc.wait(); m.event('DEMO crash '+target['id'])
            m.dashboard(m.cycle(),sys.stdout.isatty() and not a.no_clear); i+=1
            if not a.cycles or i<a.cycles: time.sleep(m.c['interval'])
    except KeyboardInterrupt: pass
    finally:m.close()
if __name__=='__main__':main()
