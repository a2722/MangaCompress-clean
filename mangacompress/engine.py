# -*- coding: utf-8 -*-
"""Orchestration: scan -> plan -> process pool -> report."""
import concurrent.futures as cf
import json
import os
import time

from . import config
from .ads import build_report
from .hashing import load_samples, sample_triples
from .imageworker import process_one
from .naming import adopt_original_name
from .planner import build_plan, copy_other, make_dirs, walk_source
from .state import load_rel_set, load_state, source_key, state_key
from .utils import emit_progress, log, stop_requested, wpath


def _default_out(src):
    return src.rstrip("\\/") + config.SUFFIX


def run(args):
    src = os.path.abspath(args.src)
    default_out = _default_out(src)
    out = os.path.abspath(args.out) if args.out else default_out
    adopt = getattr(args, "adopt_original_name", None)
    if adopt is None:
        # CLI default: adopt the original name when no --out was given, or
        # when --out is exactly the default <src>_compressed. A custom --out
        # is an explicit destination, so leave it alone.
        adopt = (not args.out
                 or os.path.normcase(out) == os.path.normcase(default_out))
    if os.path.normcase(src) == os.path.normcase(out):
        raise SystemExit("output folder must differ from source folder")
    if not os.path.isdir(src):
        raise SystemExit(f"source folder not found: {src}")
    os.makedirs(wpath(out), exist_ok=True)

    state_dir = args.state_dir or config.DEFAULT_STATE_DIR
    os.makedirs(wpath(state_dir), exist_ok=True)
    samples_path = args.samples or config.DEFAULT_SAMPLES
    samples = load_samples(samples_path) if args.use_samples else []
    triples = sample_triples(samples)

    key = state_key(src, out, args.max_edge, args.qc, args.qg, triples)
    skey = source_key(src, out)
    state_path = os.path.join(state_dir, f"state_{key}.jsonl")
    skip_path = os.path.join(state_dir, f"ads_skip_{skey}.txt")
    ads_skip = load_rel_set(skip_path)
    state = load_state(state_path)

    log(f"source: {src}")
    log(f"output: {out}")
    log(f"workers: {args.workers}  max_edge: {args.max_edge}  qc/qg: {args.qc}/{args.qg}  "
        f"samples: {len(triples)}  ads: {args.ad_mode}")
    log("scanning ...")

    files = walk_source(src)
    imgs, copies, junk = build_plan(files)
    log(f"found {len(files)} files, {len(imgs)} images "
        f"({sum(f['size'] for f in imgs)/1024**3:.2f} GB), {len(copies)} other, {junk} junk")

    make_dirs([f["rel"] for f in files], out)
    ncopy = copy_other(copies, out)
    if ncopy:
        log(f"non-image files copied: {ncopy}")

    todo, skipped = [], 0
    for f in imgs:
        if f["rel"] in ads_skip:
            skipped += 1
            continue
        st = state.get(f["rel"])
        used = (st or {}).get("out_rel") or f["out_rel"]
        dst = os.path.join(out, used)
        if st and os.path.exists(wpath(dst)) and st.get("out_size") == os.path.getsize(wpath(dst)) \
                and st.get("src_size") == f["size"]:
            skipped += 1
            continue
        todo.append(f)
    log(f"images to process: {len(todo)}  already done/skipped: {skipped}")

    total_bytes = sum(f["size"] for f in todo)
    stats = {"done": 0, "ok": 0, "copy": 0, "fail": 0, "src": 0, "out": 0}
    fails = []
    t0 = time.time()
    jobs = [(f["abs"], os.path.join(out, f["out_rel"]), os.path.join(out, f["out_rel_alt"]),
             f["rel"], f["out_rel"], f["out_rel_alt"], args.max_edge, args.qc, args.qg,
             not args.no_qr, triples, args.dhash_thr, args.phash_thr) for f in todo]

    fh = open(state_path, "a", encoding="utf-8")
    last = [time.time()]

    def on_result(r):
        state[r["rel"]] = r
        stats["done"] += 1
        stats["src"] += r.get("src_size", 0)
        stats["out"] += r.get("out_size", 0)
        stats["ok" if r["status"] == "ok" else ("copy" if r["status"] == "copy" else "fail")] += 1
        if r["status"] == "fail":
            fails.append(r)
        fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        now = time.time()
        if now - last[0] >= 3:
            last[0] = now
            fh.flush()
            el = max(1e-6, now - t0)
            sp = stats["src"] / el / 1024 ** 2
            remain = (total_bytes - stats["src"]) / (stats["src"] / el) if stats["src"] else None
            emit_progress({"done": stats["done"], "total": len(todo),
                           "ok": stats["ok"], "copy": stats["copy"], "fail": stats["fail"],
                           "read_gb": round(stats["src"] / 1024 ** 3, 2),
                           "total_gb": round(total_bytes / 1024 ** 3, 2),
                           "out_gb": round(stats["out"] / 1024 ** 3, 2),
                           "mbps": round(sp, 1),
                           "eta_sec": round(remain, 0) if remain else None})

    if jobs:
        ex = cf.ProcessPoolExecutor(max_workers=max(1, args.workers))
        try:
            for r in ex.map(process_one, jobs, chunksize=2):
                if stop_requested():
                    log("stop requested")
                    break
                on_result(r)
        finally:
            try:
                ex.shutdown(wait=True, cancel_futures=stop_requested())
            except Exception:
                pass
        fh.flush()
    fh.close()

    el = time.time() - t0
    ratio = stats["out"] / stats["src"] if stats["src"] else 0
    log(f"done={stats['done']} ok={stats['ok']} copy={stats['copy']} fail={stats['fail']} "
        f"src={stats['src']/1024**3:.2f}GB out={stats['out']/1024**3:.2f}GB "
        f"ratio={ratio*100:.1f}% elapsed={int(el)}s")
    for r in fails[:10]:
        log(f"  FAIL {r['rel']} :: {r.get('err')}")

    report = ""
    ad_total = acted = 0
    if args.ad_mode != "none":
        # Default: keep the CSV with the source folder, not the output folder.
        report_dir = getattr(args, "report_dir", "") or src
        report, ad_total, acted = build_report(
            state, out, state_dir, skip_path, args, ads_skip,
            report_dir=report_dir)

    backup = ""
    adopt_error = ""
    if (adopt and not stop_requested() and len(todo) > 0
            and stats["fail"] == 0 and stats["done"] == len(todo)
            and os.path.normcase(src) != os.path.normcase(out)):
        try:
            backup, moved_quarantine = adopt_original_name(src, out)
            if backup:
                old_out = out
                out = src
                if report:
                    report_parent = os.path.dirname(os.path.abspath(report))
                    if os.path.normcase(report_parent) == os.path.normcase(src):
                        report = os.path.join(backup, os.path.basename(report))
                log(f"adopted original name: {src} (backup: {backup})")
                if moved_quarantine:
                    log(f"ads quarantine renamed: {moved_quarantine}")
                elif os.path.isdir(wpath(old_out + "_ads_quarantine")):
                    log(f"ads quarantine kept at: {old_out}_ads_quarantine")
        except Exception as exc:
            adopt_error = str(exc)
            log(f"adopt original name failed: {exc}")
    elif adopt and stop_requested():
        log("adopt original name skipped: processing was stopped")
    elif adopt and stats["fail"]:
        log("adopt original name skipped: some pages failed")

    emit_progress({"done": stats["done"], "total": len(todo), "finished": True,
                   "ok": stats["ok"], "copy": stats["copy"], "fail": stats["fail"],
                   "read_gb": round(stats["src"] / 1024 ** 3, 2),
                   "total_gb": round(total_bytes / 1024 ** 3, 2),
                   "out_gb": round(stats["out"] / 1024 ** 3, 2),
                   "report": report, "ad_candidates": ad_total, "ad_acted": acted,
                   "backup": backup, "adopt_error": adopt_error})
    print("DONE " + json.dumps({"out": out, "report": report,
                                "ad_candidates": ad_total, "ad_acted": acted,
                                "fail": stats["fail"], "backup": backup,
                                "adopt_error": adopt_error},
                               ensure_ascii=False), flush=True)
    return 0
