"""Offline paired accuracy comparison: CCNY shadow ETAs vs student tracker.

No public API endpoint. Reports are EMPTY until source-provided reference
forecasts and our shadow predictions refer to the same vehicle, stop and
prediction horizon. The observed outcome is an *inferred GPS passage*, not
independent confirmation of a passenger pickup.
"""
from __future__ import annotations

import argparse
import collections
import bisect
from datetime import datetime,timedelta
import heapq
from itertools import groupby
from operator import itemgetter
from contextlib import closing
import json
import random
import sqlite3
import statistics

from .eta_research import Pass,gps_passes,read_fixes
from .eta_shadow import METHOD_MEDIAN,METHOD_SPEED
from .eta_calibration import walk_forward_calibration
from .eta_local_calibration import evaluate_local_calibration
from .eta_validation_audit import matched_coverage
from .eta_direction_context import read_event_directions

HORIZONS=(3,5,10)
WINDOW_SECONDS=75
MAX_PAIR_TIMESTAMP_DIFFERENCE_SECONDS=75


def timeparse(value:str)->datetime:
    result=datetime.fromisoformat(value.replace("Z","+00:00"))
    if result.tzinfo is None:raise ValueError("Naive timestamp")
    return result


def read_shadow_rows(dbpath:str):
    with closing(sqlite3.connect(f"file:{dbpath}?mode=ro",uri=True)) as db:
        try:
            rows=db.execute(
                """SELECT vehicle_id,stop_id,direction,generated_at,
                  source_observed_at,model,predicted_arrival_at,
                  earliest_at,latest_at,display_enabled FROM shadow_forecasts
                  WHERE source='student_public'
                  ORDER BY vehicle_id,generated_at"""
            )
        except sqlite3.OperationalError:return
        for vehicle,stop,direction,generated,observed,method,eta,earliest,latest,enabled in rows:
            try:
                at=timeparse(generated)
                fix=timeparse(observed)
                arrival=timeparse(eta)
                if not (fix<=at and abs((at-fix).total_seconds())<=35):
                    continue
                yield {
                    "vehicle":vehicle,"stop":stop,"direction":direction,
                    "at":at,"observedAt":fix,"eta":arrival,
                    "method":method,"enabled":bool(enabled),
                    "earliest":timeparse(earliest) if earliest else None,
                    "latest":timeparse(latest) if latest else None,
                }
            except (ValueError,TypeError):continue


def read_student_rows(dbpath:str):
    with closing(sqlite3.connect(f"file:{dbpath}?mode=ro",uri=True)) as db:
        try:
            rows=db.execute(
                """SELECT vehicle_id,stop_id,direction,
                  forecast_generated_at,arrival_at,earliest_at,latest_at,source_enabled
                  FROM forecast_comparisons WHERE source='student_public'
                  ORDER BY vehicle_id,forecast_generated_at"""
            )
        except sqlite3.OperationalError:return
        for vehicle,stop,direction,generated,eta,earliest,latest,enabled in rows:
            try:
                yield {
                    "vehicle":vehicle,"stop":stop,"direction":direction,
                    "at":timeparse(generated),"eta":timeparse(eta),
                    "earliest":timeparse(earliest) if earliest else None,
                    "latest":timeparse(latest) if latest else None,
                    "enabled":bool(enabled)
                }
            except (ValueError,TypeError):continue


def summaries(rows:list[dict])->dict:
    if not rows:return {"samples":0,"MAEminutes":None,"medianErrorMinutes":None}
    errors=[r["absErrorMinutes"] for r in rows]
    return {
        "samples":len(rows),
        "MAEminutes":round(statistics.mean(errors),3),
        "medianErrorMinutes":round(statistics.median(errors),3),
        "P90errorMinutes":round(sorted(errors)[round((len(errors)-1)*.9)],3),
    }


def _range_metrics(forecast:dict,event:datetime)->tuple[bool|None,float|None]:
    """Coverage of GPS-inferred passage; NOT real passenger arrival coverage."""
    low=forecast.get('earliest')
    high=forecast.get('latest')
    eta=forecast.get('eta')
    if not low or not high or not eta or not (low<=eta<=high):
        return None,None
    width=(high-low).total_seconds()/60
    if not 0<=width<=120:
        return None,None
    return bool(low<=event<=high),round(width,3)


