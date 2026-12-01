"""Generate a realistic Before -> After example screenshot for sheetwrap.

1. Draws a plain, gridless TBC-style Plan View screenshot (drill-hole offset
   check against a design wall face — nothing TBC can't produce on its own).
2. Runs ``python -m sheetwrap build`` on that PNG with a matching synthetic
   RoadXML (.rxl) alignment and TBC point-to-surface check CSV so station,
   offset, elevation, and end-of-view references are computed automatically.
3. Stitches the raw input PNG (left) and the wrapped 11x17 title-blocked PDF
   page (right) into ``docs/sheetwrap_example.png``.

Uses strictly made-up local coordinates (N ~ 1000, E ~ 2000, Z ~ 152) and
synthetic project metadata.

Usage::

    python examples/make_example.py
"""
from __future__ import annotations

import csv
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pymupdf
from PIL import Image, ImageDraw, ImageFont

REPO = Path(__file__).resolve().parents[1]
DOCS = REPO / "docs"


def _make_logo_svg(path: Path) -> Path:
    svg = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 260 52" width="260" height="52">
  <rect x="2" y="6" width="40" height="40" rx="6" fill="#1b365d"/>
  <polygon points="10,36 22,14 34,36" fill="none" stroke="#f0a830" stroke-width="3.2" stroke-linejoin="round"/>
  <circle cx="22" cy="28" r="3" fill="#ffffff"/>
  <text x="52" y="25" font-family="Helvetica, Arial, sans-serif" font-size="16" font-weight="bold" fill="#1b365d">NORTHSTAR</text>
  <text x="52" y="42" font-family="Helvetica, Arial, sans-serif" font-size="10.5" letter-spacing="1.8" fill="#5c6f84">CIVIL SURVEYING</text>
