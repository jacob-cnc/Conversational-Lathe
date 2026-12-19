"""Trace-capture kit: prepare fixtures, run them through the target's
native interpreter (``rs274``), and turn the traces into evidence records.

    python3 -m convlathe.qualify prepare RUN_DIR
    python3 -m convlathe.qualify capture RUN_DIR [--rs274 PATH] [--ini INI | --no-ini]
    python3 -m convlathe.qualify evaluate RUN_DIR [--reviewer NAME]
    python3 -m convlathe.qualify run RUN_DIR ...      (all three)

Run directory layout::

    manifest.json        fixtures, digests, revision; capture adds the build
    ngc/<id>.ngc         posted program exactly as the post wrote it
    traced/<id>.ngc      same program with N<line> on every block
    traced/tool.tbl      zero-offset table for the fixtures' tools
    traces/<id>.canon    raw rs274 output; <id>.stderr beside it
    report.json, report.md
    evidence/<cap>.json  records for docs/build/qualification.md

``evaluate`` refuses when the planner/post code or the posted programs no
longer match the manifest: re-run ``prepare`` and ``capture`` then.
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional

from .. import __version__
from .. import qualification as Q
from ..profiles import get_profile
from . import canon, compare, fixtures as F

KIT_VERSION = 1
CAPS = ("g76", "g33", "g81", "g83", "g73")
DEFAULT_INI = Path.home() / "linuxcnc/configs/industry-cam/industry-cam.ini"
_ROOT = Path(__file__).resolve().parents[2]


def _sha(data) -> str:
    if isinstance(data, str):
        data = data.encode()
    return hashlib.sha256(data).hexdigest()


def _file_sha(p: Path) -> Optional[str]:
    try:
        return _sha(p.read_bytes())
    except OSError:
        return None


def _write(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="ascii", newline="\n") as fh:
        fh.write(text)


def _git_rev() -> dict:
    def g(*a):
        try:
            return subprocess.run(["git", *a], cwd=_ROOT, capture_output=True, text=True,
                                  timeout=10).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return ""
    return {"commit": g("rev-parse", "HEAD") or None,
            "dirty": bool(g("status", "--porcelain", "--", "convlathe")),
            "convlathe": __version__}


def _profile():
    return get_profile("industry-zx")


def _tool_table(built: List[F.Built]) -> str:
    """Zero offsets: the kit traces program coordinates, not the shop's offsets."""
    tools = {}
    for b in built:
        for t in b.tools:
            q = b.profile.orientation_map.get(t.kind, b.profile.orientation_map.get(f"{t.kind}:{t.hand}", 9))
            tools[t.number] = (q, t.description)
    lines = [f"T{n} P{n} X0 Z0 D0 Q{q} ;"
             + (desc or "").encode("ascii", "replace").decode().replace(";", ",")
             + " (qualification kit, zero offsets)"
             for n, (q, desc) in sorted(tools.items())]
    return "\n".join(lines) + "\n"


# ---- prepare ---------------------------------------------------------------

def prepare(run: Path, only: Optional[List[str]] = None, ids: Optional[List[str]] = None) -> dict:
    """``only``: capabilities; ``ids``: fixture ids (a partial run writes
    evidence only if its subset still has positive and negative fixtures)."""
    run = Path(run)
    fxs = F.all_fixtures()
    if only:
        fxs = [f for f in fxs if f.capability in only]
    if ids:
        unknown = set(ids) - {f.id for f in fxs}
        if unknown:
            raise SystemExit("unknown fixture id(s): " + ", ".join(sorted(unknown)))
        fxs = [f for f in fxs if f.id in ids]
    by_id = {f.id: f for f in F.all_fixtures()}
    built, entries, cache = [], [], {}
    for fx in fxs:
        b = F.build(fx, by_id, cache)
        built.append(b)
        _write(run / "ngc" / f"{fx.id}.ngc", b.text)
        traced = canon.number_lines(b.text)
        _write(run / "traced" / f"{fx.id}.ngc", traced)
        blocking = [f"{f.code}: {f.message}" for f in b.plan.findings if f.severity.value == "refuse"]
        if not fx.negative:
            pc = F.planner_combo(b)
            if pc != fx.combo:
                # TC-4: a record must list the combination the planner will ask about
                raise SystemExit(f"{fx.id}: planner combination {pc} differs from the fixture's {fx.combo}")
        entries.append({**fx.to_dict(), "ngc_sha256": _sha(b.text), "traced_sha256": _sha(traced),
                        "cycles": len(F.cycle_moves(b.plan, fx.capability)),
                        "plan_refusals": blocking})
    _write(run / "traced" / "tool.tbl", _tool_table(built))
    prof = _profile()
    man = {
        "kit_version": KIT_VERSION,
        "prepared": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
        "planner_post_revision": _git_rev(),
        "profile": prof.id,
        "profile_digest": Q.profile_digest(prof),
        "code_digest": {c: Q.code_digest(c) for c in CAPS},
        "fixtures": entries,
    }
    _write(run / "manifest.json", json.dumps(man, indent=2))
    return man


