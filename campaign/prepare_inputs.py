from pathlib import Path
import hashlib
import json
import sys
from fapr.run_experiments import dump

def assemble(root):
    cases, sources = {}, {}
    def read(path):
        payload = path.read_bytes()
        sources[str(path.relative_to(root))] = hashlib.sha256(payload).hexdigest()
        return json.loads(payload)
    for row in read(root/'cross_latency/data/candidates.json'):
        name = row['instance']
        path = root/'base_20261011/inputs'/name
        instance = read(path)
        candidate = {int(k):v for k,v in row['candidate'].items()}
        assert sources[str(path.relative_to(root))] == row['instance_sha256']
        assert hashlib.sha256(json.dumps(candidate,sort_keys=True).encode()).hexdigest() == row['candidate_sha256']
        key = 'original-'+row['source']+'-'+Path(name).stem
        cases[key] = dict(instance=instance,candidate=candidate,cohort='original')
    assert len(cases)==48
    return dict(cases=cases,source_sha256=sources)

if __name__=='__main__':
    dump(Path(sys.argv[2]), assemble(Path(sys.argv[1])))
