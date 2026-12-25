"""Rebuild portable assertions from archived benchmark instances. Run from any directory."""
import gzip
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
LEGACY = ROOT/"code/joint_repair"
BASE = ROOT/"data/base_reference"


def digest(v):
    return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(",",":")).encode()).hexdigest()


def main():
    sys.path.insert(0,str(LEGACY))
    import engine
    from study_equivalence_structure_20261011 import designed_instances
    inputs, cases, frozen, recorded, source_hashes, states, commits = {},{},{},{},{},{},{}
    def load(path):
        raw = path.read_bytes()
        source_hashes[str(path.relative_to(ROOT))] = hashlib.sha256(raw).hexdigest()
        return json.loads(raw)
    for p in sorted((BASE/"inputs").glob("instance_*.json")):
        instance = inputs[p.name] = load(p)
        states[p.name] = [digest(engine.simulate(instance,until=t)) for t in
                          (0.,instance["trigger_time"],None)]
        s = engine.simulate(instance,until=instance["trigger_time"])
        pending = sorted(set(s["plan"])-set(s["started"]))
        commits[p.name] = []
        for i in [None,min(s["started"])]+pending[-1:]:
            proposal = dict(s["plan"])
            if i is not None:
                proposal[i] = dict(proposal[i],priority=-100.)
            commits[p.name].append([i,digest(engine.commit(instance,s,proposal,1.))])
    for source,directory in (("bounded","old_edge_barrier_holdout_20261006_v2"),
                             ("sequential","ordinary_cover_greedy_holdout_20261007_v3")):
        for r in load(BASE/"frozen"/directory/"rows.json"):
            name = r["instance_file"]
            case = source+"/"+name
            assert source_hashes[str((BASE/"inputs"/name).relative_to(ROOT))]==r["instance_sha256"]
            assert cases.setdefault(case,r["candidate"])==r["candidate"]
            item = {k:r[k] for k in ("status","locks","makespan","unfinished_at_deadline","initial_changed_started",
                       "activation_changed_started","window_changed_started","prepare_changed_started","lease_messages","query_messages")}
            item.update(trace_sha256=digest(r["final_state"]["events"]),deadline_events_sha256=digest(r["deadline_state"]["events"]),
                        RT_acct=r["lease_resource_time"],messages=r["total_messages"])
            frozen.setdefault(case,[]).append([r["latency"],r["schedule"],r["method"],item])
    for r in load(BASE/"recorded/rows.json"):
        item = {k:v for k,v in r.items() if k not in ("source","instance","method","latency","schedule","events")}
        assert digest(r["events"])==item["trace_sha256"]
        recorded.setdefault(r["source"]+"/"+r["instance"],[]).append([r["latency"],r["schedule"],r["method"],item])
    for p in (LEGACY/"engine.py",LEGACY/"study_equivalence_structure_20261011.py"):
        source_hashes[str(p.relative_to(ROOT))] = hashlib.sha256(p.read_bytes()).hexdigest()
    obj = dict(inputs=inputs,candidates=cases,frozen=frozen,recorded=recorded,states=states,commits=commits,
               structural=designed_instances(),source_sha256=source_hashes)
    raw = json.dumps(obj,sort_keys=True,separators=(",",":")).encode()
    (HERE/"legacy_reference.json.gz").write_bytes(gzip.compress(raw,mtime=0))


if __name__=="__main__":
    main()

