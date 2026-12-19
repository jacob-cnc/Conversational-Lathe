"""Printable HTML setup sheet from a job revision (architecture A11, M11).

Planned facts only: units, datum, stock and stickout where known, operation
order, direct T numbers with a sketch of each tool, critical dimensions,
spindle settings and manual notes. Offline requirements are labelled
*planned*; a controller copy can add current exceptions (``exceptions``).
No offsets or wear appear. The sheet is not required to run the program.
"""

from __future__ import annotations

import html
import math
from typing import List, Optional

from .. import __version__
from ..model.document import Job, ProjectTool
from ..units import Kind, Units, diametral_keys, from_internal, layers_along_x

# UX9: X depths and allowances read as ΔØ / Ø, as on the entry forms.
_CUT_LABELS = (("doc", "DOC"), ("min_doc", "min DOC"), ("leave_radial", "X allow"), ("leave", "X allow"),
               ("leave_axial", "Z allow"), ("first_doc", "first depth"), ("peck", "peck"),
               ("step", "step"), ("leave_floor", "floor allow"), ("leave_wall", "wall allow"))


def _cut_summary(job: Job, op, u: Units) -> str:
    feats = [job.feature(i) for i in op.feature_ids]
    side = feats[0].side if feats and feats[0] is not None else ""
    dd = diametral_keys(op.type, side, op.params)
    out = []
    for key, label in _CUT_LABELS:
        v = op.params.get(key)
        if not isinstance(v, (int, float)) or isinstance(v, bool):
            continue
        if op.type == "rough_contour" and key in ("doc", "leave"):
            out.append(f"{label} {_n(v, u)} (normal)")
        elif key in ("doc", "min_doc") and layers_along_x(op.type, op.params):
            out.append(f"{'Z step' if key == 'doc' else 'min Z step'} {_n(v, u)} (axial)")
        elif key in dd:
            out.append(f"{label} {_n(v, u, Kind.DIAMETRAL_DEPTH)} {'ΔØ' if 'allow' not in label else 'Ø'}")
        else:
            out.append(f"{label} {_n(v, u)}")
    return ", ".join(out) or "-"


def _n(mm: Optional[float], u: Units, kind: Kind = Kind.LENGTH) -> str:
    if mm is None:
        return "-"
    v = from_internal(float(mm), kind, u)
    return f"{v:.{u.decimals}f}"


def _e(s) -> str:
    return html.escape(str(s if s is not None else ""))


def tool_svg(t: ProjectTool, size: int = 90) -> str:
    """Schematic sketch: insert outline and nose, tip direction marked."""
    c = size / 2
    dz, dr = t.tip_dir()
    sx, sy = dz, -dr                      # svg y grows downward
    parts = [f'<svg width="{size}" height="{size}" viewBox="0 0 {size} {size}" '
             f'xmlns="http://www.w3.org/2000/svg">',
             f'<rect x="0.5" y="0.5" width="{size - 1}" height="{size - 1}" fill="none" stroke="#bbb"/>']
    if t.kind in ("groove_od", "groove_id", "groove_face", "part"):
        w = 14
        y = c - 20
        parts.append(f'<rect x="{c - w / 2}" y="{y}" width="{w}" height="40" fill="#ddd" stroke="#333"/>')
    elif t.kind == "drill":
        parts.append(f'<polygon points="{c - 30},{c - 8} {c + 20},{c - 8} {c + 34},{c} {c + 20},{c + 8} '
                     f'{c - 30},{c + 8}" fill="#ddd" stroke="#333"/>')
    else:
        ang = math.radians(t.front_angle or 80) if t.front_angle and t.front_angle < 90 else math.radians(55)
        tip = (c + 28 * sx, c + 28 * sy)
        a = (tip[0] - 40 * sx, tip[1])
        b = (tip[0] - 40 * sx * math.cos(ang) * 0.6, tip[1] - 40 * sy)
        parts.append(f'<polygon points="{tip[0]:.1f},{tip[1]:.1f} {a[0]:.1f},{a[1]:.1f} {b[0]:.1f},{b[1]:.1f}" '
                     f'fill="#ddd" stroke="#333"/>')
        parts.append(f'<circle cx="{tip[0] - 5 * sx:.1f}" cy="{tip[1] - 5 * sy:.1f}" r="4" fill="none" stroke="#c00"/>')
    parts.append(f'<text x="4" y="{size - 5}" font-size="10">T{t.number}</text></svg>')
    return "".join(parts)


