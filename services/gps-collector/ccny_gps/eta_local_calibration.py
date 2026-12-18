"""Private same-horizon, stop-conditioned walk-forward experiment.

All training outcomes precede issuance. Never publish these intervals as
passenger-arrival confidence intervals: outcomes are GPS-geofence proxies.
"""
from bisect import bisect_left
from collections import defaultdict, Counter
from datetime import timedelta
from zoneinfo import ZoneInfo
from statistics import median, mean
from math import ceil, isfinite
from .eta_calibration import _time


def _fit(history):
    return _fit_errors([median(values) for values in history.values()])


def _fit_errors(errors):
    bias=median(errors)
    residuals=sorted(abs(x-bias) for x in errors)
    # Conservative finite-sample empirical quantile. Not a coverage guarantee.
    index=min(len(residuals)-1,ceil((len(residuals)+1)*.9)-1)
    return bias,max(.5,residuals[index])


def predicted_lead_band(issued, predicted):
    """Feature available at issuance, never the eventual time to arrival."""
    lead=(predicted-issued).total_seconds()/60
    if not 0<=lead<=120:return None
    return '0-4' if lead<4 else '4-8' if lead<8 else '8+'


def evaluate_local_calibration(rows, lookback_days=7, min_local_events=12,
                               min_global_events=25, min_days=3, *, prospective=False):
    if min(min_local_events,min_global_events)<2 or min_days<1 or lookback_days<1:
        raise ValueError('Invalid training requirements')
    clean=[]
    for row in rows:
        try:
            issued=_time(row['forecastAt']); done=_time(row['actualPass'])
            error=float(row['shadowSignedErrorMinutes']); source=float(row['studentAbsErrorMinutes'])
            if issued>=done or not isfinite(error) or abs(error)>=180 or not isfinite(source) or source<0:
                continue
            key=(row['vehicle'],row['stop'],done)
            band=predicted_lead_band(issued,_time(row['shadowArrivalAt'])) if prospective else row['horizon']
            if band is None:continue
            clean.append((issued,done,key,row['stop'],band,error,source,row['horizon']))
        except (KeyError,TypeError,ValueError,OverflowError):continue
    # All forecasts for a passage become available together. Compute each
    # event median once per group, then slice by completion time at issuance.
    groups=defaultdict(lambda:defaultdict(list))
    for _,done,key,stop,band,error,_,_ in sorted(clean,key=lambda x:x[1]):
        for group in ((),(band,),(stop,band)):
            groups[group][key].append(error)
    ny=ZoneInfo('America/New_York')
    histories={}
    for group,events in groups.items():
        times=[key[2] for key in events]
        histories[group]=(times,[t.astimezone(ny).date() for t in times],
                          [median(values) for values in events.values()])

    def fit_window(group,lower,issued,minimum):
        times,days,errors=histories[group]
        start=bisect_left(times,lower)
        end=bisect_left(times,issued)
        if end-start<minimum or len(set(days[start:end]))<min_days:
            return None
        return _fit_errors(errors[start:end])

    scored=[]; choices=Counter()
    for issued,done,key,stop,band,error,source,horizon in sorted(clean,key=lambda x:x[0]):
        lower=issued-timedelta(days=lookback_days)
        baseline=fit_window((),lower,issued,min_global_events)
        if baseline is None:continue
        global_bias,global_half=baseline
        estimate=fit_window((stop,band),lower,issued,min_local_events)
        tier='stop_horizon'
        if estimate is None:
            estimate=fit_window((band,),lower,issued,min_global_events)
            tier='horizon'
        if estimate is None:
            estimate=baseline
            tier='global'
        bias,half=estimate
        choices[tier]+=1
        scored.append(dict(stop=stop,horizon=horizon,band=band,raw=abs(error),student=source,
                           globalError=abs(error-global_bias),localError=abs(error-bias),
                           localCovered=abs(error-bias)<=half,globalCovered=abs(error-global_bias)<=global_half,
                           width=2*half,globalWidth=2*global_half))
    def summary(items):
        if not items:return {'n':0}
        fields={'rawMAEmin':'raw','studentMAEmin':'student','globalMAEmin':'globalError','localMAEmin':'localError',
                'localCoverageProxy':'localCovered','globalCoverageProxy':'globalCovered','localWidthMin':'width','globalWidthMin':'globalWidth'}
        return {'n':len(items),**{k:round(mean(r[v] for r in items),3) for k,v in fields.items()}}
    return {'status':'RESEARCH_ONLY_GPS_PROXY','publicPredictionAllowed':False,
            'overall':summary(scored),'selectionCounts':dict(choices),
            'conditioningFeature':'issued_predicted_lead_band' if prospective else 'retrospective_actual_horizon',
            'byPredictedLeadBand':{str(b):summary([r for r in scored if r['band']==b]) for b in sorted({r['band'] for r in scored})} if prospective else {},
            'byStop':{s:summary([r for r in scored if r['stop']==s]) for s in sorted({r['stop'] for r in scored})},
            'byHorizon':{str(h):summary([r for r in scored if r['horizon']==h]) for h in sorted({r['horizon'] for r in scored})},
            'byStopHorizon':{s:{str(h):summary([r for r in scored if r['stop']==s and r['horizon']==h]) for h in sorted({r['horizon'] for r in scored if r['stop']==s})} for s in sorted({r['stop'] for r in scored})},
            'lookbackDays':lookback_days,'minimumLocalEvents':min_local_events,'minimumGlobalEvents':min_global_events,'minimumDays':min_days,
            'limits':['Historical matched sample is selected using eventual arrivals; not a prospective live deployment trial.', 'Predicted lead is available at issue time.' if prospective else 'Actual lead horizon is known only after arrival; this retrospective result cannot support live model selection.', 'Same-event GPS proxy, not observed boarding.','Shared student GPS source; no independence claim.','Matched forecasts only; selection bias possible.','Fixed hierarchical fallback; long-horizon samples may be sparse.']}
