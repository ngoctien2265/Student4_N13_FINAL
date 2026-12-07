import tempfile
import time
import unittest
from urllib.error import HTTPError
from demo_control import Workload, request, verify
from monitor import Monitor, ROOT, probe
from test_monitor import free_port


class ControlTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        port = free_port()
        self.node = dict(id='fixture', url=f'http://127.0.0.1:{port}', launch=True,
                         auto_restart=True, command=['{python}', str(ROOT/'demo_node.py'),
                         '--port', str(port), '--ready-delay', '.2', '--demo-control'])
        self.m = Monitor(dict(nodes=[self.node], timeout=.15, cooldown=0), self.tmp.name)
        self.addCleanup(self.m.close)
        self.w = Workload()
        self.addCleanup(self.w.stop)
        self.m.launch()
        self.wait(lambda: self.m.cycle()[0]['status']=='UP')

    def wait(self, condition, timeout=8):
        end = time.monotonic()+timeout
        while time.monotonic()<end:
            if condition(): return
            time.sleep(.05)
        self.fail('condition not reached')

    def test_normal_and_stop(self):
        self.w.start([self.node], '1')
        self.wait(lambda: (probe(self.node,.5).get('request_latency_ms') or 0)>0)
        self.w.stop()
        self.assertIsNone(self.w.thread)
        self.assertEqual(probe(self.node,.5)['active_threads'],0)

    def test_concurrency(self):
        self.w.start([self.node], '2')
        self.wait(lambda: 'THREAD_LIMIT' in self.m.cycle()[0]['alerts'])

    def test_slow(self):
        self.w.start([self.node], '3')
        self.wait(lambda: 'LATENCY_LIMIT' in self.m.cycle()[0]['alerts'])

    def test_errors(self):
        self.m.cycle()
        self.w.start([self.node], '4')
        self.wait(lambda: probe(self.node,.5).get('error_count',0)>=3)
        self.assertIn('ERROR_INCREASE',self.m.cycle()[0]['alerts'])

    def test_timeout_real_no_restart(self):
        old = self.m.manager.processes['fixture']
        request(self.node,'/demo/timeout','POST')
        self.assertEqual(self.m.cycle()[0]['status'],'SUSPECT')
        row=self.m.cycle()[0]
        self.assertEqual(row['status'],'DOWN')
        self.assertIn('NO_CONFIRMED_EXIT',row['alerts'])
        self.wait(lambda: self.m.cycle()[0]['status']=='UP', timeout=9)
        self.assertIs(old,self.m.manager.processes['fixture'])
        self.assertEqual(self.m.state['fixture']['attempts'],0)

    def test_crash_real_recovery(self):
        old=self.m.manager.processes['fixture']
        verify(self.node)
        request(self.node,'/demo/crash','POST')
        old.wait(timeout=3)
        self.wait(lambda: self.m.cycle()[0]['status']=='UP' and self.m.manager.processes['fixture'] is not old)
        self.assertTrue(any('VERIFY recovered fixture' in e for e in self.m.events))

    def test_controls_disabled_by_default(self):
        old=self.m.manager.processes['fixture']
        old.kill(); old.wait()
        self.node['command'].remove('--demo-control')
        self.wait(lambda: self.m.cycle()[0]['status']=='UP' and self.m.manager.processes['fixture'] is not old)
        with self.assertRaises(HTTPError): verify(self.node)
        with self.assertRaises(HTTPError): request(self.node,'/demo/crash','POST')
        self.assertIsNone(self.m.manager.processes['fixture'].poll())

    def test_remote_rejected(self):
        with self.assertRaises(ValueError): request({'url':'http://example.com'},'/demo/crash','POST')

if __name__=='__main__': unittest.main()
