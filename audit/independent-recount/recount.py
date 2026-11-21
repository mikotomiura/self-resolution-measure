import json, re, statistics, sys, collections
IN = sys.argv[1] if len(sys.argv) > 1 else 'input/rowData.json'
d = json.load(open(IN, encoding='utf8'))

def sec(t):
    p = [int(x) for x in t.split(':')]
    while len(p) < 3: p.insert(0, 0)
    return p[0]*3600 + p[1]*60 + p[2]

def codes(desc, pre):
    return set(re.findall(r'\b%s\d+\b' % pre, desc))

episodes = []; anomalies = []
for si, s in enumerate(d):
    open_ep = []   # episodes whose last block is DF4 and not yet resumed (stack)
    for a in s['annotations']:
        if a['title'] != 'Debugging': continue
        cs = codes(a['description'], 'DF')
        blk = dict(start=sec(a['duration']['start']['time']), end=sec(a['duration']['end']['time']),
                   codes=cs, subs=a['subAnnotations'])
        if 'DF7' in cs:
            if open_ep:
                ep = open_ep.pop()
                if blk['start'] < ep['blocks'][-1]['end']: anomalies.append(('resume starts before interrupted ends', s['id']))
                ep['blocks'].append(blk)
            else:
                anomalies.append(('DF7 without open DF4 episode; made standalone', s['id']))
                ep = dict(session=si, blocks=[blk]); episodes.append(ep)
        else:
            ep = dict(session=si, blocks=[blk]); episodes.append(ep)
        if 'DF4' in blk['codes']: open_ep.append(ep)
    for ep in open_ep: anomalies.append(('unresumed DF4 at session end', s['id']))
    # also unresumed interruptions followed by new episodes are counted via stack leftovers

# developer = distinct githubURL (proxy); '/' and '' for webpack: treat by session
def dev_key(s):
    u = s['githubURL'].strip()
    return u if u not in ('', '/') else 'session:' + s['id']
devs = {}
for s in d: devs.setdefault(dev_key(s), len(devs))
print('episodes', len(episodes), 'activities', sum(len(b['subs']) for e in episodes for b in e['blocks']),
      'developers(by githubURL)', len(devs), 'sessions', len(d), 'sessions with episodes', len({e['session'] for e in episodes}))
print('anomalies', anomalies)

OUT = ['DF1', 'DF2', 'DF3', 'DF4', 'DF5']
def outcome(e):
    o = [c for c in OUT if c in e['blocks'][-1]['codes']]
    return o[0] if len(o) == 1 else ('NONE' if not o else 'MULTI')
print('outcomes', collections.Counter(outcome(e) for e in episodes))
print('merged episodes', sum(len(e['blocks']) > 1 for e in episodes))

def acts(e): return [x for b in e['blocks'] for x in b['subs']]
def is_strict(x): return x['title'].startswith('Seeking information')
def is_u(x): return x['title'] == 'Others' and bool(codes(x['description'], 'U'))
def is_ot2(x): return x['title'] == 'Others' and 'OT2' in codes(x['description'], 'OT')
RULES = {
 'strict': lambda x: is_strict(x),
 '+U': lambda x: is_strict(x) or is_u(x),
 '+OT2': lambda x: is_strict(x) or is_ot2(x),
 '+OT2+U': lambda x: is_strict(x) or is_ot2(x) or is_u(x)}
for e in episodes:
    e['cons'] = {r: any(f(x) for x in acts(e)) for r, f in RULES.items()}
    e['out'] = outcome(e)
    e['origin'] = 'committed' if 'DF8' in e['blocks'][0]['codes'] else 'fresh'
    e['dur'] = e['blocks'][-1]['end'] - e['blocks'][0]['start']
    e['dursum'] = sum(b['end'] - b['start'] for b in e['blocks'])

def table(eps, rule, res):
    c = collections.Counter()
    for e in eps:
        r = e['out'] in res; k = e['cons'][rule]
        c[(r, k)] += 1
    return dict(a_res_uncons=c[(True, False)], b_unres_uncons=c[(False, False)], res_cons=c[(True, True)], unres_cons=c[(False, True)], N=len(eps))
for rule in RULES:
    for res in (('DF1',), ('DF1', 'DF2')):
        print(rule, '/'.join(res), table(episodes, rule, res))

b = [e for e in episodes if e['out'] != 'DF1' and not e['cons']['strict']]
print('strict x DF1 b outcomes', collections.Counter(e['out'] for e in b))
per = collections.defaultdict(lambda: [0, 0])
for e in episodes:
    k = devs[dev_key(d[e['session']])]; per[k][0] += 1; per[k][1] += e in b
print('per developer (idx: episodes, b)', {k: tuple(v) for k, v in sorted(per.items())})
last = {}
for i, e in enumerate(episodes): last[e['session']] = i
l3 = [i for i, e in enumerate(episodes) if e['out'] == 'DF3' and last[e['session']] == i]
print('DF3 total', sum(e['out'] == 'DF3' for e in episodes), 'DF3 last-in-session', len(l3),
      'unconsulted DF3', sum(e['out'] == 'DF3' and not e['cons']['strict'] for e in episodes),
      'unconsulted DF3 last-in-session', sum(1 for i in l3 if not episodes[i]['cons']['strict']))
print('origin', collections.Counter(e['origin'] for e in episodes))
for o in ('committed', 'fresh'):
    print(o, table([e for e in episodes if e['origin'] == o], 'strict', ('DF1',)))
for res_lab, f in (('resolved', lambda e: e['out'] == 'DF1'), ('unresolved', lambda e: e['out'] != 'DF1')):
    for k in (False, True):
        xs = [e for e in episodes if f(e) and e['cons']['strict'] == k]
        print('dur', res_lab, 'consulted' if k else 'unconsulted', len(xs),
              'median span', statistics.median(e['dur'] for e in xs) if xs else None,
              'median sum', statistics.median(e['dursum'] for e in xs) if xs else None)
