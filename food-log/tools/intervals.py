"""Find jog/run bursts and heart-rate spikes in Google Health walking workouts.

Usage: python3 intervals.py ACCESS_TOKEN START_DATE [END_DATE]   (dates YYYY-MM-DD, Eastern time)
Route-independent: uses only the workout window, distance samples and heart-rate samples.
"""
import json, sys, urllib.request, urllib.parse, datetime as dt, collections

TOKEN, START = sys.argv[1], sys.argv[2]
END = sys.argv[3] if len(sys.argv) > 3 else None
H = {'Authorization': 'Bearer ' + TOKEN}
BASE = 'https://health.googleapis.com/v4/users/me/dataTypes/'
EST = dt.timezone(dt.timedelta(hours=-5))
JOG_MPH, MAX_MPH, MIN_JOG_S, BIN = 4.0, 9.0, 20, 10  # bins above MAX_MPH are GPS/duplicate-sample glitches


def lst(t, f):
    pts, tok = [], None
    while True:
        q = {'pageSize': '1000', 'filter': f}
        if tok:
            q['pageToken'] = tok
        d = json.load(urllib.request.urlopen(urllib.request.Request(BASE + t + '/dataPoints?' + urllib.parse.urlencode(q), headers=H)))
        pts += d.get('dataPoints', [])
        tok = d.get('nextPageToken')
        if not tok:
            return pts


ts = lambda s: dt.datetime.fromisoformat(s.replace('Z', '+00:00')).astimezone(EST)
civ = lambda t: t.strftime('%Y-%m-%dT%H:%M:%S')
f = f'exercise.interval.civil_start_time >= "{START}"' + (f' AND exercise.interval.civil_start_time < "{END}"' if END else '')
for ex in sorted(lst('exercise', f), key=lambda p: p['exercise']['interval']['startTime']):
    e = ex['exercise']; a, b = ts(e['interval']['startTime']), ts(e['interval']['endTime'])
    ms = e.get('metricsSummary', {})
    hr = sorted((ts(p['heartRate']['sampleTime']['physicalTime']), float(p['heartRate']['beatsPerMinute'])) for p in
                lst('heart-rate', f'heart_rate.sample_time.civil_time >= "{civ(a)}" AND heart_rate.sample_time.civil_time < "{civ(b)}"'))
    ds = [(ts(p['distance']['interval']['endTime']), float(p['distance'].get('millimeters', 0)) / 1000) for p in
          lst('distance', f'distance.interval.civil_start_time >= "{civ(a)}" AND distance.interval.civil_start_time < "{civ(b)}"')]
    c = collections.Counter()
    for t, m in ds:
        c[int((t - a).total_seconds() // BIN)] += m
    runs, cur = [], None
    for k in range(int((b - a).total_seconds() // BIN) + 1):
        if JOG_MPH <= c[k] / BIN * 2.237 <= MAX_MPH:
            cur = [k, k] if cur is None else [cur[0], k]
        elif cur:
            runs.append(cur); cur = None
    if cur:
        runs.append(cur)
    runs = [r for r in runs if (r[1] - r[0] + 1) * BIN >= MIN_JOG_S]
    dur = (b - a).total_seconds() / 60
    print(f"\n{a:%a %b %d %I:%M %p}-{b:%I:%M %p}  {e.get('exerciseType')}  {dur:.0f} min  "
          f"{int(ms.get('distanceMillimeters', 0)) / 1609344:.2f} mi  avg HR {ms.get('averageHeartRateBeatsPerMinute', '?')}")
    if hr:
        print(f"  HR max {max(v for _, v in hr):.0f}; minutes >=152 bpm: "
              f"{sum(min((t2 - t1).total_seconds(), 30) for (t1, v), (t2, _) in zip(hr, hr[1:]) if v >= 152) / 60:.1f}")
    if not runs:
        print('  no jog bursts found'); continue
    print(f"  {len(runs)} jog bursts (>= {JOG_MPH} mph for >= {MIN_JOG_S}s):")
    for r in runs:
        s, en = a + dt.timedelta(seconds=r[0] * BIN), a + dt.timedelta(seconds=(r[1] + 1) * BIN)
        m = sum(c[k] for k in range(r[0], r[1] + 1)); sec = (r[1] - r[0] + 1) * BIN
        h = [v for t, v in hr if s <= t <= en + dt.timedelta(seconds=20)]
        print(f"    {s:%I:%M:%S}  {sec:3d}s  {m / sec * 2.237:.1f} mph  peak HR {max(h):.0f}" if h else
              f"    {s:%I:%M:%S}  {sec:3d}s  {m / sec * 2.237:.1f} mph  (no HR)")
