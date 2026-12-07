import unittest, tempfile, time, socket, threading, sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from urllib.request import urlopen
from urllib.error import HTTPError
from unittest.mock import patch
from monitor import Monitor, aggregate, metric_record, FeedbackAnalysis, RepairPolicy, DEFAULTS, ROOT, probe, validate

def sample(**kw):
    return dict(dict(reachable=True,status='UP',active_threads=2,request_latency_ms=10,error_count=0,ready=True),**kw)

def free_port():
    with socket.socket() as s:s.bind(('127.0.0.1',0));return s.getsockname()[1]

class UnitTests(unittest.TestCase):
    def test_aggregation(self):
        a=aggregate([sample(),sample(active_threads=4,request_latency_ms=30,error_count=3),dict(reachable=False,status='DOWN')]);self.assertEqual((a['avg_threads'],a['avg_latency'],a['total_errors'],a['down'],a['sampled']),(3,20,3,1,2))
    def test_all_missing(self):
        a=aggregate([dict(reachable=False,status='DOWN')]);self.assertIsNone(a['total_threads']);self.assertIsNone(a['avg_latency'])
    def test_no_requests(self):self.assertIsNone(aggregate([sample(request_latency_ms=None)])['avg_latency'])
    def test_validation(self):
        for k,v in [('active_threads',True),('error_count',1.5),('request_latency_ms',float('nan')),('ready',1),('error_count',-1)]:
            with self.subTest(k=k,v=v),self.assertRaises(ValueError):metric_record(sample(**{k:v}))
    def test_transient_timeout(self):
        f=FeedbackAnalysis(DEFAULTS);s=dict(misses=0);self.assertEqual(f.evaluate(dict(reachable=False),s)[0],'SUSPECT');self.assertEqual(f.evaluate(sample(),s)[0],'UP');self.assertEqual(s['misses'],0)
    def test_failure_threshold(self):
        f=FeedbackAnalysis(DEFAULTS);s=dict(misses=0);f.evaluate(dict(reachable=False),s);self.assertEqual(f.evaluate(dict(reachable=False),s)[0],'DOWN')
    def test_reference(self):
        f=FeedbackAnalysis(DEFAULTS);s=dict(misses=0,errors=0);self.assertEqual(set(f.evaluate(sample(active_threads=30,request_latency_ms=500,error_count=4),s)[1]),{'THREAD_LIMIT','LATENCY_LIMIT','ERROR_INCREASE'})
    def test_counter_reset(self):
        f=FeedbackAnalysis(DEFAULTS);s=dict(misses=0,errors=99);self.assertNotIn('ERROR_INCREASE',f.evaluate(sample(error_count=1),s)[1])
    def test_readiness(self):self.assertEqual(FeedbackAnalysis(DEFAULTS).evaluate(sample(ready=False),dict(misses=0))[0],'RECOVERING')
    def test_restart_policy(self):
        p=RepairPolicy(DEFAULTS);n=dict(auto_restart=True);r=dict(status='DOWN');s=dict(attempts=0,last_action=0);self.assertTrue(p.decide(n,r,s,True,10));self.assertFalse(p.decide(n,r,s,False,10));self.assertFalse(p.decide(n,r,s,True,1));self.assertFalse(p.decide(dict(auto_restart=False),r,s,True,10));s['attempts']=3;self.assertFalse(p.decide(n,r,s,True,10))
    def test_external_restart_config(self):
        with self.assertRaises(ValueError):validate(dict(nodes=[dict(id='x',url='http://localhost',auto_restart=True,command=['x'])]))
    def test_multiple_unavailable(self):
        with tempfile.TemporaryDirectory() as tmp:
            m=Monitor(dict(nodes=[dict(id=str(i),url='http://localhost') for i in range(4)]),tmp)
            with patch('monitor.probe',side_effect=lambda *a:dict(reachable=False,reason='timeout')):
                m.cycle();self.assertEqual(aggregate(m.cycle())['down'],4)
            m.close()

class LiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        port=free_port();self.n=dict(id='test',url=f'http://127.0.0.1:{port}',launch=True,auto_restart=True,command=['{python}',str(ROOT/'demo_node.py'),'--port',str(port),'--ready-delay','.6'])
        self.m=Monitor(dict(nodes=[self.n],cooldown=0,startup_grace=2),self.tmp.name);self.addCleanup(self.m.close);self.m.launch();self.wait_status('UP')
    def wait_status(self,status):
        end=time.monotonic()+5
        while time.monotonic()<end:
            r=self.m.cycle()[0]
            if r['status']==status:return r
            time.sleep(.03)
        self.fail('status not reached: '+status)
    def test_real_metrics(self):
        with ThreadPoolExecutor(max_workers=4) as ex:
            futures=[ex.submit(lambda:urlopen(self.n['url']+'/slow',timeout=2).read()) for _ in range(4)]
            end=time.monotonic()+1;seen=False
            while time.monotonic()<end and not all(f.done() for f in futures):
                if probe(self.n,.5).get('active_threads',0)>0:seen=True;break
                time.sleep(.01)
            self.assertTrue(seen)
            for f in futures:f.result()
        with self.assertRaises(HTTPError):urlopen(self.n['url']+'/error')
        r=probe(self.n,.5);self.assertGreater(r['request_latency_ms'],100);self.assertEqual(r['error_count'],1)
    def test_crash_repair_verify(self):
        old=self.m.manager.processes['test'];old.kill();old.wait();self.assertEqual(self.m.cycle()[0]['status'],'SUSPECT');self.assertEqual(self.m.cycle()[0]['status'],'DOWN');self.assertIsNot(old,self.m.manager.processes['test']);self.wait_status('RECOVERING');self.wait_status('UP');self.assertTrue(any('VERIFY recovered test' in e for e in self.m.events))
    def test_alive_timeout_no_restart(self):
        old=self.m.manager.processes['test']
        with patch('monitor.probe',side_effect=lambda *a:dict(reachable=False,reason='timeout')):
            self.m.cycle();r=self.m.cycle()[0];self.assertIn('NO_CONFIRMED_EXIT',r['alerts']);self.assertIs(old,self.m.manager.processes['test'])
    def test_restart_budget_actual(self):
        self.m.c['max_restarts']=1
        for _ in range(2):
            p=self.m.manager.processes['test'];p.kill();p.wait();self.m.cycle();r=self.m.cycle()[0]
            if _==0:self.wait_status('UP')
        self.assertIn('RESTART_LIMIT',r['alerts']);self.assertIs(p,self.m.manager.processes['test'])
    def test_failed_launch(self):
        p=self.m.manager.processes['test'];p.kill();p.wait();self.n['command']=['nonexistent-executable-for-test'];self.m.cycle();self.m.cycle();self.assertTrue(any('REPAIR failed' in e for e in self.m.events));self.assertEqual(self.m.state['test']['attempts'],1)

if __name__=='__main__':unittest.main()
