"""Write or strictly verify the entire deliverable directory, excluding the manifest itself."""
import argparse
import hashlib
import json
from pathlib import Path


def walk(root):
    paths=sorted(p for p in root.rglob('*') if p.is_file() and p!=root/'manifest_sha256.json')
    return {str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('directory',type=Path)
    parser.add_argument('--write',action='store_true')
    opt=parser.parse_args()
    actual=walk(opt.directory)
    path=opt.directory/'manifest_sha256.json'
    if opt.write:
        path.write_text(json.dumps(actual,ensure_ascii=False,indent=2)+'\n')
    expected=json.loads(path.read_text())
    missing=sorted(expected.keys()-actual.keys())
    extra=sorted(actual.keys()-expected.keys())
    bad=[k for k in expected.keys()&actual.keys() if expected[k]!=actual[k]]
    print(json.dumps(dict(files=len(expected),missing=missing,extra=extra,bad=bad)))
    if missing or extra or bad:
        raise SystemExit(1)
if __name__=='__main__':
    main()
