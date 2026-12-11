"""M2 acceptance, step 2.2: stage 0 - survey of the machine share and the job plan (engine/stages/survey.py).
Standard library only, no job is started: every machine state is synthetic (a resources file, a meminfo file and
busy fractions given by the test).

Kickoff B.0: "survey the machine, read my resource file, plan parallel jobs within memory"; rule 5: at most 4
cores, memory cap of the share, wait when free memory is below the floor.

Job-plan rule (docs/METHODS.md section 9): first-fit decreasing.  Jobs are sorted by memory (largest first; ties
by more cores, then by name) and each is put into the first wave (a set of jobs that run at the same time) in which
the memory sum stays within the cap and the core sum within the number of cores; otherwise a new wave is opened.
For one resource the number of waves is at most 11/9 OPT + 6/9 (Dosa 2007, doi:10.1007/978-3-540-74450-4_1).
"""
import itertools
import random
import unittest

from _m2util import api, tmpdir, write_meminfo, write_resources

GIB = 1 << 30
MIB = 1 << 20
SEED = 20261211


def reference_ffd(jobs, n_cores, cap):
    """The test's own first-fit decreasing."""
    waves = []
    for j in sorted(jobs, key=lambda j: (-j["mem_bytes"], -j["cores"], j["name"])):
        for w in waves:
            if sum(x["mem_bytes"] for x in w) + j["mem_bytes"] <= cap and sum(x["cores"] for x in w) + j["cores"] <= n_cores:
                w.append(j)
                break
        else:
            waves.append([j])
    return [[j["name"] for j in w] for w in waves]


def optimum_waves(sizes, cap):
    """Smallest number of bins for a few items, by trying every assignment (exact)."""
    sizes = sorted(sizes, reverse=True)
    best = len(sizes)

    def place(i, bins):
        nonlocal best
        if len(bins) >= best:
            return
        if i == len(sizes):
            best = len(bins)
            return
        seen = set()
        for b in range(len(bins)):
            if bins[b] + sizes[i] <= cap and bins[b] not in seen:
                seen.add(bins[b])
                bins[b] += sizes[i]
                place(i + 1, bins)
                bins[b] -= sizes[i]
        bins.append(sizes[i])
        place(i + 1, bins)
        bins.pop()

    place(0, [])
    return best


def random_jobs(rng, n, cap, max_cores=2):
    return [{"name": f"job{i:02d}", "mem_bytes": rng.randrange(64 * MIB, cap + 1, MIB), "cores": rng.randint(1, max_cores),
             "cpu_seconds": rng.randint(1, 100)} for i in range(n)]