# ---- capture ---------------------------------------------------------------

def _run_text(cmd: List[str]) -> Optional[str]:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        return r.stdout.strip() or None if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def controller_build(rs274: str, ini: Optional[Path]) -> dict:
    rp = Path(shutil.which(rs274) or rs274).resolve()
    osr = {}
    try:
        for ln in Path("/etc/os-release").read_text().splitlines():
            if "=" in ln:
                k, v = ln.split("=", 1)
                osr[k] = v.strip('"')
    except OSError:
        pass
    return {
        "linuxcnc_version": _run_text(["linuxcnc_var", "LINUXCNCVERSION"]),
        "dpkg_linuxcnc": _run_text(["dpkg-query", "-W", "-f=${Package} ${Version}\\n",
                                    "linuxcnc-uspace", "linuxcnc"]),
        "rs274": str(rp),
        "rs274_sha256": _file_sha(rp),
        "emc2_home": os.environ.get("EMC2_HOME"),
        "ini": str(ini) if ini else None,
        "ini_sha256": _file_sha(ini) if ini else None,
        "os": osr.get("PRETTY_NAME"),
        "kernel": platform.release(),
        "host": platform.node(),
        "python": platform.python_version(),
    }


def capture(run: Path, rs274: Optional[str] = None, ini: Optional[Path] = None,
            no_ini: bool = False, timeout: float = 60.0) -> dict:
    run = Path(run)
    man = json.loads((run / "manifest.json").read_text())
    rs274 = rs274 or shutil.which("rs274")
    if not rs274:
        raise SystemExit("rs274 not found. Install linuxcnc-uspace, or for a run-in-place build "
                         "run `. <linuxcnc>/scripts/rip-environment` first, or pass --rs274 PATH.")
    if no_ini:
        ini = None
    elif ini is None and DEFAULT_INI.exists():
        ini = DEFAULT_INI
    if ini is not None and not Path(ini).exists():
        raise SystemExit(f"INI file {ini} does not exist (use --no-ini to trace without one)")
    ini = Path(ini).resolve() if ini else None
    tdir = run / "traces"
    tdir.mkdir(exist_ok=True)
    var = run / "traced" / "kit.var"
    results = []
    for fx in man["fixtures"]:
        # a fresh zero parameter file per program: G54 active, no G92
        var.write_text("5220\t1.000000\n", encoding="ascii")
        cmd = [rs274, "-g", "-t", str(run / "traced" / "tool.tbl"), "-v", str(var)]
        if ini:
            cmd += ["-i", str(ini)]
        cmd += [str(run / "traced" / f"{fx['id']}.ngc"), str(tdir / f"{fx['id']}.canon")]
        if sys.executable and rs274.endswith(".py"):
            cmd = [sys.executable] + cmd                # test stand-in
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
            rc, err = r.returncode, (r.stderr or "") + (r.stdout or "")
        except subprocess.TimeoutExpired:
            rc, err = None, f"timed out after {timeout:.0f} s"
        (tdir / f"{fx['id']}.stderr").write_text(err, encoding="utf-8")
        results.append({"id": fx["id"], "returncode": rc,
                        "canon_sha256": _file_sha(tdir / f"{fx['id']}.canon")})
    man["capture"] = {
        "captured": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
        "controller_build": controller_build(rs274, ini),
        "command": " ".join(cmd[:-2]) + " <traced.ngc> <trace.canon>",
        "results": results,
    }
    _write(run / "manifest.json", json.dumps(man, indent=2))
    return man


# ---- evaluate --------------------------------------------------------------

