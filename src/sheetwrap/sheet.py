"""Drawing primitives for the title block strip: fields, legend, notes."""
import pymupdf

BLACK = (0, 0, 0)
GREY = (0.45, 0.45, 0.45)
RED = (0.85, 0.1, 0.1)
LEGEND_ROW_H = 24


def hex_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def colour_for(value):
    """Values still in [brackets] are unfilled placeholders - show in red."""
    return RED if str(value).startswith("[") else BLACK


def text(page, rect, s, size=7, bold=False, align=0, colour=None):
    """Text box that shrinks to fit rather than silently dropping text."""
    font = "hebo" if bold else "helv"
    colour = colour or colour_for(s)
    while size > 4 and page.insert_textbox(rect, s, fontsize=size, fontname=font,
                                           color=colour, align=align) < 0:
        size -= 0.5
    if size <= 4:
        page.insert_textbox(rect, s, fontsize=4, fontname=font, color=colour, align=align)


def text_height(s, width, size, line_h):
    """Estimated wrapped height of `s` in a box `width` wide."""
    lines = 0
    for para in s.split("\n"):
        w = pymupdf.get_text_length(para, fontname="helv", fontsize=size)
        lines += max(1, int(w / (width * 0.95)) + 1)
    return lines * line_h


def section(page, rect, heading):
    """Box with a heading bar; returns the inner rect below the heading."""
    page.draw_rect(rect, color=BLACK, width=0.75)
    bar = pymupdf.Rect(rect.x0, rect.y0, rect.x1, rect.y0 + 12)
    page.draw_rect(bar, color=BLACK, fill=(0.88, 0.88, 0.88), width=0.75)
    text(page, bar + (3, 1.5, -3, 0), heading, size=7, bold=True, colour=BLACK)
    return pymupdf.Rect(rect.x0 + 4, bar.y1 + 3, rect.x1 - 4, rect.y1 - 3)


def field(page, rect, label, value, size=8):
    page.draw_rect(rect, color=BLACK, width=0.5)
    text(page, pymupdf.Rect(rect.x0 + 2, rect.y0 + 1, rect.x1 - 2, rect.y0 + 9),
         label, size=5, colour=GREY)
    text(page, pymupdf.Rect(rect.x0 + 2, rect.y0 + 8, rect.x1 - 2, rect.y1 - 1),
         value, size=size, bold=True)


def legend_symbol(page, sym, e):
    kind = e.get("kind")
    c = hex_rgb(e["color"]) if "color" in e else BLACK
    mid = (sym.y0 + sym.y1) / 2
    if kind == "fill":
        page.draw_rect(sym, color=BLACK, fill=c, width=0.4)
    elif kind == "gradient":
        cols = [hex_rgb(h) for h in e["colors"]]
        steps = int(sym.width)
        for i in range(steps):
            t = i / (steps - 1) * (len(cols) - 1)
            a, b = cols[int(t)], cols[min(int(t) + 1, len(cols) - 1)]
            f = t - int(t)
            rgb = tuple(a[k] + (b[k] - a[k]) * f for k in range(3))
            page.draw_rect(pymupdf.Rect(sym.x0 + i, sym.y0, sym.x0 + i + 1.2, sym.y1),
                           color=None, fill=rgb, width=0)
        page.draw_rect(sym, color=BLACK, width=0.4)
    elif kind == "line":
        dashes = e.get("dashes") or ("[4 2] 0" if e.get("dashed") else None)
        page.draw_line((sym.x0, mid), (sym.x1, mid), color=c, width=e.get("width", 2), dashes=dashes)
    elif kind == "hatch":
        # outlined box with 45-degree lines, as a hatched (e.g. "no design") area is drawn in the views
        box = pymupdf.Rect(sym.x0 + 2, sym.y0 + 1, sym.x1 - 2, sym.y1 - 1)
        step = float(e.get("spacing", 4))
        x = box.x0 - box.height
        while x < box.x1:
            a = (max(x, box.x0), box.y1 - (max(x, box.x0) - x))
            b = (min(x + box.height, box.x1), box.y1 - (min(x + box.height, box.x1) - x))
            page.draw_line(a, b, color=c, width=0.5)
            x += step
        page.draw_rect(box, color=c, width=0.6)
    elif kind == "hole":
        # open circle with a short offset line, as drawn in the views
        page.draw_circle((sym.x0 + 8, mid), 2, color=c, width=0.6)
        page.draw_line((sym.x0 + 10, mid), (sym.x1 - 4, mid),
                       color=hex_rgb(e.get("line_color", "#d9363e")), width=0.8)
    elif kind == "scalebar":
        # grey bar with left tick, red north line from the left end, length label
        base = sym.y1 - 1
        page.draw_line((sym.x0 + 2, base), (sym.x1, base), color=GREY, width=0.6)
        page.draw_line((sym.x0 + 2, base), (sym.x0 + 2, base - 3), color=GREY, width=0.6)
        page.draw_line((sym.x0 + 2, base), (sym.x0 + 14, base - 4.5), color=c, width=1.2)
        page.insert_text((sym.x0 + 3, base - 6), e.get("sample", "1 m"), fontsize=5, fontname="helv",
                         color=BLACK)
    elif kind == "text":
        text(page, sym, e.get("sample", ""), size=6, colour=c, align=1)


