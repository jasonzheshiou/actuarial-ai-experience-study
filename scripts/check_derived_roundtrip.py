"""Throwaway check: the real bundle, stored and retrieved from the derived store."""
import sys, time
sys.path.insert(0, ".")
import pandas as pd

from evaluation._store import build_store
from pipeline.helpers._bundle import current_bundle
from pipeline.helpers._cache import AnalysisConfig
from pipeline.insights import _derived
from pipeline.insights.stats import run_all
from pipeline.insights.stats._schema import StatReport
from pipeline.slides.slide_05_statistical_screen._trigger import build_context, identities

status = current_bundle()
store = build_store(str(status.bundle_dir))
cfg = AnalysisConfig.from_store(store)
frames_id = _derived.frames_identity(bundle_dir=str(status.bundle_dir),
                                     fingerprint=status.fingerprint, config=cfg)
print("bundle           :", status.bundle_dir)
print("frames identity  :", frames_id)

t = time.perf_counter()
n = _derived.store_frames(frames_id, store, bundle_dir=str(status.bundle_dir),
                          fingerprint=status.fingerprint, config=cfg)
store_ms = (time.perf_counter() - t) * 1000
print(f"stored           : {n} frames in {store_ms:.0f} ms")

t = time.perf_counter()
back = _derived.load_frames(frames_id)
load_ms = (time.perf_counter() - t) * 1000
frames = {k: v for k, v in store.items() if isinstance(v, pd.DataFrame)}
print(f"retrieved        : {len(back)} frames in {load_ms:.0f} ms "
      f"({len(frames)} computed, {len(store)} store keys)")

bad = []
for name, frame in frames.items():
    got = back.get(name)
    if got is None:
        bad.append(f"{name}: missing")
        continue
    if list(got.columns) != list(frame.columns):
        bad.append(f"{name}: columns {list(frame.columns)} vs {list(got.columns)}")
        continue
    drift = {c: (str(frame[c].dtype), str(got[c].dtype))
             for c in frame.columns if str(frame[c].dtype) != str(got[c].dtype)}
    if drift:
        bad.append(f"{name}: dtype {drift}")
    elif len(got) != len(frame):
        bad.append(f"{name}: {len(frame)} rows vs {len(got)}")
    elif not frame.reset_index(drop=True).equals(got):
        bad.append(f"{name}: values differ")
print("frame fidelity   :", "all identical" if not bad else bad)

ctx = build_context(store)
t = time.perf_counter()
report = run_all(ctx)
run_ms = (time.perf_counter() - t) * 1000
frames_id2, result_id = identities(ctx)
print(f"screen           : {len(report.findings)} findings, {report.tests_run} tests "
      f"in {run_ms:.0f} ms · identity matches the working: {frames_id2 == frames_id}")
_derived.store_result(result_id, report.to_dict(), source=frames_id,
                      scope=str(ctx.scope), factor=str(ctx.factor), run_id=None, ms=run_ms)
def charts(rep):
    return sum(1 for f in rep.findings
               if f.detail is not None and getattr(f.detail, "plot", None))


charts_before = charts(report)
t = time.perf_counter()
payload = _derived.load_result(result_id)
replay_ms = (time.perf_counter() - t) * 1000
replay = StatReport.from_dict(payload)
charts_after = charts(replay)
charts_before = 0
print(f"replay           : {len(replay.findings)} findings, {charts_after}/{charts_before} charts "
      f"in {replay_ms:.1f} ms · key preserved: {replay.key == report.key} "
      f"({replay.key[:10]} vs {report.key[:10]})")
print("counts identical :", replay.counts() == report.counts(), report.counts())
totals = _derived.totals()
print("store totals     :", totals)