def operator_items(job: Job, manual_speed: bool = False) -> dict:
    """Rev 5 R8 (§3 G): what the operator must do by hand, in program order.

    ``notes``: stops, inspection stops and messages with their text;
    ``speeds``: manual spindle changes (only when the profile has a manual
    spindle; an S word is then advisory); ``custom``: custom G-code blocks
    with the units they were written in."""
    from ..planners.manual import EVENT_LABELS, event_record
    notes, speeds, custom = [], [], []
    rpm_now = None
    n = 0
    for op in job.operations:
        if not op.enabled:
            continue
        n += 1
        label = op.name or op.type
        if op.type == "event":
            ev = event_record(op.params or {})
            t = ev.get("type", "")
            text = str(ev.get("text", "") or "").strip()
            if t == "custom":
                custom.append((n, label, text, ev.get("units") or "untagged"))
            elif t in ("stop", "optional_stop", "inspection", "message", "comment"):
                notes.append((n, EVENT_LABELS.get(t, t), text))
            elif t == "spindle" and ev.get("rpm"):
                speeds.append((n, label, ev.get("rpm"), rpm_now))
                rpm_now = ev.get("rpm")
            continue
        rpm = (op.params or {}).get("rpm")
        if manual_speed and isinstance(rpm, (int, float)) and rpm and rpm != rpm_now:
            speeds.append((n, label, rpm, rpm_now))
            rpm_now = rpm
    return {"notes": notes, "speeds": speeds, "custom": custom}