def _evaluate_fixture(b: F.Built, canon_text: str, rc) -> dict:
    fx = b.fixture
    out = {"id": fx.id, "capability": fx.capability, "combo": fx.combo,
           "negative": fx.negative, "note": fx.note, "returncode": rc}
    try:
        ms = canon.motions(canon_text)
    except ValueError as exc:
        out.update(result="error", error=str(exc))
        return out
    lines = b.post.move_lines
    if fx.capability == "g33":
        tm = F.tip_moves(b.plan)
        for mv in tm:
            mv._lines = list(lines.get(mv.move_id, []))
        op = next((r for r in b.plan.ops if r.tool_number), None)
        c = compare.compare_explicit(tm, b.text, ms, b.post.units, tool=getattr(op, "tool_number", None))
        out["cycles"] = [c]
        out["max_dev_mm"] = {"plan_vs_trace": c["max_dev_mm"], "sync": c["max_sync_dev_mm"]}
        if fx.negative:
            out["detected"] = not c["match"]
            out["result"] = "pass" if out["detected"] else "fail"
        else:
            out["result"] = "pass" if c["match"] else "fail"
        return out
    cycles = []
    for mv, prev in F.cycle_moves(b.plan, fx.capability):
        lns = [n for n in lines.get(mv.move_id, [])
               if any(g in b.text.split("\n")[n - 1].split(";")[0].upper() for g in ("G76", "G81", "G83", "G73"))]
        if not lns:
            cycles.append({"move": mv.move_id, "match": False, "error": "cycle has no posted line"})
            continue
        op = next((r for r in b.plan.ops if r.op_id == mv.op_id), None)
        c = compare.compare_cycle(mv, prev, b.text, lns[0], ms, b.post.units, fx.capability != "g76",
                                  tool=getattr(op, "tool_number", None), cycle=(mv.cycle or {}).get("g"))
        c["move"] = mv.move_id
        cycles.append(c)
    out["cycles"] = cycles
    if not cycles:
        out.update(result="error", error="fixture has no cycle to compare")
        return out
    if any("error" in c for c in cycles) or not ms:
        out["result"] = "error"
        out["error"] = next((c["error"] for c in cycles if "error" in c), "empty trace")
    elif fx.negative:
        # the trace must differ from the original plan, and should follow the
        # native model of the changed words
        detected = any(not c["match"] for c in cycles)
        model_ok = all(c.get("words_vs_trace", {}).get("match") for c in cycles)
        out["detected"] = detected
        out["model_follows_changed_words"] = model_ok
        out["result"] = "pass" if detected else "fail"
    else:
        out["model_matches"] = all(c.get("words_vs_trace", {}).get("match") for c in cycles)
        out["max_dev_mm"] = {k: max(c.get(k, {}).get("max_dev_mm", 0.0) for c in cycles)
                             for k in ("plan_vs_words", "words_vs_trace", "plan_vs_trace")}
        out["result"] = "pass" if all(c["match"] for c in cycles) else "fail"
    if rc not in (0, None) and out["result"] == "pass":
        out["note_rc"] = f"rs274 exited {rc}"
    return out


def _scope(results: List[dict]) -> Dict[str, list]:
    """TC-4: the exact passing combinations, never independent per-key lists."""
    combos: List[dict] = []
    for r in results:
        if r.get("result") == "pass" and r["combo"] not in combos:
            combos.append(dict(r["combo"]))
    return {"combinations": combos}


LIMITATIONS = [
    "Interpreter only: rs274 (sai canon) on the target build. Trajectory planning, "
    "spindle synchronisation and motion timing are not exercised (no hardware evidence).",
    "Trace precision is 4 decimals in program units.",
    "Programs ran with a zero-offset tool table and a fresh parameter file (G54, no G92); "
    "canonical coordinates are program coordinates.",
    "The machine's own task/milltask path is not used; it shares the same interpreter library.",
]


def controller_label(cb: dict, given: Optional[str] = None) -> str:
    """The profile's ``controller_build`` the records are tied to (TC-4)."""
    if given:
        return given
    v = cb.get("linuxcnc_version")
    if not v and cb.get("dpkg_linuxcnc"):
        v = cb["dpkg_linuxcnc"].split()[-1]
    return f"LinuxCNC {v}" if v else "LinuxCNC (unknown build)"


def variant_profile(diameter_mode: bool, controller_build: str):
    """The actual profile a record is for: one record per profile digest (TC-4)."""
    import dataclasses
    return dataclasses.replace(_profile(), diameter_mode=diameter_mode, controller_build=controller_build)


CAP_LIMITATIONS = {
    "g33": ["L4: the trace proves each start's passes, order and K ratio. The start phase on the "
            "spindle index (G33 waits for index) is a hardware claim: multi-start needs separately "
            "authorised machine evidence before promotion."],
    "g76": ["Synchronised cutting depends on the spindle encoder: promotion needs machine evidence."],
}


