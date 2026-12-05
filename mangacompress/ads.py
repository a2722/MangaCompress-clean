# -*- coding: utf-8 -*-
"""Ad-page report: QR / sample-hash matches / recurring duplicates / blanks."""
import collections
import csv
import os

from .state import add_rel_set
from .utils import log, wpath


def _recurring(state):
    dirs = collections.defaultdict(set)
    count = collections.Counter()
    for o in state.values():
        dh = o.get("dhash")
        if dh:
            count[dh] += 1
            dirs[dh].add(os.path.dirname(o["rel"]))
    return {h for h in count if count[h] >= 3 and len(dirs[h]) >= 2}


def _collect(state, skip_rels=None):
    recurring = _recurring(state)
    rows = []
    for o in state.values():
        if o.get("status") not in ("ok", "copy"):
            continue
        if skip_rels and o["rel"] in skip_rels:
            continue
        reasons = []
        if o.get("qr"):
            reasons.append("QR")
        if o.get("hash_hit"):
            reasons.append(f"hash(d={o.get('hash_d')},p={o.get('hash_p')})")
        if o.get("dhash") in recurring:
            reasons.append("recurring")
        if (o.get("std") or 99) < 5:
            reasons.append("blank")
        if not reasons:
            continue
        rows.append({
            "rel": o["rel"], "out_rel": o.get("out_rel") or o["rel"],
            "reasons": ";".join(reasons), "qr": bool(o.get("qr")),
            "hash_hit": bool(o.get("hash_hit")), "hash_d": o.get("hash_d"),
            "hash_p": o.get("hash_p"), "recurring": o.get("dhash") in recurring,
            "blank": (o.get("std") or 99) < 5, "out_size": o.get("out_size"),
            "action": "",
        })
    rows.sort(key=lambda r: (not r["hash_hit"], not r["qr"], r["rel"]))
    return rows


def _write_csv(path, rows):
    os.makedirs(wpath(os.path.dirname(path)), exist_ok=True)
    with open(wpath(path), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["action", "reasons", "qr", "hash_hit", "hash_d", "hash_p",
                    "recurring", "blank", "out_rel", "rel", "out_size"])
        for r in rows:
            w.writerow([r.get("action", ""), r["reasons"], r["qr"], r["hash_hit"],
                        r["hash_d"], r["hash_p"], r["recurring"], r["blank"],
                        r["out_rel"], r["rel"], r["out_size"]])


def build_report(state, out_root, state_dir, skip_path, args, skip_rels=None,
                 report_dir=None):
    """Write the ad report, optionally move/delete pages.

    ``report_dir`` defaults to ``out_root`` for backward compatibility; the
    engine passes the source folder so the CSV stays with the original.
    Returns (report_path, candidate_count, acted_count).
    """
    rows = _collect(state, skip_rels)
    report = os.path.join(report_dir or out_root, "_ads_report.csv")
    _write_csv(report, rows)

    acted = 0
    if args.ad_mode in ("move", "delete"):
        quar_dir = out_root.rstrip("\\/") + "_ads_quarantine"
        moved_rels = []
        for r in rows:
            if not (r["hash_hit"] or (r["qr"] and args.qr_action)):
                continue
            p = os.path.join(out_root, r["out_rel"])
            try:
                if args.ad_mode == "delete":
                    os.remove(wpath(p))
                    r["action"] = "deleted"
                else:
                    q = os.path.join(quar_dir, r["out_rel"])
                    os.makedirs(wpath(os.path.dirname(q)), exist_ok=True)
                    os.replace(wpath(p), wpath(q))
                    r["action"] = "moved"
                moved_rels.append(r["rel"])
                acted += 1
            except Exception as e:
                r["action"] = f"error: {e}"
        if moved_rels:
            add_rel_set(skip_path, moved_rels)
        _write_csv(report, rows)

    log(f"ad candidates: {len(rows)}  acted: {acted}  mode: {args.ad_mode}")
    return report, len(rows), acted