COLORBAR_BAND_H = 16


def colorbar(page, rect, e):
    """Single stacked colour bar (TBC cut/fill style). `bands` top to bottom, each {"color", "text"};
    `breaks` (len(bands) - 1) are written at the boundaries; `top` / `bottom` caption the ends."""
    bands = e["bands"]
    bx0, bx1 = rect.x0 + 52, rect.x0 + 92
    y = rect.y0
    if e.get("top"):
        text(page, pymupdf.Rect(bx0 - 20, y, bx1 + 20, y + 10), e["top"], size=6.5, bold=True, align=1,
             colour=BLACK)
    y += 11
    for i, b in enumerate(bands):
        r = pymupdf.Rect(bx0, y, bx1, y + COLORBAR_BAND_H)
        page.draw_rect(r, color=None, fill=hex_rgb(b["color"]), width=0)
        if b.get("text"):
            text(page, pymupdf.Rect(bx1 + 6, y + 4, rect.x1, y + COLORBAR_BAND_H), b["text"], size=6,
                 colour=BLACK)
        if i < len(bands) - 1 and i < len(e.get("breaks", [])):
            text(page, pymupdf.Rect(rect.x0, y + COLORBAR_BAND_H - 4, bx0 - 4, y + COLORBAR_BAND_H + 5),
                 e["breaks"][i], size=6, align=2, colour=BLACK)
            page.draw_line((bx0 - 3, y + COLORBAR_BAND_H), (bx0, y + COLORBAR_BAND_H), color=BLACK, width=0.4)
        y += COLORBAR_BAND_H
    page.draw_rect(pymupdf.Rect(bx0, rect.y0 + 11, bx1, y), color=BLACK, width=0.5)
    if e.get("bottom"):
        text(page, pymupdf.Rect(bx0 - 20, y + 1, bx1 + 20, y + 11), e["bottom"], size=6.5, bold=True, align=1,
             colour=BLACK)


def entry_height(e):
    if e.get("kind") == "colorbar":
        return 26 + COLORBAR_BAND_H * len(e["bands"])
    return LEGEND_ROW_H


def legend(page, inner, entries):
    y = inner.y0
    for e in entries:
        h = entry_height(e)
        if e.get("kind") == "colorbar":
            colorbar(page, pymupdf.Rect(inner.x0, y, inner.x1, y + h), e)
        else:
            legend_symbol(page, pymupdf.Rect(inner.x0, y + 1, inner.x0 + 34, y + 15), e)
            text(page, pymupdf.Rect(inner.x0 + 39, y + 1, inner.x1, y + LEGEND_ROW_H), e["label"], size=6)
        y += h


def legend_height(entries):
    return 18 + sum(entry_height(e) for e in entries)