def _event_cluster_bootstrap(rows:list[dict],resamples:int=1200)->dict:
    """Event-level, deterministic uncertainty estimate for shadow minus source.

    Multiple forecast horizons around the SAME stop passage are correlated;
    resample whole passage events, never treat each forecast as independent.
    """
    events:dict[tuple,list[float]]=collections.defaultdict(list)
    for row in rows:
        key=(row['vehicle'],row['stop'],row['actualPass'])
        events[key].append(row['shadowAbsErrorMinutes']-row['studentAbsErrorMinutes'])
    if not events:return {'events':0,'difference95CiMin':None,'eventMeanDifferenceMin':None,
                         'method':'event_cluster_bootstrap_v1'}
    event_values=[statistics.mean(vals) for vals in events.values()]
    n=len(event_values)
    rng=random.Random(1701)
    estimates=[statistics.mean(rng.choice(event_values) for _ in range(n))
               for _ in range(resamples)]
    estimates.sort()
    ci=(round(estimates[int(.025*(resamples-1))],3),
        round(estimates[int(.975*(resamples-1))],3))
    return {'events':n,'difference95CiMin':list(ci),
            'eventMeanDifferenceMin':round(statistics.mean(event_values),3),
            'method':'event_cluster_bootstrap_v1',
            'interpretation':'positive difference means our shadow forecast was less accurate; GPS-geofence outcomes only'}


class _ForecastWindow:
    """Index forecast timestamps once; preserve input ordering for tie cases."""
    def __init__(self, rows):
        self.rows = sorted(enumerate(rows), key=lambda pair: pair[1]["at"])
        self.times = [row["at"] for _, row in self.rows]

    def near(self, when, seconds):
        delta = timedelta(seconds=seconds)
        lo = bisect.bisect_left(self.times, when-delta)
        hi = bisect.bisect_right(self.times, when+delta)
        return [row for _, row in sorted(self.rows[lo:hi], key=lambda pair: pair[0])]


def evaluate_pairs(
    events:list[Pass],shadow:list[dict],student:list[dict],
    horizons:tuple[int,...]=HORIZONS,window_seconds:int=WINDOW_SECONDS,
    event_directions:dict[tuple,str]|None=None, profile_asof:datetime|None=None
)->dict:
    comparisons,eligible=_match(events,shadow,student,horizons,window_seconds,event_directions)
    return _summarize(comparisons,eligible,horizons,profile_asof,len(events),len(shadow),len(student))


