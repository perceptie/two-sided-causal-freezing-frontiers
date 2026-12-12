from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
from fapr.run_experiments import dump

ROOT = Path('results')
SOURCE_CANDIDATES = Path(__file__).resolve().parents[1] / 'data' / 'source_candidates.json'

def source_cases():
    return json.loads(SOURCE_CANDIDATES.read_text(encoding='utf-8'))['cases']

def managed_map(fn, jobs, workers):
    with ProcessPoolExecutor(max_workers=workers) as pool:
        yield from pool.map(fn, jobs)