def setup_sheet_html(job: Job, profile=None, plan=None, post_result=None,
                     exceptions: Optional[List[str]] = None, status: str = "",
                     program_path: Optional[str] = None, advisories: Optional[List[str]] = None,
                     revision: Optional[int] = None) -> str:
    """``status`` labels the sheet ("draft" for an explicit draft program);
    ``revision`` is the job revision the program was generated from (defaults
    to the job's); ``advisories`` are differences that do not block output
    (an advisory tool mismatch stays visible here)."""
    u = job.units
    s = job.setup
    from ..model.profile_summary import op_tool_ids
    used: List[int] = []
    for op in job.operations:
        for tid in op_tool_ids(op) if op.enabled else ():
            t = job.tool(tid)
            if t and t.number not in used:
                used.append(t.number)
    rows_ops = []
    for i, op in enumerate([o for o in job.operations if o.enabled], 1):
        ts = [x for x in (job.tool(tid) for tid in op_tool_ids(op)) if x is not None]
        p = op.params
        rpm = p.get("rpm", "")
        feed = p.get("feed")
        rows_ops.append(
            f"<tr><td>{i}</td><td>{_e(op.name or op.type)}</td><td>{_e(op.type)}</td>"
            f"<td>{' / '.join('T' + str(x.number) for x in ts) or '-'}</td><td>{_e(rpm)}</td>"
            f"<td>{_n(feed, u, Kind.FEED_PER_REV) if feed is not None else '-'}</td>"
            f"<td>{_e(_cut_summary(job, op, u))}</td></tr>")
    rows_tools = []
    for n in used:
        t = job.tool_by_number(n)
        rows_tools.append(
            f"<tr><td>{tool_svg(t)}</td><td>T{t.number}</td><td>{_e(t.description)}"
            + (" <b>(assumed template: check the installed tool)</b>" if t.assumed else "") + "</td>"
            f"<td>{_e(t.kind)} / {_e(t.hand)}</td><td>{_e(t.insert)}</td>"
            f"<td>{_n(t.nose_radius, u, Kind.RADIUS)}</td>"
            f"<td>{_n(t.width, u) if t.width else '-'}</td>"
            f"<td>{'Q' + str(t.orientation) if t.orientation is not None else '-'}</td></tr>")
    stock = []
    if s.blank:
        b = s.blank
        stock.append(f"Blank: OD {_n(b.get('d_outer'), u, Kind.DIAMETER)}"
                     + (f", ID {_n(b.get('d_inner'), u, Kind.DIAMETER)}" if b.get("d_inner") else "")
                     + f", Z {_n(b.get('z_front'), u)} to {_n(b.get('z_back'), u)}")
        if b.get("z_front") is not None and b.get("z_back") is not None:
            stock.append(f"Stickout from the held side: {_n(b['z_front'] - b['z_back'], u)}")
    for st in s.stock:
        stock.append(f"Stock {_e(st.get('kind', '').upper())} D {_n(st.get('d'), u, Kind.DIAMETER)}, "
                     f"Z {_n(st.get('z_front'), u)} to {_n(st.get('z_back'), u)}")
    if not stock:
        stock.append("Stock not declared")
    dims = []
    from ..threads.pd_target import relief_state
    from ..threads.resolve import resolve_thread
    for f in job.features:
        rt = resolve_thread(job, f) if f.kind == "thread" else None
        pd_thread = rt is not None and rt.pd_target is not None
        skip = set()
        if pd_thread:                 # T7: the resolved finished root, never a saved one
            skip = {"d_root", "pd_target"}
            root = (_n(rt.final_root, u, Kind.DIAMETER) if rt.final_root is not None
                    else f"<b>unresolved</b> ({_e(rt.status.replace('_', ' '))})")
            dims.append(f"<li>{_e(f.name or f.id)} PD target: {_n(rt.pd_target, u, Kind.DIAMETER)}, "
                        f"finished root with the final tool: {root}</li>")
        if f.kind == "groove" and (f.params or {}).get("relief_for"):
            skip = {"d_floor"}
            rf, why = relief_state(job, f)
            dims.append(f"<li>{_e(f.name or f.id)} relief floor (thread root - clearance): "
                        + (_n(rf, u, Kind.DIAMETER) if rf is not None else f"<b>unresolved</b> ({_e(why)})")
                        + "</li>")
        for k, v in f.params.items():
            if k in skip:
                continue
            if isinstance(v, (int, float)) and (k.startswith(("d", "z", "pitch", "width", "depth"))):
                kind = Kind.DIAMETER if k.startswith("d") else Kind.LENGTH
                dims.append(f"<li>{_e(f.name or f.id)} {_e(k)}: {_n(v, u, kind)}</li>")
    notes = job.metadata.get("notes") or []
    if isinstance(notes, str):
        notes = [notes]
    manual = bool(profile is not None and profile.spindle.get("manual_speed"))
    items = operator_items(job, manual)
    for n, kind, text in items["notes"]:
        notes.append(f"Op {n} · {kind}" + (f": {text}" if text else ""))
    spindle = ""
    if manual:
        spindle = "<p><b>Manual spindle:</b> set each speed by hand; S words are advisory.</p>"
    speed_rows = "".join(
        f"<tr><td>{n}</td><td>{_e(label)}</td><td>{_e(prev) if prev else 'start'}</td><td><b>{_e(rpm)}</b></td></tr>"
        for n, label, rpm, prev in items["speeds"])
    custom_rows = "".join(
        f"<tr><td>{n}</td><td>{_e(label)}</td><td>{_e(units)}</td><td><pre>{_e(text)}</pre></td></tr>"
        for n, label, text, units in items["custom"])
    rev = job.revision if revision is None else revision
    draft = status.lower() == "draft"
    state = (f"<p class='draft'><b>DRAFT</b>: this program was written as an explicit draft; "
             "checks did not clear it for the machine.</p>" if draft else "")
    where = f"<p>Program file: <code>{_e(program_path)}</code></p>" if program_path else ""
    adv = ""
    if advisories:
        adv = ("<h2>Advisory differences (do not block output)</h2><ul>"
               + "".join(f"<li>{_e(a)}</li>" for a in advisories) + "</ul>")
    prog = ""
    if post_result is not None:
        prog = (f"<p>Program digest <code>{post_result.digest[:16]}</code>, "
                f"{len(post_result.text.splitlines())} lines, units {post_result.units.value}.</p>")
    exc = ""
    if exceptions:
        exc = "<h2>Current exceptions (controller copy)</h2><ul>" + "".join(
            f"<li>{_e(x)}</li>" for x in exceptions) + "</ul>"
    css = ("body{font-family:sans-serif;margin:16px;font-size:12px}"
           "table{border-collapse:collapse;width:100%;margin-bottom:12px}"
           "td,th{border:1px solid #999;padding:3px 6px;text-align:left;vertical-align:middle}"
           "h1{font-size:18px}h2{font-size:14px;margin-top:16px}.tag{color:#666}"
           ".draft{border:2px solid #b45309;padding:4px 8px;color:#b45309}pre{margin:0}"
           "@media print{body{margin:0}}")
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Setup sheet - {_e(job.name)}</title>
<style>{css}</style></head><body>
<h1>Setup sheet: {_e(job.name)} <span class="tag">({'draft' if draft else 'planned'}, revision {rev})</span></h1>
{state}<p>Units {u.value} &middot; machine {_e(job.machine)} &middot; datum {_e(s.work_offset)}
 &middot; held side {_e(s.held_side)} &middot; Conversational Lathe {__version__}</p>
{spindle}{prog}{where}
<h2>Stock</h2><ul>{''.join(f'<li>{_e(x)}</li>' for x in stock)}</ul>
<h2>Operations</h2>
<table><tr><th>#</th><th>Name</th><th>Type</th><th>Tool</th><th>RPM</th><th>Feed/rev</th><th>Cut</th></tr>
{''.join(rows_ops)}</table>
<h2>Tools (planned, direct T numbers, in use order)</h2>
<table><tr><th>Sketch</th><th>T</th><th>Description</th><th>Kind</th><th>Insert</th><th>Nose R</th>
<th>Width</th><th>Q</th></tr>{''.join(rows_tools)}</table>
{('<h2>Manual spindle speeds</h2><table><tr><th>Before op</th><th>Name</th><th>From</th><th>Set RPM</th></tr>' + speed_rows + '</table>') if speed_rows else ''}
{('<h2>Custom G-code blocks (review before running)</h2><table><tr><th>Op</th><th>Name</th><th>Units</th><th>Block</th></tr>' + custom_rows + '</table>') if custom_rows else ''}
<h2>Critical dimensions</h2><ul>{''.join(dims) or '<li>none recorded</li>'}</ul>
<h2>Notes</h2><ul>{''.join(f'<li>{_e(n)}</li>' for n in notes) or '<li>none</li>'}</ul>
{adv}{exc}
</body></html>
"""