def _match(events,shadow,student,horizons,window_seconds,event_directions):
    by_shadow:dict[tuple,list[dict]]=collections.defaultdict(list)
    by_student:dict[tuple,list[dict]]=collections.defaultdict(list)
    for row in shadow:
        by_shadow[row["vehicle"],row["stop"]].append(row)
    for row in student:
        by_student[row["vehicle"],row["stop"],row["direction"]].append(row)
    shadow_windows={key:_ForecastWindow(rows) for key,rows in by_shadow.items()}
    student_windows={key:_ForecastWindow(rows) for key,rows in by_student.items()}
    empty_window=_ForecastWindow([])
    comparisons=[]
    shadow_eligible=collections.Counter()
    event_directions=event_directions or {}
    by_event:dict[tuple,list[Pass]]=collections.defaultdict(list)
    for event in events:
        by_event[event.vehicle_id,event.stop_id].append(event)
    for track in by_event.values():
        track.sort(key=lambda e:e.timestamp)
    times_by_stop={key:[e.timestamp for e in track] for key,track in by_event.items()}
    for event in events:
        event_direction=event_directions.get((event.vehicle_id,event.stop_id,event.timestamp))
        for horizon in horizons:
            desired=event.timestamp-timedelta(minutes=horizon)
            candidates=[
                row for row in shadow_windows.get((event.vehicle_id,event.stop_id),empty_window).near(desired,window_seconds)
                if row["observedAt"]<=row["at"]<=event.timestamp
                and row["method"] in (METHOD_MEDIAN,METHOD_SPEED)
                and (event_direction is None or row["direction"]==event_direction)
            ]
            for method in (METHOD_MEDIAN,METHOD_SPEED):
                possibilities=[r for r in candidates if r["method"]==method]
                if not possibilities:continue
                own=min(possibilities,
                        key=lambda r:abs((r["at"]-desired).total_seconds()))
                shadow_eligible[method]+=1
                others=[
                    r for r in student_windows.get((event.vehicle_id,event.stop_id,own["direction"]),empty_window).near(own["at"],MAX_PAIR_TIMESTAMP_DIFFERENCE_SECONDS)
                    if r["at"]<=event.timestamp
                ]
                if not others:continue
                student_choice=min(others,key=lambda r:abs(
                    (r["at"]-own["at"]).total_seconds()))
                # There must not be another GPS pass of this same bus and stop
                # near the prediction. This guards against matching the next
                # loop's forecast to the previous loop's actual arrival.
                event_track=by_event[event.vehicle_id,event.stop_id]
                event_times=times_by_stop[event.vehicle_id,event.stop_id]
                nearby_index=bisect.bisect_left(event_times,event.timestamp)
                neighbors=event_track[max(0,nearby_index-1):nearby_index]+\
                          event_track[nearby_index+1:nearby_index+2]
                def plausible_same_loop(other):
                    if abs((event.timestamp-other.timestamp).total_seconds())>=1800:
                        return False
                    other_direction=event_directions.get(
                        (other.vehicle_id,other.stop_id,other.timestamp))
                    # A nearby opposite-direction passage can be legitimate.
                    # Without PRE-passage moving direction on BOTH visits,
                    # retain the original conservative ambiguity rejection.
                    return not (event_direction in ('NB','SB') and
                                other_direction in ('NB','SB') and
                                event_direction!=other_direction)
                if any(plausible_same_loop(other) for other in neighbors):
                    continue
                own_err=abs((own["eta"]-event.timestamp).total_seconds())/60
                student_err=abs((student_choice["eta"]-event.timestamp).total_seconds())/60
                source_cover,source_width=_range_metrics(student_choice,event.timestamp)
                shadow_cover,shadow_width=_range_metrics(own,event.timestamp)
                comparisons.append({
                    "method":method,"horizon":horizon,
                    "forecastAt":own["at"].isoformat(),
                    "shadowArrivalAt":own["eta"].isoformat(),
                    "shadowSignedErrorMinutes":(own["eta"]-event.timestamp).total_seconds()/60,
                    "studentPredictionEnabled":student_choice["enabled"],
                    "shadowAbsErrorMinutes":own_err,
                    "studentAbsErrorMinutes":student_err,
                    "sourceRangeCovered":source_cover,
                    "sourceRangeWidthMinutes":source_width,
                    "shadowRangeCovered":shadow_cover,
                    "shadowRangeWidthMinutes":shadow_width,
                    "shadowWins":own_err<student_err,
                    "sameTimeToleranceSeconds":round(abs(
                        (own["at"]-student_choice["at"]).total_seconds()),1),
                    "vehicle":event.vehicle_id,"stop":event.stop_id,
                    "actualPass":event.timestamp.isoformat(),
                })
    return comparisons,shadow_eligible


