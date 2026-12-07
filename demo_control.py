"""Interactive fault/workload driver. Only accepts loopback demo fixtures."""
import argparse
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen, build_opener, ProxyHandler, HTTPRedirectHandler
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parent
SCENARIOS = {'1': ('/work', 4), '2': ('/busy', 28),
             '3': ('/very-slow', 8), '4': ('/error', 8)}

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def request(node, path, method='GET', timeout=3):
    u = urlsplit(node['url'])
    if (u.scheme != 'http' or u.hostname != '127.0.0.1' or u.username or u.password
            or u.path not in ('', '/') or u.query or u.fragment):
        raise ValueError('Only local demo fixture URLs are allowed')
    opener = build_opener(ProxyHandler({}), NoRedirect())
    with opener.open(Request(node['url'].rstrip('/')+path, method=method), timeout=timeout) as r:
        return r.read()


def verify(node):
    if request(node, '/demo/info') != b'student4-demo-v3':
        raise ValueError('Not an enabled Student 4 demo fixture')


class Workload:
    def __init__(self):
        self.stop_event = threading.Event()
        self.thread = None

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join()
        self.thread = None

    def start(self, nodes, scenario):
        self.stop()
        for node in nodes:
            verify(node)
        path, workers = SCENARIOS[scenario]
        self.stop_event.clear()
        def worker(node):
            while not self.stop_event.is_set():
                try:
                    request(node, path)
                except (HTTPError, OSError):
                    pass
                self.stop_event.wait(.03)
        def run():
            with ThreadPoolExecutor(max_workers=workers*len(nodes)) as pool:
                futures = [pool.submit(worker, n) for n in nodes for _ in range(workers)]
                for f in futures:
                    f.result()
        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()


def select_nodes(nodes, allow_all):
    for i, n in enumerate(nodes, 1):
        print(f'  {i}. {n["id"]}')
    if allow_all:
        print('  a. All nodes')
    choice = input('Node (Enter = cancel): ').strip().lower()
    if choice == 'a' and allow_all:
        return nodes
    if choice.isdecimal() and 1 <= int(choice) <= len(nodes):
        return [nodes[int(choice)-1]]
    return []


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--config', default=str(ROOT/'demo.json'))
    a = p.parse_args()
    nodes = json.loads(Path(a.config).read_text(encoding='utf8'))['nodes']
    workload = Workload()
    try:
        while True:
            print('\n=== STUDENT 4 | DEMO CONTROL PANEL ===\n'
                  '1. Normal workload\n2. High concurrency\n3. High latency\n'
                  '4. Generate request errors\n5. Crash selected node / automatic restart\n'
                  '6. Metrics timeout / automatic isolation (6 seconds)\n7. Stop workload\n0. Exit')
            choice = input('Select scenario: ').strip()
            if choice == '0': break
            if choice == '7':
                workload.stop(); print('Workload stopped.'); continue
            if choice not in (*SCENARIOS, '5', '6'):
                print('Invalid choice.'); continue
            selected = select_nodes(nodes, choice in SCENARIOS)
            if not selected: continue
            try:
                if choice in SCENARIOS:
                    workload.start(selected, choice)
                    print('Workload running. Watch Terminal 1; choose 7 to stop.')
                else:
                    node = selected[0]
                    verify(node)
                    result = request(node, '/demo/crash' if choice == '5' else '/demo/timeout', 'POST')
                    print(node['id']+': '+result.decode())
            except (OSError, ValueError) as e:
                print('Action failed:', e)
    except (KeyboardInterrupt, EOFError):
        pass
    finally:
        workload.stop()


if __name__ == '__main__':
    main()