</svg>
"""
    path.write_text(svg, encoding="utf-8")
    return path


def _write_rxl(path: Path, n0: float, e0: float, length: float = 45.0, z0: float = 148.0) -> None:
    # Simple straight alignment running due East (Azimuth = 90 deg) so plan view is horizontal
    # End coordinate: N = n0, E = e0 + length
    xml = (
        f'<?xml version="1.0"?><TrimbleRoad version="6.4"><Name>CHANNEL-CL</Name>'
        f'<HorizontalAlignment><StartStation>0</StartStation>'
        f'<Straight><StartStation>0</StartStation><StartAzimuth>90</StartAzimuth>'
        f'<StartCoordinate><North>{n0:.3f}</North><East>{e0:.3f}</East></StartCoordinate>'
        f'<Length>{length:.3f}</Length>'
        f'<EndCoordinate><North>{n0:.3f}</North><East>{e0 + length:.3f}</East></EndCoordinate>'
        f'</Straight></HorizontalAlignment>'
        f'<VerticalAlignment>'
        f'<VerticalPoint><KeyinMethod>VPI</KeyinMethod><IntersectionPoint><Station>0</Station><Elevation>{z0}</Elevation></IntersectionPoint></VerticalPoint>'
        f'<VerticalPoint><KeyinMethod>VPI</KeyinMethod><IntersectionPoint><Station>{length}</Station><Elevation>{z0}</Elevation></IntersectionPoint></VerticalPoint>'
        f'</VerticalAlignment></TrimbleRoad>'
    )
    path.write_text(xml, encoding="utf-8")


def _make_raw_tbc_plan_view(png_path: Path, holes: list[dict], n0: float, e0: float) -> None:
    """Render a plain, gridless TBC-style Plan View viewport screenshot."""
    fig, ax = plt.subplots(figsize=(10.5, 6.6), dpi=160)
    fig.patch.set_facecolor("#ffffff")
    ax.set_facecolor("#fafafa")

    # Alignment centerline (offset 0 -> N = n0)
    e_cl = np.linspace(e0 + 4.0, e0 + 38.0, 200)
    n_cl = np.full_like(e_cl, n0)
    ax.plot(e_cl, n_cl, color="#64748b", lw=1.0, ls="-.", zorder=2)
    for sta in (5, 10, 15, 20, 25, 30, 35):
        ax.plot([e0 + sta, e0 + sta], [n0 - 0.35, n0 + 0.35], color="#64748b", lw=0.9)
        ax.text(e0 + sta, n0 - 0.75, f"0+{sta:03d}", ha="center", va="top", fontsize=7.5, color="#475569", family="sans-serif")
    ax.text(e0 + 5.2, n0 + 0.35, "CL CHANNEL", ha="left", va="bottom", fontsize=7.5, color="#64748b", style="italic")

    # Left wall design face (offset = -6.0 m -> N = n0 + 6.0 m since azimuth is East)
    n_wall = n0 + 6.0
    ax.plot([e0 + 4.0, e0 + 38.0], [n_wall, n_wall], color="#2563eb", lw=2.4, zorder=3)
    ax.text(e0 + 5.0, n_wall + 0.32, "NORTH (LEFT) WALL DESIGN FACE  (OFF -6.00 m)", ha="left", va="bottom",
            fontsize=8, fontweight="bold", color="#1d4ed8")

    # Rough surveyed rock toe / crest lines (typical TBC CAD linework)
    rng = np.random.default_rng(14)
    xs_r = np.linspace(e0 + 4.5, e0 + 37.5, 45)
    ax.plot(xs_r, n_wall - 1.25 + 0.22 * np.sin((xs_r - e0) * 0.45) + rng.normal(0, 0.06, xs_r.size),
            color="#94a3b8", lw=0.9, ls="--", zorder=2)
    ax.plot(xs_r, n_wall + 1.45 + 0.18 * np.cos((xs_r - e0) * 0.38) + rng.normal(0, 0.05, xs_r.size),
            color="#cbd5e1", lw=0.8, ls=":", zorder=2)

    # Drill hole collars with perpendicular offset sticks to wall face (mm labels)
    for h in holes:
        e_h, n_h = h["e"], h["n"]
        dist_mm = h["dist_mm"]
        out_tol = abs(dist_mm) > 150
        col = "#dc2626" if out_tol else "#15803d"
        # Offset stick from collar perpendicular to wall
        ax.plot([e_h, e_h], [n_h, n_wall], color=col, lw=1.3, zorder=4)
        ax.scatter([e_h], [n_h], s=26, facecolors="#ffffff", edgecolors=col, linewidths=1.5, zorder=5)
        ax.text(e_h, n_h - 0.35, f"{h['id']}\n{dist_mm:+d}", ha="center", va="top",
                fontsize=6.8, fontweight="bold" if out_tol else "normal", color=col, linespacing=1.15)

    # Minimal TBC-style viewport scale bar (bottom-left) & north arrow (top-right)
    sb_e, sb_n = e0 + 5.0, n0 - 2.3
    ax.plot([sb_e, sb_e + 5.0], [sb_n, sb_n], color="#1e293b", lw=2.0)
    ax.plot([sb_e, sb_e], [sb_n - 0.18, sb_n + 0.18], color="#1e293b", lw=1.5)
    ax.plot([sb_e + 5.0, sb_e + 5.0], [sb_n - 0.18, sb_n + 0.18], color="#1e293b", lw=1.5)
    ax.text(sb_e + 2.5, sb_n + 0.25, "5 m", ha="center", va="bottom", fontsize=8, color="#1e293b")

    na_e, na_n = e0 + 36.2, n0 + 8.6
    ax.annotate("", xy=(na_e, na_n + 1.25), xytext=(na_e, na_n),
                arrowprops=dict(arrowstyle="-|>", color="#1e293b", lw=1.6))
    ax.text(na_e, na_n + 1.4, "N", ha="center", va="bottom", fontsize=9, fontweight="bold", color="#1e293b")

    ax.set_xlim(e0 + 3.0, e0 + 39.0)
    ax.set_ylim(n0 - 3.3, n0 + 10.8)
    ax.set_aspect("equal")
    ax.set_xticks([])
    ax.set_yticks([])
    for sp in ax.spines.values():
        sp.set_edgecolor("#cbd5e1")
        sp.set_linewidth(0.8)
    plt.subplots_adjust(left=0.01, right=0.99, top=0.99, bottom=0.01)
    fig.savefig(png_path, dpi=160)
    plt.close(fig)


def main() -> int:
    DOCS.mkdir(exist_ok=True)
    N0, E0, Z_COLLAR = 1000.0, 2000.0, 152.400

    # 13 drill holes along Left wall (STA 0+008 to 0+034, 2 m spacing; 2 holes out of +/-150 mm tolerance)
    offsets_mm = [-45, -80, +35, -110, +185, -60, +25, -95, +40, -175, -55, +65, -30]
    holes = []
    for i, d_mm in enumerate(offsets_mm):
        sta = 8.0 + i * 2.15
        # Left wall is at N = N0 + 6.0; collar sits at N_wall - (0.35 + d_mm/1000) toward channel
        n_h = N0 + 6.0 - (0.55 + d_mm / 1000.0)
        e_h = E0 + sta
        z_h = Z_COLLAR + 0.04 * math.sin(i * 0.7)
        holes.append({"id": f"DH{101 + i}", "n": n_h, "e": e_h, "z": z_h, "dist_mm": d_mm})

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        logo = _make_logo_svg(tmp / "logo.svg")
        rxl = tmp / "channel.rxl"
        _write_rxl(rxl, N0, E0)

        raw_png = tmp / "tbc_plan_raw.png"
        _make_raw_tbc_plan_view(raw_png, holes, N0, E0)

        # Write TBC-style point-to-surface check CSV
        holes_csv = tmp / "holes_check.csv"
        with holes_csv.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["Point ID", "Pt East", "Pt North", "Pt Elevation", "Distance", "East", "North", "Elevation"])
            for h in holes:
                w.writerow([h["id"], f"{h['e']:.3f}", f"{h['n']:.3f}", f"{h['z']:.3f}", f"{abs(h['dist_mm'])}",
                            f"{h['e']:.3f}", f"{N0 + 6.0:.3f}", f"{h['z']:.3f}"])

        out_pdf = tmp / "drill_hole_check - TB.pdf"
        job = {
            "extends": ["company"],
            "output": str(out_pdf),
            "layout": "right",
            "project": "2100 - RIVER VALLEY UPGRADE",
            "title": "SPILLWAY BENCH 152 - DRILL HOLE OFFSET CHECK\nNORTH WALL (STA 0+008 TO 0+034)",
            "drawing_no": "SV-DH-008",
            "revision": "0",
            "date": "2026-10-22",
            "drawn_by": "JS",
            "checked_by": "KM",
            "datum": "LOCAL PROJECT GRID  |  VERTICAL: LOCAL DATUM (m)",
            "logo": str(logo),
            "alignment": str(rxl),
            "holes_csv": str(holes_csv),
            "row_labels": ["COLLAR"],
            "views": [
                {"title": "PLAN VIEW (RAW TBC VIEWPORT)", "subtitle": "COLLAR HORIZONTAL OFFSET TO DESIGN WALL FACE (mm)"}
            ],
            "legend": [
                {"kind": "line", "color": "#2563eb", "width": 2.4, "label": "DESIGN WALL FACE (OFF -6.00 m)"},
                {"kind": "hole", "color": "#15803d", "label": "DRILL HOLE WITHIN +/-150 mm TOLERANCE"},
                {"kind": "hole", "color": "#dc2626", "label": "DRILL HOLE EXCEEDING +/-150 mm TOLERANCE"},
                {"kind": "text", "sample": "DH105\n+185", "color": "#dc2626", "label": "HOLE ID / OFFSET FROM WALL FACE (mm)"},
                {"kind": "line", "color": "#64748b", "width": 1.0, "label": "CHANNEL CENTRELINE (CHANNEL-CL.RXL)"},
            ],
            "sign_convention": [
                "OFFSETS FROM CL: (-) = LEFT, (+) = RIGHT, LOOKING UP-STATION.",
                "HOLE OFFSET (mm): (+) = TOWARD EXCAVATION, (-) = INTO ROCK."
            ],
            "notes": [
                "STATION, OFFSET, ELEVATION AND END REFERENCES COMPUTED BY SHEETWRAP FROM .RXL + CHECK CSV.",
                "SOURCE VIEWPORT PNG COPIED LOSSLESSLY WITH ZERO RECOMPRESSION.",
                "SYNTHETIC EXAMPLE DATA - MADE-UP LOCAL COORDINATES."
            ],
            "pages": [
                {"images": [str(raw_png)], "holes": ["DH101-DH113"]}
            ],
        }
        job_path = tmp / "job.json"
        job_path.write_text(json.dumps(job, indent=2), encoding="utf-8")

        subprocess.run([sys.executable, "-m", "sheetwrap", "build", str(job_path)], check=True)

        # Render the wrapped 11x17 PDF page
        doc = pymupdf.open(str(out_pdf))
        pix = doc[0].get_pixmap(dpi=145, alpha=False)
        wrapped_img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        doc.close()

        # Compose clean Before -> After presentation image
        raw_img = Image.open(raw_png).convert("RGB")
        target_h = 820
        # Scale wrapped_img to target_h, and raw_img to ~62% of target_h (visually showing it's a smaller raw capture)
        w_wrap = int(round(wrapped_img.width * target_h / wrapped_img.height))
        wrapped_res = wrapped_img.resize((w_wrap, target_h), Image.LANCZOS)

        raw_h = int(round(target_h * 0.68))
        raw_w = int(round(raw_img.width * raw_h / raw_img.height))
        raw_res = raw_img.resize((raw_w, raw_h), Image.LANCZOS)

        pad = 28
        header_h = 48
        arrow_w = 68
        canvas_w = pad * 2 + raw_w + arrow_w + w_wrap
        canvas_h = pad * 2 + header_h + target_h
        canvas = Image.new("RGB", (canvas_w, canvas_h), (241, 245, 249))
        draw = ImageDraw.Draw(canvas)

        try:
            font_b = ImageFont.truetype("arialbd.ttf", 22)
        except OSError:
            font_b = ImageFont.load_default()

        # Left: Raw input
        x_left = pad
        y_left = pad + header_h + (target_h - raw_h) // 2
        draw.text((x_left, pad + 8), "Input: raw viewport screenshot (PNG / PDF)", fill=(30, 41, 59), font=font_b)
        draw.rectangle([x_left + 4, y_left + 4, x_left + raw_w + 4, y_left + raw_h + 4], fill=(203, 213, 225))
        canvas.paste(raw_res, (x_left, y_left))
        draw.rectangle([x_left, y_left, x_left + raw_w, y_left + raw_h], outline=(148, 163, 184), width=1)

        # Arrow in center
        ax0 = x_left + raw_w + 14
        ax1 = x_left + raw_w + arrow_w - 14
        ay = pad + header_h + target_h // 2
        draw.line([(ax0, ay), (ax1 - 12, ay)], fill=(37, 99, 235), width=6)
        draw.polygon([(ax1, ay), (ax1 - 16, ay - 12), (ax1 - 16, ay + 12)], fill=(37, 99, 235))

        # Right: Wrapped 11x17 sheet
        x_right = x_left + raw_w + arrow_w
        y_right = pad + header_h
        draw.text((x_right, pad + 8), "Output: sheetwrap build (11x17 title-blocked PDF)", fill=(30, 41, 59), font=font_b)
        draw.rectangle([x_right + 5, y_right + 5, x_right + w_wrap + 5, y_right + target_h + 5], fill=(203, 213, 225))
        canvas.paste(wrapped_res, (x_right, y_right))
        draw.rectangle([x_right, y_right, x_right + w_wrap, y_right + target_h], outline=(148, 163, 184), width=1)

        out_png = DOCS / "sheetwrap_example.png"
        canvas.save(out_png, format="PNG", optimize=True)
        print(f"wrote {out_png}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
