"""WF-172 diagnosis: wall time of the installed `h selftest`, alone and with N concurrent copies."""
import sys, time, subprocess, unittest
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, "tests")
from bench_harness_support import scratch_install

class C(unittest.TestCase):
    def runTest(self): pass

def timed(repo):
    t = time.monotonic()
    p = subprocess.run([sys.executable, ".harness/bin/h", "selftest"], cwd=repo, capture_output=True, text=True)
    return round(time.monotonic() - t, 1), p.returncode

n = int(sys.argv[1])
case = C()
repos = [scratch_install(case) for _ in range(max(n, 1))]
if n <= 1:
    print("alone:", timed(repos[0]), flush=True)
else:
    with ThreadPoolExecutor(n) as ex:
        print(f"{n} concurrent:", list(ex.map(timed, repos)), flush=True)
case.doCleanups()
