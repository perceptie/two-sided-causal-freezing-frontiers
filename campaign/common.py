from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from fapr.run_experiments import dump

ROOT = Path('results')

def managed_map(fn, jobs, workers):
    with ProcessPoolExecutor(max_workers=workers) as pool:
        yield from pool.map(fn, jobs)