class TestJobPlan(unittest.TestCase):
    def plan(self, jobs, n_cores, cap):
        return api("stages.survey").plan_jobs(jobs, n_cores=n_cores, max_total_mem_bytes=cap)

    def test_plan_never_exceeds_the_cap_or_the_cores(self):
        rng = random.Random(SEED)
        for trial in range(60):
            cap = rng.choice([1, 2, 3, 6]) * GIB
            n_cores = rng.randint(2, 4)
            jobs = random_jobs(rng, rng.randint(1, 14), cap)
            by_name = {j["name"]: j for j in jobs}
            p = self.plan(jobs, n_cores, cap)
            names = list(itertools.chain.from_iterable(p["waves"]))
            self.assertEqual(sorted(names), sorted(by_name), trial)                 # every job exactly once
            self.assertEqual(p["n_waves"], len(p["waves"]))
            for w, mem, cores in zip(p["waves"], p["wave_mem_bytes"], p["wave_cores"]):
                self.assertTrue(w)
                self.assertEqual(mem, sum(by_name[n]["mem_bytes"] for n in w))
                self.assertEqual(cores, sum(by_name[n]["cores"] for n in w))
                self.assertLessEqual(mem, cap, trial)
                self.assertLessEqual(cores, n_cores, trial)

    def test_plan_is_first_fit_decreasing(self):
        rng = random.Random(SEED + 1)
        for trial in range(40):
            cap = rng.choice([1, 3]) * GIB
            n_cores = rng.randint(2, 4)
            jobs = random_jobs(rng, rng.randint(1, 12), cap)
            self.assertEqual(self.plan(jobs, n_cores, cap)["waves"], reference_ffd(jobs, n_cores, cap), trial)
            shuffled = jobs[:]
            rng.shuffle(shuffled)                                                    # the order given does not matter
            self.assertEqual(self.plan(shuffled, n_cores, cap)["waves"], reference_ffd(jobs, n_cores, cap), trial)

    def test_number_of_waves_against_the_optimum(self):
        # One resource only: every job needs more than a fifth of the cap, so at most 4 fit together and the limit of
        # 4 one-core jobs per wave never binds.  Then FFD <= 11/9 OPT + 6/9 (Dosa 2007) must hold.
        rng = random.Random(SEED + 2)
        cap = 3 * GIB
        for trial in range(40):
            n = rng.randint(2, 9)
            jobs = [{"name": f"j{i}", "mem_bytes": rng.randrange(cap // 5 + MIB, cap + 1, MIB), "cores": 1,
                     "cpu_seconds": 10} for i in range(n)]
            opt = optimum_waves([j["mem_bytes"] for j in jobs], cap)
            got = self.plan(jobs, 4, cap)["n_waves"]
            self.assertGreaterEqual(got, opt, trial)
            self.assertLessEqual(9 * got, 11 * opt + 6, (trial, got, opt))

    def test_a_job_that_can_never_run_is_refused(self):
        LimitError = api("limits").LimitError
        ok = {"name": "a", "mem_bytes": GIB, "cores": 1, "cpu_seconds": 5}
        for bad_jobs, n_cores, cap in (([dict(ok, mem_bytes=3 * GIB + 1)], 3, 3 * GIB),       # more than the cap
                                       ([dict(ok, cores=4)], 3, 3 * GIB),                      # more cores than the share
                                       ([ok, dict(ok)], 3, 3 * GIB),                           # the same name twice
                                       ([dict(ok, mem_bytes=0)], 3, 3 * GIB),
                                       ([dict(ok, cores=0)], 3, 3 * GIB),
                                       ([dict(ok, mem_bytes=1.5 * GIB)], 3, 3 * GIB),          # bytes are integers
                                       ([{"name": "a", "cores": 1}], 3, 3 * GIB),
                                       ([ok], 5, 3 * GIB),                                     # never more than 4 cores
                                       ([ok], 0, 3 * GIB)):
            with self.assertRaises(LimitError, msg=repr((bad_jobs, n_cores, cap))):
                self.plan(bad_jobs, n_cores, cap)
        self.assertEqual(self.plan([], 3, 3 * GIB)["waves"], [])
        self.assertEqual(self.plan([dict(ok, mem_bytes=3 * GIB)], 3, 3 * GIB)["waves"], [["a"]])   # exactly the cap fits


class TestStageZero(unittest.TestCase):
    JOBS = [{"name": "big", "mem_bytes": 2 * GIB, "cores": 1, "cpu_seconds": 30},
            {"name": "mid", "mem_bytes": GIB, "cores": 1, "cpu_seconds": 30},
            {"name": "small", "mem_bytes": 512 * MIB, "cores": 1, "cpu_seconds": 30}]

    def share(self, cores="2-4", cap_gib=3, available=20 * GIB, floor_gib=4):
        tmp = tmpdir(self)
        res = write_resources(tmp / "resources.json", cores, max_total_mem_gib=cap_gib, min_free_mem_gib=floor_gib)
        return str(res), write_meminfo(tmp / "meminfo", available)

    def stage0(self, busy, running_bytes=0, **share):
        # running_bytes is given: under the 2-minute wrapper this very test counts as a running conductor job
        res, mem = self.share(**share)
        return api("stages.survey").stage0(self.JOBS, resources=res, meminfo_path=mem, busy_fraction=busy,
                                           running_bytes=running_bytes)

    def test_plan_on_an_idle_share(self):
        out = self.stage0({2: 0.02, 3: 0.05, 4: 0.01})
        self.assertEqual(out["status"], "DONE", out)
        s = out["survey"]
        self.assertEqual(s["share"]["cores"], [2, 3, 4])
        self.assertEqual(s["share"]["max_total_mem_bytes"], 3 * GIB)
        self.assertEqual(sorted(s["idle_cores"]), [2, 3, 4])
        self.assertEqual(s["mem_available_bytes"], 20 * GIB)
        self.assertEqual(s["state"], "READY")
        self.assertEqual(out["plan"]["waves"], reference_ffd(self.JOBS, 3, 3 * GIB))
        self.assertEqual(out["plan"]["waves"], [["big", "mid"], ["small"]])

    def test_the_cap_and_the_cores_come_from_the_file(self):
        out = self.stage0({2: 0.0, 3: 0.0, 4: 0.0}, cap_gib=2)
        self.assertEqual(out["plan"]["waves"], reference_ffd(self.JOBS, 3, 2 * GIB))
        self.assertTrue(all(m <= 2 * GIB for m in out["plan"]["wave_mem_bytes"]))
        out = self.stage0({2: 0.0, 3: 0.0, 4: 0.0}, cap_gib=64)                    # the file can only tighten: 6 GiB
        self.assertEqual(out["survey"]["share"]["max_total_mem_bytes"], api("limits").MAX_TOTAL_MEM_BYTES)
        out = self.stage0({7: 0.0}, cores="7", cap_gib=3)                           # one core: one job per wave
        self.assertEqual(out["plan"]["waves"], [["big"], ["mid"], ["small"]])
        out = self.stage0({2: 0.0, 18: 0.0, 19: 0.0}, cores="2,18-19")              # cores 18-19 are never used
        self.assertEqual(out["survey"]["share"]["cores"], [2])

    def test_busy_cores_are_not_planned_on(self):
        out = self.stage0({2: 0.97, 3: 0.03, 4: 0.26})                              # idle means below 0.25
        self.assertEqual(out["status"], "DONE")
        self.assertEqual(out["survey"]["idle_cores"], [3])
        self.assertEqual(out["plan"]["waves"], [["big"], ["mid"], ["small"]])
        self.assertTrue(all(c <= 1 for c in out["plan"]["wave_cores"]))

    def test_refuses_on_a_busy_share(self):
        out = self.stage0({2: 0.9, 3: 1.0, 4: 0.5})
        self.assertEqual(out["status"], "WAIT")
        self.assertIsNone(out["plan"])
        self.assertTrue(out["why"].startswith("MACHINE BUSY"), out["why"])
        self.assertEqual(out["survey"]["state"], "BUSY")
        out = self.stage0({2: 0.0, 3: 0.0, 4: 0.0}, available=4 * GIB - 1)          # free memory below the floor
        self.assertEqual(out["status"], "WAIT")
        self.assertIsNone(out["plan"])
        self.assertTrue(out["why"].startswith("MACHINE BUSY"), out["why"])
        out = self.stage0({2: 0.0, 3: 0.0, 4: 0.0}, available=4 * GIB + 3 * GIB)    # floor + the largest wave: admitted
        self.assertEqual(out["status"], "DONE")
        out = self.stage0({2: 0.0, 3: 0.0, 4: 0.0}, available=4 * GIB + 3 * GIB - 1)  # the largest wave would dip below
        self.assertEqual(out["status"], "WAIT")

    def test_jobs_already_running_take_their_part_of_the_cap(self):
        """The cap holds for the sum over all conductor jobs (kickoff rule 5), so the plan is made within what the
        jobs already running leave free; a job that does not fit into that waits, it is not a refusal for ever."""
        idle = {2: 0.0, 3: 0.0, 4: 0.0}
        out = self.stage0(idle, running_bytes=1)
        self.assertEqual(out["status"], "DONE")
        self.assertEqual(out["survey"]["running_job_bytes"], 1)
        self.assertEqual(out["survey"]["cap_left_bytes"], 3 * GIB - 1)
        self.assertEqual(out["plan"]["waves"], reference_ffd(self.JOBS, 3, 3 * GIB - 1))
        self.assertNotEqual(out["plan"]["waves"], reference_ffd(self.JOBS, 3, 3 * GIB))    # premise: the byte matters
        out = self.stage0(idle, running_bytes=GIB + 1)                              # "big" (2 GiB) cannot start now
        self.assertEqual(out["status"], "WAIT")
        self.assertIsNone(out["plan"])
        self.assertTrue(out["why"].startswith("MACHINE BUSY"), out["why"])
        self.assertIn("big", out["why"])

    def test_job_too_large_for_the_share_is_refused_not_planned(self):
        res, mem = self.share(cap_gib=1)
        with self.assertRaises(api("limits").LimitError):
            api("stages.survey").stage0(self.JOBS, resources=res, meminfo_path=mem, busy_fraction={2: 0.0, 3: 0.0, 4: 0.0},
                                        running_bytes=0)

    def test_unreadable_share_refuses(self):
        tmp = tmpdir(self)
        with self.assertRaises(api("limits").LimitError):
            api("stages.survey").stage0(self.JOBS, resources=str(tmp / "absent.json"),
                                        meminfo_path=write_meminfo(tmp / "meminfo", 20 * GIB),
                                        busy_fraction={2: 0.0}, running_bytes=0)


if __name__ == "__main__":
    unittest.main()