def evaluate(run: Path, reviewer: str = "", strict_code: bool = True,
             controller_build: Optional[str] = None) -> dict:
    run = Path(run)
    man = json.loads((run / "manifest.json").read_text())
    if "capture" not in man:
        raise SystemExit("no capture recorded in this run directory: run `capture` first")
    cur = {c: Q.code_digest(c) for c in CAPS}
    changed = [c for c in man["code_digest"] if man["code_digest"][c] != cur.get(c)]
    if changed and strict_code:
        raise SystemExit("planner/post code changed since `prepare` for " + ", ".join(changed)
                         + ": re-run prepare and capture.")
    prof = _profile()
    if man["profile_digest"] != Q.profile_digest(prof):
        raise SystemExit("machine profile facts changed since `prepare`: re-run prepare and capture.")
    rc_of = {r["id"]: r["returncode"] for r in man["capture"]["results"]}
    by_id = {f.id: f for f in F.all_fixtures()}
    results, cache = [], {}
    for e in man["fixtures"]:
        fx = by_id.get(e["id"])
        if fx is None:
            results.append({"id": e["id"], "capability": e["capability"], "combo": e["combo"],
                            "negative": e.get("negative"), "result": "error",
                            "error": "fixture no longer defined by this kit"})
            continue
        b = F.build(fx, by_id, cache)
        if _sha(b.text) != e["ngc_sha256"]:
            results.append({"id": fx.id, "capability": fx.capability, "combo": fx.combo,
                            "negative": fx.negative, "result": "error",
                            "error": "posted program differs from the one traced"})
            continue
        cp = run / "traces" / f"{fx.id}.canon"
        text = cp.read_text(errors="replace") if cp.exists() else ""
        r = _evaluate_fixture(b, text, rc_of.get(fx.id))
        if not text:
            err = (run / "traces" / f"{fx.id}.stderr")
            r.update(result="error", error="no trace: " + (err.read_text(errors="replace")[-400:]
                                                           if err.exists() else "rs274 wrote nothing"))
        results.append(r)

    cb = man["capture"]["controller_build"]
    label = controller_label(cb, controller_build)
    date = _dt.date.today().isoformat()
    records, summary = [], {}
    (run / "evidence").mkdir(exist_ok=True)
    for old in (run / "evidence").glob("*.json"):
        old.unlink()
    for cap in CAPS:
        for dm in (True, False):
            rs = [r for r in results if r["capability"] == cap and bool(r["combo"]["diameter_mode"]) == dm]
            if not rs:
                continue
            key = f"{cap}-{'g7' if dm else 'g8'}"
            pos = [r for r in rs if not r.get("negative")]
            neg = [r for r in rs if r.get("negative")]
            ok = bool(pos) and bool(neg) and all(r["result"] == "pass" for r in rs)
            summary[key] = {"positive": f"{sum(r['result'] == 'pass' for r in pos)}/{len(pos)}",
                            "negative_detected": f"{sum(r['result'] == 'pass' for r in neg)}/{len(neg)}",
                            "errors": sum(r["result"] == "error" for r in rs),
                            "max_dev_mm": _worst(pos), "verified": ok}
            if not ok:
                continue
            prof = variant_profile(dm, label)
            rec = Q.new_record(
                cap, "verified", prof,
                profile_variant={"id": prof.id, "diameter_mode": dm, "controller_build": label},
                scope=_scope(pos),
                controller_build=cb,
                planner_post_revision=man["planner_post_revision"],
                fixtures=[{"id": r["id"], "negative": r.get("negative"),
                           "ngc_sha256": next(e["ngc_sha256"] for e in man["fixtures"] if e["id"] == r["id"])}
                          for r in rs],
                expected_vs_observed=[_eo(r) for r in rs],
                error_budget_mm=compare.budgets_table(),
                traces=[{"id": c["id"], "path": f"traces/{c['id']}.canon", "sha256": c["canon_sha256"]}
                        for c in man["capture"]["results"] if c["id"] in {r["id"] for r in rs}],
                limitations=list(LIMITATIONS) + CAP_LIMITATIONS.get(cap, []),
                reviewer=reviewer or None,
                date=date,
                machine_evidence=False,
                kit_version=KIT_VERSION,
            )
            if rec["code_digest"] != man["code_digest"][cap]:
                raise SystemExit(f"{cap}: code digest moved during evaluation")
            records.append(rec)
            _write(run / "evidence" / f"{key}.json", json.dumps(rec, indent=2))
    rep = {"evaluated": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
           "controller_build": cb, "summary": summary, "fixtures": results}
    _write(run / "report.json", json.dumps(rep, indent=2))
    _write(run / "report.md", _report_md(man, rep))
    rep["records"] = records
    return rep


