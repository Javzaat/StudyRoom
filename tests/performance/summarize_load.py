"""Summarize JMeter CSV results, separating authentication and read requests."""
import argparse
import csv
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument('jtl', type=Path)
p.add_argument('--users', required=True, type=int)
p.add_argument('--duration', required=True, type=int)
p.add_argument('--require-nfr01', action='store_true')
a = p.parse_args()
with a.jtl.open(encoding='utf-8-sig', newline='') as f:
    rows = list(csv.DictReader(f))
if not rows:
    raise SystemExit('No JMeter samples')
labels = ('AUTH-01 GET login', 'AUTH-02 POST login', 'READ-01 Dashboard',
          'READ-02 Room search', 'READ-03 Booking history')
assert set(r['label'] for r in rows) == set(labels), 'Missing or unexpected sample labels'

def passed(r):
    expected = '302' if r['label'] == labels[1] else '200'
    return r['success'].lower() == 'true' and r['responseCode'] == expected

def stats(rs):
    times = sorted(int(r['elapsed']) for r in rs)
    fails = sum(not passed(r) for r in rs)
    return dict(samples=len(rs), failures=fails, error_pct=100*fails/len(rs),
                mean_ms=round(sum(times)/len(times), 2),
                p95_ms=times[math.ceil(.95*len(times))-1], max_ms=times[-1])

by_thread = defaultdict(Counter)
for r in rows:
    by_thread[r['threadName']][r['label']] += 1
read = [r for r in rows if r['label'].startswith('READ-')]
start = min(int(r['timeStamp']) for r in rows)
end = max(int(r['timeStamp'])+int(r['elapsed']) for r in rows)
seconds = (end-start)/1000
peak = max(int(r['grpThreads']) for r in rows)
auth = [r for r in rows if r['label'].startswith('AUTH-')]
checks = {
    'expected_users': len(by_thread) == a.users,
    'peak_threads': peak == a.users,
    'each_user_login_once': all(c[labels[0]] == c[labels[1]] == 1 for c in by_thread.values()),
    'each_user_all_read_steps': all(all(c[x] > 0 for x in labels[2:]) for c in by_thread.values()),
    'all_authentication_passed': all(passed(r) for r in auth),
    'duration_observed': seconds >= a.duration - 5,
}
result = { 'users': len(by_thread), 'peak_threads': peak, 'observed_seconds': round(seconds,2),
           'read_requests_per_second_full_window': round(len(read)/seconds,2),
           'all': stats(rows), 'read': stats(read),
           'by_label': {x:stats([r for r in rows if r['label']==x]) for x in labels}, 'checks': checks }
valid = all(checks.values())
if a.require_nfr01:
    valid = valid and a.users == 50
    result['nfr01'] = 'PASS' if valid and result['read']['p95_ms'] <= 500 and result['read']['error_pct'] <= 1 else 'FAIL'
    ok = result['nfr01'] == 'PASS'
else:
    ok = valid and result['all']['failures'] == 0
result['result'] = 'PASS' if ok else 'REVIEW REQUIRED'
print('StudyRoom | JMeter read workload')
print(f"Users: {len(by_thread)} | Peak threads: {peak} | Duration: {seconds:.2f}s")
print(f"{'Label':<25} {'Samples':>8} {'Mean ms':>9} {'P95 ms':>8} {'Error %':>8}")
for label,s in list(result['by_label'].items())+[('READ TOTAL',result['read']),('ALL',result['all'])]:
    print(f"{label:<25} {s['samples']:>8} {s['mean_ms']:>9.2f} {s['p95_ms']:>8} {s['error_pct']:>8.2f}")
print('Read throughput (full window):',result['read_requests_per_second_full_window'],'req/s')
for k,v in checks.items(): print(k+':', 'PASS' if v else 'FAIL')
if a.require_nfr01: print('NFR-01:',result['nfr01'])
for r in [x for x in rows if not passed(x)][:5]:
    print('Failed sample:',r['label'],r['responseCode'],r.get('failureMessage',''))
print('Result:',result['result'])
a.jtl.with_suffix('.summary.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
raise SystemExit(0 if ok else 1)