def colorbar_horizontal(page, rect, e):
    """Horizontal colour bar (CUTS left -> FILLS right) for full-width legend bands."""
    bands = list(reversed(e["bands"]))
    breaks = list(reversed(e.get("breaks", [])))
    left_cap, right_cap = e.get("bottom", ""), e.get("top", "")
    cap_w = 28
    bx0 = rect.x0 + (cap_w if left_cap else 4)
    bx1 = rect.x1 - (cap_w if right_cap else 4)
    n = len(bands)
    if not n or bx1 <= bx0:
        return
    bw = (bx1 - bx0) / n
    by0 = rect.y0 + 14
    by1 = by0 + 14
    if left_cap:
        text(page, pymupdf.Rect(rect.x0, by0 + 2, bx0 - 4, by1 + 2), left_cap, size=6.5, bold=True, align=2,
             colour=BLACK)
    if right_cap:
        text(page, pymupdf.Rect(bx1 + 4, by0 + 2, rect.x1, by1 + 2), right_cap, size=6.5, bold=True, align=0,
             colour=BLACK)
    for i, b in enumerate(bands):
        x0 = bx0 + i * bw
        x1 = x0 + bw
        page.draw_rect(pymupdf.Rect(x0, by0, x1, by1), color=None, fill=hex_rgb(b["color"]), width=0)
        if b.get("text"):
            text(page, pymupdf.Rect(x0, rect.y0 + 2, x1, by0 - 1), b["text"], size=5.8, align=1, colour=BLACK)
        if i < n - 1 and i < len(breaks):
            page.draw_line((x1, by1), (x1, by1 + 3), color=BLACK, width=0.4)
            text(page, pymupdf.Rect(x1 - bw * 0.55, by1 + 3, x1 + bw * 0.55, by1 + 14),
                 breaks[i], size=5.8, align=1, colour=BLACK)
    page.draw_rect(pymupdf.Rect(bx0, by0, bx1, by1), color=BLACK, width=0.5)


def legend_horizontal_height(entries):
    has_cb = any(e.get("kind") == "colorbar" for e in entries)
    others = [e for e in entries if e.get("kind") != "colorbar"]
    cols = 2 if has_cb else 3
    rows = (len(others) + cols - 1) // cols if others else 0
    return 18 + max(44 if has_cb else 0, rows * 18)


def legend_horizontal(page, inner, entries):
    """Draw a horizontal legend: colorbar on the left (if present) and symbol items in columns on the right."""
    cbs = [e for e in entries if e.get("kind") == "colorbar"]
    others = [e for e in entries if e.get("kind") != "colorbar"]
    if cbs and others:
        cb_w = min(inner.width * 0.50, max(320, 54 * len(cbs[0]["bands"]) + 64))
        cb_y = inner.y0 + max(0, (inner.height - 44) / 2)
        colorbar_horizontal(page, pymupdf.Rect(inner.x0, cb_y, inner.x0 + cb_w, cb_y + 44), cbs[0])
        div_x = inner.x0 + cb_w + 6
        page.draw_line((div_x, inner.y0 + 2), (div_x, inner.y1 - 2), color=(0.75, 0.75, 0.75), width=0.5)
        area = pymupdf.Rect(div_x + 6, inner.y0, inner.x1, inner.y1)
        cols = 2
    elif cbs:
        cb_y = inner.y0 + max(0, (inner.height - 44) / 2)
        colorbar_horizontal(page, pymupdf.Rect(inner.x0, cb_y, inner.x1, cb_y + 44), cbs[0])
        return
    else:
        area = inner
        cols = 3
    if not others:
        return
    rows = (len(others) + cols - 1) // cols
    col_w = area.width / cols
    row_h = min(18, area.height / rows)
    sym_w = 28
    for idx, e in enumerate(others):
        c, r = divmod(idx, rows)
        cx = area.x0 + c * col_w
        cy = area.y0 + r * row_h
        legend_symbol(page, pymupdf.Rect(cx, cy + 1, cx + sym_w, cy + 13), e)
        text(page, pymupdf.Rect(cx + sym_w + 4, cy + 1, cx + col_w - 4, cy + row_h), e["label"], size=5.8)


def bullets(page, inner, lines, size=6.5, line_h=9):
    y = inner.y0
    for s in lines:
        h = text_height(s, inner.width, size, line_h)
        text(page, pymupdf.Rect(inner.x0, y, inner.x1, y + h + 2), s, size=size)
        y += h + 2


def bullets_height(lines, width, size=6.5, line_h=9):
    return 20 + sum(text_height(s, width - 8, size, line_h) + 2 for s in lines)
