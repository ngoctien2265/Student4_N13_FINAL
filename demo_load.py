import argparse, json, time
from concurrent.futures import ThreadPoolExecutor
from urllib.request import urlopen
from urllib.error import HTTPError
from pathlib import Path

def main():
    p=argparse.ArgumentParser();p.add_argument('--config',default=str(Path(__file__).with_name('demo.json')));p.add_argument('--batches',type=int,default=20);a=p.parse_args()
    nodes=json.loads(Path(a.config).read_text())['nodes']
    def work(i):
        url=nodes[i%len(nodes)]['url']+'/'+('error' if i%5==0 else 'slow' if i%3==0 else 'work')
        try:
            with urlopen(url,timeout=2) as r:r.read()
            return 'OK'
        except HTTPError:return 'HTTP_ERROR'
        except OSError:return 'UNREACHABLE'
    with ThreadPoolExecutor(max_workers=12) as pool:
        for b in range(a.batches):
            results=list(pool.map(work,range(b*24,(b+1)*24)));print({x:results.count(x) for x in set(results)},flush=True);time.sleep(.1)
if __name__=='__main__':main()