def _worst(rs: List[dict]) -> dict:
    out = {"plan_vs_words": 0.0, "words_vs_trace": 0.0, "plan_vs_trace": 0.0}
    for r in rs:
        for k in out:
            out[k] = max(out[k], (r.get("max_dev_mm") or {}).get(k, 0.0))
    return {k: round(v, 6) for k, v in out.items()}


def _eo(r: dict) -> dict:
    out = {"fixture": r["id"], "result": r["result"]}
    if r.get("negative"):
        out["expected"] = "trace differs from the original plan"
        out["observed"] = "differs" if r.get("detected") else "same as plan"
    else:
        out["expected"] = "trace equals the planned expansion"
        d = r.get("max_dev_mm") or {}
        if r["capability"] == "g33":
            c = (r.get("cycles") or [{}])[0]
            out["observed"] = (f"{c.get('moves')} moves, {c.get('passes')} synchronised passes; exact checks pass; "
                               f"plan->trace {d.get('plan_vs_trace', 0):.5f} mm, sync ratio "
                               f"{d.get('sync', 0):.6f} mm/rev")
            return out
        out["observed"] = (f"{len(r.get('cycles', []))} cycle(s); exact checks pass; plan->words "
                           f"{d.get('plan_vs_words', 0):.5f} mm, words->trace {d.get('words_vs_trace', 0):.5f} mm")
    return out


def _report_md(man: dict, rep: dict) -> str:
    cb = rep["controller_build"]
    L = ["# Native trace qualification report", "",
         f"* Evaluated: {rep['evaluated']}",
         f"* LinuxCNC: {cb.get('linuxcnc_version') or cb.get('dpkg_linuxcnc') or 'unknown'}",
         f"* rs274: `{cb.get('rs274')}`", f"* INI: `{cb.get('ini')}`",
         f"* OS / kernel: {cb.get('os')} / {cb.get('kernel')}",
         f"* Code: {man['planner_post_revision'].get('commit')}"
         + (" (uncommitted changes)" if man['planner_post_revision'].get('dirty') else ""), "",
         "Error budgets (TC-3, preliminary): plan -> posted words within one output digit "
         "(0.001 mm / 0.0001 in); posted words -> trace within half a printer digit "
         "(0.00005 in program units). Pass count, move order, "
         "motion type, sync state, tool, compensation and cycle must match exactly.", "",
         "| Capability / profile | Positive pass | Negatives detected | Errors | Worst plan->words | Worst words->trace | Worst plan->trace | Evidence |",
         "|---|---|---|---|---|---|---|---|"]
    for key, s in rep["summary"].items():
        d = s.get("max_dev_mm", {})
        L.append(f"| {key.upper()} | {s['positive']} | {s['negative_detected']} | {s['errors']} | "
                 + (" - | - | " if key.startswith("g33") else
                    f"{d.get('plan_vs_words', 0):.5f} mm | {d.get('words_vs_trace', 0):.5f} mm | ")
                 + f"{d.get('plan_vs_trace', 0):.5f} mm | "
                 + ("`verified` record written" if s["verified"] else "none") + " |")
    bad = [r for r in rep["fixtures"] if r["result"] != "pass"]
    L += ["", f"## Failures and errors ({len(bad)})", ""]
    if not bad:
        L.append("None.")
    for r in bad:
        L.append(f"### {r['id']} ({r['result']})")
        if r.get("error"):
            L.append(f"* {r['error']}")
        for c in r.get("cycles", []):
            if c.get("match") and not r.get("negative"):
                continue
            L.append(f"* line {c.get('line')} `{c.get('text', '')}`")
            if c.get("first_difference") and "plan_vs_trace" not in c:
                L.append(f"  * first difference: {c['first_difference']}")
            for ex in c.get("exact", []):
                L.append(f"  * exact check: {ex}")
            for k, label in (("plan_vs_trace", "plan -> trace"), ("plan_vs_words", "plan -> posted words"),
                             ("words_vs_trace", "posted words -> trace")):
                v = c.get(k) or {}
                if v.get("first_difference") or v.get("error"):
                    L.append(f"  * {label}: {v.get('error') or v['first_difference']}")
            if c.get("start_pose") and not c["start_pose"]["match"]:
                L.append(f"  * start pose plan {c['start_pose']['plan']} observed {c['start_pose']['observed']}")
            if c.get("end_pose_match") is False:
                L.append("  * cycle end pose differs from the plan")
        L.append("")
    return "\n".join(L) + "\n"
