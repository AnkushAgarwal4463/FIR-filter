#!/usr/bin/env python3
"""Combine actual FIR artifacts into an audit CSV; never invent matrix rows.

Discovers runs from run_conditions.csv and merges available pre-placement,
configuration and physical-target fields. The old static 60-run expectation
matrix is intentionally removed. Missing measurements remain blank.
"""
from __future__ import annotations
import argparse, csv, json, re, sys
from pathlib import Path

CORE = ["run_id","configuration_status","job_outcome","last_completed_stage",
"failure_reason","feature_artifact_status","feature_source_file","status_source_file",
"taps","data_width","coeff_width","acc_width","utilization","place_density",
"clock_period","clock_period_ns","frequency_mhz"]

def rows(path):
    try:
        with Path(path).open(newline="",encoding="utf-8-sig") as f:
            return list(csv.DictReader(f))
    except (OSError,csv.Error,UnicodeError): return []
def one(path):
    r=rows(path); return r[0] if r else {}
def read_json(path):
    try:
        x=json.loads(path.read_text(encoding="utf-8"))
        return x if isinstance(x,dict) else None
    except (OSError,json.JSONDecodeError,UnicodeError): return None
def norm(x):
    return re.sub(r"_tr[01]$","",str(x or "").strip())
def num(x):
    try: return float(x) if str(x).strip() else None
    except (TypeError,ValueError): return None

def main():
    p=argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--artifacts",required=True,type=Path)
    p.add_argument("--output",required=True,type=Path)
    # Retained so the current workflow CLI does not break; actual artifacts drive output.
    p.add_argument("--run-mode",choices=("sweep","single"),default="sweep")
    p.add_argument("--single-taps",type=int,default=8)
    p.add_argument("--single-data-width",type=int,default=8)
    p.add_argument("--single-utilization",type=int,default=40)
    p.add_argument("--single-clock-period",type=float,default=10.0)
    p.add_argument("--clock-periods",default="")
    a=p.parse_args()
    if not a.artifacts.is_dir():
        p.error(f"artifact directory does not exist: {a.artifacts}")
    runs={}
    for cp in sorted(a.artifacts.rglob("run_conditions.csv")):
        d=cp.parent; c=one(cp); m=one(d/"fir_features.csv")
        pre=one(d/"preplacement_features.csv"); target=one(d/"physical_targets.csv")
        rid=norm(c.get("run_id") or m.get("run_id") or d.name)
        if not rid: continue
        if rid in runs:
            print(f"ERROR: duplicate run_id {rid}: {runs[rid]['dir']} and {d}",file=sys.stderr)
            return 2
        runs[rid]={"dir":d,"conditions":c,"meta":m,"pre":pre,"targets":target}
    statuses={}; status_paths={}
    for jp in sorted(a.artifacts.rglob("*.json")):
        x=read_json(jp)
        if not x or not any(k in x for k in ("job_outcome","last_completed_stage","failure_reason")): continue
        rid=norm(x.get("run_id") or jp.stem)
        if rid and rid not in statuses: statuses[rid]=x; status_paths[rid]=str(jp)
    out=[]; extras=set()
    for rid,d in sorted(runs.items()):
        c,m,pre,t=d["conditions"],d["meta"],d["pre"],d["targets"]
        s=statuses.get(rid,{})
        if pre and t: state="artifacts_complete"
        elif pre: state="features_present_targets_missing"
        elif t: state="targets_present_features_missing"
        else: state="run_conditions_only"
        period=num(c.get("clock_period_ns") or m.get("clock_period_ns"))
        util=num(c.get("requested_utilization_percent"))
        row={"run_id":c.get("run_id") or m.get("run_id") or rid,
          "configuration_status":state,"job_outcome":s.get("job_outcome",""),
          "last_completed_stage":s.get("last_completed_stage",""),
          "failure_reason":s.get("failure_reason",""),
          "feature_artifact_status":"received" if pre else "missing",
          "feature_source_file":str(d["dir"]/"preplacement_features.csv") if pre else "",
          "status_source_file":status_paths.get(rid,""),
          "taps":m.get("taps",""),"data_width":m.get("data_width",""),
          "coeff_width":m.get("coeff_width",""),"acc_width":m.get("acc_width",""),
          "utilization":util if util is not None else "",
          "place_density":c.get("place_density_target",""),
          "clock_period":period if period is not None else "",
          "clock_period_ns":period if period is not None else "",
          "frequency_mhz":1000.0/period if period and period>0 else "",
          "run_directory":str(d["dir"]),
          "physical_targets_status":"received" if t else "missing"}
        for section in ("conditions","pre","targets"):
            for k,v in d[section].items():
                if k not in row: row[k]=v; extras.add(k)
        out.append(row)
    for rid,s in sorted(statuses.items()):
        if rid in runs: continue
        row={k:"" for k in CORE}
        row.update({"run_id":s.get("run_id",rid),
          "configuration_status":"status_only_no_run_conditions",
          "job_outcome":s.get("job_outcome",""),
          "last_completed_stage":s.get("last_completed_stage",""),
          "failure_reason":s.get("failure_reason",""),
          "feature_artifact_status":"missing","status_source_file":status_paths.get(rid,"")})
        out.append(row)
    if not out:
        print("ERROR: no run folders or status records found.",file=sys.stderr); return 1
    fields=CORE+sorted(extras-set(CORE))
    for r in out:
        for k in r:
            if k not in fields: fields.append(k)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    with a.output.open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction="ignore"); w.writeheader(); w.writerows(out)
    complete=sum(r["configuration_status"]=="artifacts_complete" for r in out)
    print(f"Run folders discovered: {len(runs)}")
    print(f"Status records found: {len(statuses)}")
    print(f"Rows written: {len(out)}")
    print(f"Complete artifact sets: {complete}")
    print(f"Combined CSV: {a.output}")
    return 0

if __name__=="__main__": raise SystemExit(main())