def _summarize(comparisons,shadow_eligible,horizons,profile_asof,event_count,shadow_count,student_count):
    output={}
    for method in (METHOD_MEDIAN,METHOD_SPEED):
        subset=[x for x in comparisons if x["method"]==method]
        per_horizon={}
        for h in horizons:
            paired=[x for x in subset if x["horizon"]==h]
            per_horizon[str(h)]={
                "pairedSamples":len(paired),
                "shadowMAEminutes":round(statistics.mean(
                    x["shadowAbsErrorMinutes"] for x in paired),3) if paired else None,
                "studentMAEminutes":round(statistics.mean(
                    x["studentAbsErrorMinutes"] for x in paired),3) if paired else None,
                "sourcePredictionsEnabled":sum(x["studentPredictionEnabled"]
                                               for x in paired)
            }
        source_ranges=[r for r in subset if r["sourceRangeCovered"] is not None]
        shadow_ranges=[r for r in subset if r["shadowRangeCovered"] is not None]
        event_uncertainty=_event_cluster_bootstrap(subset)
        output[method]={
            "shadowEligible":shadow_eligible[method],
            "uniquePassageEvents":event_uncertainty["events"],
            "eventClusterUncertainty":event_uncertainty,
            "walkForwardCandidate":walk_forward_calibration(subset),
            "localCalibrationCandidate":evaluate_local_calibration(subset),
            "issuanceFeatureCandidate":evaluate_local_calibration(subset,prospective=True),
            "pairedMAEDifferenceMin":round(statistics.mean(
                r["shadowAbsErrorMinutes"]-r["studentAbsErrorMinutes"]
                for r in subset),3) if subset else None,
            "sourceRange":{
                "eligible":len(source_ranges),
                "coverageOfGpsProxy":round(statistics.mean(r["sourceRangeCovered"]
                    for r in source_ranges),3) if source_ranges else None,
                "meanWidthMinutes":round(statistics.mean(r["sourceRangeWidthMinutes"]
                    for r in source_ranges),3) if source_ranges else None,
            },
            "shadowRange":{
                "eligible":len(shadow_ranges),
                "coverageOfGpsProxy":round(statistics.mean(r["shadowRangeCovered"]
                    for r in shadow_ranges),3) if shadow_ranges else None,
                "meanWidthMinutes":round(statistics.mean(r["shadowRangeWidthMinutes"]
                    for r in shadow_ranges),3) if shadow_ranges else None,
            },
            "matchedCoverage":matched_coverage(subset),
            "pairedSamples":len(subset),
            "shadowMAEminutes":round(statistics.mean(
                x["shadowAbsErrorMinutes"] for x in subset),3) if subset else None,
            "studentMAEminutes":round(statistics.mean(
                x["studentAbsErrorMinutes"] for x in subset),3) if subset else None,
            "shadowWinRate":round(statistics.mean(
                x["shadowWins"] for x in subset),3) if subset else None,
            "byHorizon":per_horizon,
        }
    from .eta_live_trial import fit_profiles
    profiles=fit_profiles([r for r in comparisons if r["method"]==METHOD_SPEED],profile_asof) if profile_asof else {}
    return {
        "liveCalibrationProfiles":profiles,
        "status":"No claim of superiority; matched GPS-proxy outcomes only",
        "passageEvents":event_count,
        "shadowStoredForecasts":shadow_count,
        "studentStoredForecasts":student_count,
        "sameForecastTimeToleranceSeconds":MAX_PAIR_TIMESTAMP_DIFFERENCE_SECONDS,
        "paired":output,
        "publicETAReleaseGateMet":False,
        "limits":[
            "Events are GPS-geofence passages, not staff-confirmed boardings.",
            "Sparse data and a partial upstream forecast source can prevent meaningful comparisons.",
            "Models may share the same student-origin GPS feed; this is not source independence.",
            "Neither student nor shadow ranges are validated passenger-arrival confidence intervals.",
            "Resampled intervals cluster by inferred stop passage; short service-day history limits inference.",
            "No live GPS uncertainty calibration or service-delay model is yet validated."
        ],
    }


def report(gps_db:str,shadow_db:str,now:datetime|None=None)->dict:
    fixes=read_fixes(gps_db)
    events=gps_passes(fixes)
    directions=read_event_directions(gps_db,events)
    if now is not None:
        from .eta_live_trial import score_trial
        trial=score_trial(shadow_db,events,directions,fixes,now)
    del fixes

    # Matching never crosses vehicles. Both queries and gps_passes use vehicle
    # order, so the seeded bootstrap still sees exactly the same event order.
    by_vehicle=collections.defaultdict(list)
    for event in events:
        by_vehicle[event.vehicle_id].append(event)
    vehicle=itemgetter("vehicle")
    forecasts=heapq.merge(read_shadow_rows(shadow_db),read_student_rows(gps_db),key=vehicle)
    comparisons=[]
    eligible=collections.Counter()
    shadow_count=student_count=0
    for bus,rows in groupby(forecasts,vehicle):
        shadow=[];student=[]
        for row in rows:
            if "method" in row:shadow.append(row)
            else:student.append(row)
        shadow_count+=len(shadow)
        student_count+=len(student)
        matches,counts=_match(by_vehicle[bus],shadow,student,HORIZONS,WINDOW_SECONDS,directions)
        comparisons.extend(matches)
        eligible.update(counts)
        del shadow,student
    result=_summarize(comparisons,eligible,HORIZONS,now,len(events),shadow_count,student_count)
    if now is not None:
        result['liveTrial']=trial
    result['attributedPassages']=len(directions)
    result['directionAttribution']='source moving context before GPS passage only; missing directions stay conservatively ambiguous'
    return result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--db",required=True)
    parser.add_argument("--shadow-db",required=True)
    args=parser.parse_args()
    print(json.dumps(report(args.db,args.shadow_db),indent=2))


if __name__=="__main__":main()
