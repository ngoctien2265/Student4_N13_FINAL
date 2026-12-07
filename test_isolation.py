import unittest
from urllib.error import HTTPError
from unittest.mock import patch
from demo_control import request
import test_demo_control as fixtures
from monitor import aggregate

class IsolationTests(unittest.TestCase):
    setUp=fixtures.ControlTests.setUp
    wait=fixtures.ControlTests.wait

    def test_isolation_blocks_requests_and_resumes(self):
        self.node.update(auto_isolate=True,isolate_path='/control/isolate',resume_path='/control/resume')
        old=self.m.manager.processes['fixture']
        request(self.node,'/demo/timeout','POST')
        self.assertEqual(self.m.cycle()[0]['status'],'SUSPECT')
        rows=self.m.cycle()
        self.assertEqual(rows[0]['status'],'ISOLATED')
        self.assertEqual(aggregate(rows)['isolated'],1)
        with self.assertRaises(HTTPError) as err:
            request(self.node,'/work')
        self.assertEqual(err.exception.code,503)
        self.wait(lambda:self.m.cycle()[0]['status']=='UP',timeout=10)
        self.assertEqual(request(self.node,'/work'),b'demo')
        self.assertIs(old,self.m.manager.processes['fixture'])
        self.assertTrue(any('REPAIR isolated' in e for e in self.m.events))
        self.assertTrue(any('RESUME' in e for e in self.m.events))

    def test_failed_isolation_not_reported_as_success(self):
        self.node.update(auto_isolate=True,isolate_path='/missing',resume_path='/control/resume')
        with patch('monitor.probe',return_value={'reachable':False}):
            self.m.cycle(); row=self.m.cycle()[0]
        self.assertEqual(row['status'],'DOWN')
        self.assertIn('ISOLATION_FAILED',row['alerts'])

    def test_not_ready_remains_isolated(self):
        self.node.update(auto_isolate=True,isolate_path='/control/isolate',resume_path='/control/resume')
        self.m.state['fixture']['isolated']=True
        with patch('monitor.probe',return_value=dict(reachable=True,active_threads=0,error_count=0,request_latency_ms=None,ready=False,isolated=True)):
            self.assertEqual(self.m.cycle()[0]['status'],'ISOLATED')

if __name__=='__main__': unittest.main()
