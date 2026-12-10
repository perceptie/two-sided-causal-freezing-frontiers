"""Build Figure 2 (Coupled Two-Sided Architecture) as native editable PPTX.

Authoring canvas: 2x scale (261.48 mm x 136.0 mm) -> embeds 1:1 at 31pc (130.74 mm x 68.0 mm).
Zero drop shadows (explicit theme effectRef idx=0), zero text overflow, embedded Times New Roman.
"""
import os
import subprocess
import tempfile
from pathlib import Path
from PIL import Image

from pptx import Presentation
from pptx.util import Mm, Pt
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.oxml.xmlchemy import OxmlElement

_DEFAULT_FIG = Path(__file__).resolve().parent.parent
BASE = Path(os.environ.get("FAPR_FIG_DIR", str(_DEFAULT_FIG)))
OUT_PPTX = BASE / "masters" / "fig2_architecture.pptx"
OUT_PDF = BASE / "fig2_architecture.pdf"
OUT_PNG = BASE / "fig2_architecture.png"
OUT_GRAY = BASE / "fig2_architecture_gray.png"

# Unified ORIJ Design Tokens
C_INK = RGBColor(0x20, 0x2A, 0x34)
C_MUTED = RGBColor(0x4A, 0x55, 0x62)
C_SLATE = RGBColor(0x62, 0x6E, 0x79)
C_FRAME = RGBColor(0x94, 0xA3, 0xB2)
C_COBALT = RGBColor(0x00, 0x5C, 0x91)   # WCAG >= 7.0:1 text & border
C_COBALT_BG = RGBColor(0xEE, 0xF5, 0xFB)
C_COBALT_FILL = RGBColor(0xDA, 0xEB, 0xF8)
C_VERM = RGBColor(0xB3, 0x4A, 0x00)     # WCAG >= 5.3:1 text & border
C_VERM_BG = RGBColor(0xFE, 0xF3, 0xEA)
C_VERM_FILL = RGBColor(0xFC, 0xE2, 0xCE)
C_TEAL = RGBColor(0x00, 0x73, 0x54)     # WCAG >= 5.7:1 text & border
C_TEAL_BG = RGBColor(0xEA, 0xF7, 0xF2)
C_AMBER = RGBColor(0x8A, 0x56, 0x00)    # WCAG >= 6.6:1 text & border
C_AMBER_BG = RGBColor(0xFF, 0xF9, 0xE8)
C_GRAY_BG = RGBColor(0xF5, 0xF7, 0xFA)
C_WHITE = RGBColor(0xFF, 0xFF, 0xFF)

FONT = "Times New Roman"


def strip_shadow(shp):
    """Eliminate both explicit and theme-inherited LibreOffice/PowerPoint shadows."""
    shp.shadow.inherit = False
    el = shp._element
    spPr = el.spPr
    for child in list(spPr):
        if child.tag.endswith("effectLst"):
            spPr.remove(child)
    spPr.append(OxmlElement("a:effectLst"))
    # Clear theme style effectRef (default idx="2" triggers LibreOffice drop shadow!)
    for child in list(el):
        if child.tag.endswith("style"):
            for sub in list(child):
                if sub.tag.endswith("effectRef"):
                    sub.set("idx", "0")


def set_dash(line, dash_val="dash"):
    ln = line._get_or_add_ln()
    for child in list(ln):
        if child.tag.endswith("prstDash"):
            ln.remove(child)
    prst = OxmlElement("a:prstDash")
    prst.set("val", dash_val)
    ln.append(prst)


def add_arrow_end(connector, tail=False, head=True):
    ln = connector.line._get_or_add_ln()
    for tag in ("headEnd", "tailEnd"):
        for child in list(ln):
            if child.tag.endswith(tag):
                ln.remove(child)
    if tail:
        el = OxmlElement("a:headEnd")
        el.set("type", "triangle")
        el.set("w", "med")
        el.set("len", "med")
        ln.append(el)
    if head:
        el = OxmlElement("a:tailEnd")
        el.set("type", "triangle")
        el.set("w", "med")
        el.set("len", "med")
        ln.append(el)


def add_round_box(slide, x, y, w, h, fill, border, lw=1.6, dashed=False, radius=0.10):
    shp = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Mm(x), Mm(y), Mm(w), Mm(h))
    shp.adjustments[0] = radius
    if fill is None:
        shp.fill.background()
    else:
        shp.fill.solid()
        shp.fill.fore_color.rgb = fill
    if border is None:
        shp.line.fill.background()
    else:
        shp.line.color.rgb = border
        shp.line.width = Pt(lw)
        if dashed:
            set_dash(shp.line, "dash")
    strip_shadow(shp)
    return shp


def add_run(p, text, size, bold=False, italic=False, color=C_INK, baseline=0):
    r = p.add_run()
    r.text = text
    r.font.name = FONT
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.italic = italic
    r.font.color.rgb = color
    if baseline != 0:
        r._r.get_or_add_rPr().set("baseline", str(baseline))
    return r


def add_rich_lines(shp, lines, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE, pad_x=1.8, pad_y=1.0, space_after=1.6):
    tf = shp.text_frame
    tf.clear()
    tf.word_wrap = True
    tf.vertical_anchor = valign
    tf.margin_left = Mm(pad_x)
    tf.margin_right = Mm(pad_x)
    tf.margin_top = Mm(pad_y)
    tf.margin_bottom = Mm(pad_y)
    for idx, runs in enumerate(lines):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_before = Pt(0)
        p.space_after = Pt(space_after if idx < len(lines) - 1 else 0)
        if isinstance(runs, tuple):
            runs = [runs]
        for spec in runs:
            if len(spec) == 5:
                t, sz, b, it, col = spec
                bl = 0
            else:
                t, sz, b, it, col, bl = spec
            add_run(p, t, sz, b, it, col, bl)


def add_textbox(slide, x, y, w, h, lines, align=PP_ALIGN.LEFT, valign=MSO_ANCHOR.MIDDLE, pad_x=0.4, pad_y=0.2, space_after=1.4):
    tb = slide.shapes.add_textbox(Mm(x), Mm(y), Mm(w), Mm(h))
    add_rich_lines(tb, lines, align=align, valign=valign, pad_x=pad_x, pad_y=pad_y, space_after=space_after)
    return tb


def add_arrow(slide, x1, y1, x2, y2, color, lw=2.1, dashed=False, head=True, tail=False):
    conn = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Mm(x1), Mm(y1), Mm(x2), Mm(y2))
    conn.line.color.rgb = color
    conn.line.width = Pt(lw)
    if dashed:
        set_dash(conn.line, "dash")
    add_arrow_end(conn, tail=tail, head=head)
    strip_shadow(conn)
    return conn


def add_polyline_arrow(slide, pts, color, lw=2.1, dashed=False):
    for i in range(len(pts) - 1):
        x1, y1 = pts[i]
        x2, y2 = pts[i + 1]
        add_arrow(slide, x1, y1, x2, y2, color, lw=lw, dashed=dashed, head=(i == len(pts) - 2))


def export_with_system_fonts(pptx_path: Path, out_dir: Path):
    fconf = tempfile.NamedTemporaryFile("w", suffix=".conf", delete=False)
    fconf.write(
        '<?xml version="1.0"?>\n'
        '<!DOCTYPE fontconfig SYSTEM "fonts.dtd">\n'
        '<fontconfig>\n'
        '  <dir>/System/Library/Fonts/Supplemental</dir>\n'
        '  <dir>/System/Library/Fonts</dir>\n'
        '  <dir>/Library/Fonts</dir>\n'
        '  <cachedir>/tmp/lo_fc_cache</cachedir>\n'
        '</fontconfig>\n'
    )
    fconf.close()
    env = os.environ.copy()
    env["FONTCONFIG_FILE"] = fconf.name
    try:
        subprocess.run([
            "/opt/homebrew/bin/soffice", "--headless", "--convert-to", "pdf",
            "--outdir", str(out_dir), str(pptx_path)
        ], check=True, env=env)
    finally:
        os.unlink(fconf.name)


def main():
    prs = Presentation()
    prs.slide_width = Mm(261.48)   # exact 2x of 130.74 mm (31pc)
    prs.slide_height = Mm(136.0)   # exact 2x of 68.0 mm
    slide = prs.slides.add_slide(prs.slide_layouts[6])

    bg = slide.background
    bg.fill.solid()
    bg.fill.fore_color.rgb = C_WHITE

    # ==================================================================
    # Tripartite Group Headers (1 crisp line each) & Outer Dashed Frames
    # ==================================================================
    add_textbox(slide, 2.0, 1.2, 57.5, 7.8, [
        ("Public Inputs", 17.5, True, True, C_INK),
    ], align=PP_ALIGN.CENTER)
    add_round_box(slide, 2.0, 9.8, 57.5, 113.2, C_WHITE, C_FRAME, lw=1.4, dashed=True, radius=0.045)

    add_textbox(slide, 67.0, 1.2, 127.0, 7.8, [[
        ("Coupled Two-Sided Closure (", 17.5, True, True, C_INK),
        ("Φ", 17.5, True, False, C_COBALT),
        (" ⇄ ", 17.5, True, False, C_INK),
        ("Ψ", 17.5, True, False, C_VERM),
        (")", 17.5, True, True, C_INK),
    ]], align=PP_ALIGN.CENTER)
    add_round_box(slide, 67.0, 9.8, 127.0, 113.2, C_WHITE, C_FRAME, lw=1.4, dashed=True, radius=0.03)

    add_textbox(slide, 202.0, 1.2, 57.5, 7.8, [
        ("Action & Commit", 17.5, True, True, C_INK),
    ], align=PP_ALIGN.CENTER)
    add_round_box(slide, 202.0, 9.8, 57.5, 113.2, C_WHITE, C_FRAME, lw=1.4, dashed=True, radius=0.045)

    # ==================================================================
    # Group 1: Left Shared Inputs (ample padding, 2-3 clean short lines)
    # ==================================================================
    b_old = add_round_box(slide, 5.2, 14.5, 51.1, 29.0, C_GRAY_BG, C_SLATE, lw=1.6, radius=0.14)
    add_rich_lines(b_old, [
        [("Old Plan & Candidate", 16.2, True, False, C_INK)],
        [("S", 14.8, False, True, C_MUTED), ("old", 11.2, False, False, C_MUTED, -25000),
         (", candidate ", 14.8, False, False, C_MUTED), ("B", 14.8, False, True, C_MUTED)],
        [("edits ", 14.6, False, False, C_MUTED), ("C", 14.6, False, True, C_MUTED),
         ("(", 14.6, False, False, C_MUTED), ("B", 14.6, False, True, C_MUTED),
         ("), univ. ", 14.6, False, False, C_MUTED), ("U", 14.6, False, True, C_MUTED),
         ("B", 11.2, False, True, C_MUTED, -25000)],
    ], space_after=1.1)

    b_pub = add_round_box(slide, 5.2, 50.5, 51.1, 31.5, C_COBALT_BG, C_COBALT, lw=1.8, radius=0.14)
    add_rich_lines(b_pub, [
        [("Public Prefix ", 15.5, True, False, C_COBALT), ("v", 15.5, True, True, C_COBALT)],
        [("Observed logs ≤ ", 14.0, False, False, C_INK), ("t", 14.0, False, True, C_INK),
         ("trig", 10.5, False, False, C_INK, -25000)],
        [("(no hidden truth)", 13.2, False, True, C_MUTED)],
    ], space_after=1.4)

    b_clk = add_round_box(slide, 5.2, 89.0, 51.1, 29.5, C_GRAY_BG, C_SLATE, lw=1.6, radius=0.14)
    add_rich_lines(b_clk, [
        [("Protocol Clocks", 15.5, True, False, C_INK)],
        [("a", 14.0, False, True, C_MUTED), (" = ", 14.0, False, False, C_MUTED),
         ("t", 14.0, False, True, C_MUTED), ("trig", 10.5, False, False, C_MUTED, -25000),
         (" + λ (freeze)", 14.0, False, False, C_MUTED)],
        [("b", 14.0, False, True, C_MUTED), (" (PREP), ", 14.0, False, False, C_MUTED),
         ("c", 14.0, False, True, C_MUTED), (" (commit)", 14.0, False, False, C_MUTED)],
    ], space_after=1.2)

    # Orthogonal feed connectors Group 1 -> Group 2
    add_polyline_arrow(slide, [(56.3, 29.0), (70.8, 29.0)], C_COBALT, lw=2.0)
    add_polyline_arrow(slide, [(56.3, 66.2), (63.2, 66.2), (63.2, 37.5), (70.8, 37.5)], C_COBALT, lw=1.9)
    add_polyline_arrow(slide, [(56.3, 66.2), (63.2, 66.2), (63.2, 95.5), (70.8, 95.5)], C_VERM, lw=1.9)
    add_polyline_arrow(slide, [(56.3, 103.8), (70.8, 103.8)], C_SLATE, lw=1.9)

    # ==================================================================
    # Group 2 Upper Branch: Forward Lower-Bound Pass (Φ)
    # ==================================================================
    add_round_box(slide, 70.8, 13.5, 119.4, 34.5, C_COBALT_BG, C_COBALT, lw=1.6, dashed=True, radius=0.08)
    add_textbox(slide, 73.2, 14.5, 114.0, 6.8, [[
        ("Forward Lower-Bound Branch (", 15.0, True, True, C_COBALT),
        ("Φ", 15.0, True, False, C_COBALT),
        (")", 15.0, True, True, C_COBALT),
    ]], align=PP_ALIGN.LEFT)

    b_phi1 = add_round_box(slide, 73.8, 22.8, 52.8, 22.4, C_COBALT_FILL, C_COBALT, lw=1.6, radius=0.14)
    add_rich_lines(b_phi1, [
        [("Resource–Travel DAG", 14.8, True, False, C_INK)],
        [("Order ", 13.8, False, False, C_INK), ("G", 13.8, False, True, C_INK),
         ("♯", 10.8, False, False, C_INK, 28000), (" + travel lags", 13.8, False, False, C_INK)],
    ], pad_x=1.2, space_after=1.6)

    add_arrow(slide, 126.9, 34.0, 134.2, 34.0, C_COBALT, lw=2.1)

    b_phi2 = add_round_box(slide, 134.6, 22.8, 52.8, 22.4, C_COBALT_FILL, C_COBALT, lw=1.6, radius=0.14)
    add_rich_lines(b_phi2, [
        [("Precedence & JPS Lifts", 15.4, True, False, C_INK)],
        [("Certified floors ℓ", 14.4, False, False, C_INK), ("−,⋆", 11.0, False, False, C_INK, 30000),
         (", ", 14.4, False, False, C_INK), ("f", 14.4, False, True, C_INK),
         ("−", 11.0, False, False, C_INK, 30000)],
    ], pad_x=1.2, space_after=1.5)

    # ==================================================================
    # Group 2 Central Feedback Exchange Corridor (y=48.2..84.8)
    # ==================================================================
    add_arrow(slide, 98.2, 48.2, 98.2, 84.6, C_COBALT, lw=2.5)
    add_textbox(slide, 70.5, 53.5, 26.2, 24.5, [
        [("Lower bounds", 14.0, True, False, C_COBALT)],
        [("ℓ", 13.5, False, False, C_MUTED), ("−", 10.2, False, False, C_MUTED, 28000),
         (" exclude", 13.5, False, False, C_MUTED)],
        [("competitors", 13.5, False, False, C_MUTED)],
    ], align=PP_ALIGN.RIGHT, space_after=1.0)

    add_arrow(slide, 106.2, 84.6, 106.2, 48.2, C_VERM, lw=2.5)
    add_textbox(slide, 107.6, 53.5, 28.0, 24.5, [
        [("Proved order", 14.0, True, False, C_VERM)],
        [("& lag arcs", 13.5, False, False, C_MUTED)],
        [("→ refine ", 13.5, False, True, C_VERM), ("G", 13.5, False, True, C_VERM),
         ("♯", 10.5, False, False, C_VERM, 28000)],
    ], align=PP_ALIGN.LEFT, space_after=1.0)

    b_case = add_round_box(slide, 137.0, 52.0, 53.2, 29.0, C_AMBER_BG, C_AMBER, lw=1.5, radius=0.12)
    add_rich_lines(b_case, [
        [("Case Proof (", 13.8, True, False, C_INK), ("s", 13.8, True, True, C_INK),
         ("2", 10.2, True, False, C_INK, -25000), (" → ", 13.8, True, False, C_INK),
         ("s", 13.8, True, True, C_INK), ("4", 10.2, True, False, C_INK, -25000), (")", 13.8, True, False, C_INK)],
        [("94 ∈ ", 13.4, False, False, C_VERM), ("Z", 13.4, False, True, C_VERM),
         ("(", 13.4, False, False, C_VERM), ("v", 13.4, False, True, C_VERM),
         (") ⇒ 94 → 20", 13.4, False, False, C_VERM)],
        [("ℓ", 13.6, True, False, C_COBALT), ("−", 10.2, True, False, C_COBALT, 28000),
         ("20", 10.2, True, False, C_COBALT, -25000), (": 54 → 71 > ", 13.6, True, False, C_COBALT),
         ("a", 13.6, True, True, C_COBALT), (" = 69", 13.6, True, False, C_COBALT)],
    ], space_after=1.2)

    # ==================================================================
    # Group 2 Lower Branch: Backward Upper-Bound & Start Proof (Ψ)
    # ==================================================================
    add_round_box(slide, 70.8, 84.8, 119.4, 34.5, C_VERM_BG, C_VERM, lw=1.6, dashed=True, radius=0.08)
    add_textbox(slide, 73.2, 85.8, 114.0, 6.8, [[
        ("Backward Upper-Bound Branch (", 15.0, True, True, C_VERM),
        ("Ψ", 15.0, True, False, C_VERM),
        (")", 15.0, True, True, C_VERM),
    ]], align=PP_ALIGN.LEFT)

    b_psi1 = add_round_box(slide, 73.8, 94.0, 52.8, 22.4, C_VERM_FILL, C_VERM, lw=1.6, radius=0.14)
    add_rich_lines(b_psi1, [
        [("Work-Conserving Guard", 15.0, True, False, C_INK)],
        [("Completed visits & ", 13.8, False, False, C_INK), ("S", 13.8, False, True, C_INK),
         ("(", 13.8, False, False, C_INK), ("t", 13.8, False, True, C_INK), (")", 13.8, False, False, C_INK)],
    ], space_after=2.0)

    add_arrow(slide, 126.9, 105.2, 134.2, 105.2, C_VERM, lw=2.1)

    b_psi2 = add_round_box(slide, 134.6, 94.0, 52.8, 22.4, C_VERM_FILL, C_VERM, lw=1.6, radius=0.14)
    add_rich_lines(b_psi2, [
        [("Start Ceilings (", 13.8, True, False, C_INK), ("u", 13.8, True, True, C_INK),
         ("+,⋆", 10.2, True, False, C_INK, 28000), (")", 13.8, True, False, C_INK)],
        [("Z", 12.8, True, True, C_VERM), ("(", 12.8, False, False, C_INK), ("v", 12.8, False, True, C_INK),
         ("): ≤ ", 12.8, False, False, C_INK), ("a", 12.8, True, True, C_COBALT),
         ("  |  ", 12.0, False, False, C_MUTED),
         ("Z", 12.8, True, True, C_VERM), ("trig", 9.2, False, False, C_VERM, -25000),
         (": ≤ ", 12.8, False, False, C_INK), ("t", 12.8, False, True, C_INK),
         ("trig", 9.2, False, False, C_INK, -25000)],
    ], space_after=1.6)

    # Converged outputs Group 2 -> Group 3
    add_polyline_arrow(slide, [(190.2, 102.0), (199.0, 102.0), (199.0, 28.5), (205.2, 28.5)], C_VERM, lw=2.0)
    add_polyline_arrow(slide, [(190.2, 34.0), (196.2, 34.0), (196.2, 66.2), (205.2, 66.2)], C_COBALT, lw=2.1)

    # ==================================================================
    # Group 3: Right Action & Commit Pipeline
    # ==================================================================
    b_doom = add_round_box(slide, 205.2, 14.5, 51.1, 27.5, C_VERM_BG, C_VERM, lw=1.7, radius=0.14)
    add_rich_lines(b_doom, [
        [("1. DOOM Pruning", 15.6, True, False, C_VERM)],
        [("Reject / strip groups", 13.2, False, False, C_INK)],
        [("hitting ", 13.2, False, False, C_INK), ("Z", 13.2, False, True, C_INK),
         ("(", 13.2, False, False, C_INK), ("v", 13.2, False, True, C_INK),
         (") ∩ ", 13.2, False, False, C_INK), ("C", 13.2, False, True, C_INK),
         ("(", 13.2, False, False, C_INK), ("B", 13.2, False, True, C_INK), (")", 13.2, False, False, C_INK)],
    ], space_after=1.0)

    add_arrow(slide, 230.7, 42.3, 230.7, 50.0, C_INK, lw=2.0)

    b_opt = add_round_box(slide, 205.2, 50.5, 51.1, 31.5, C_COBALT_BG, C_COBALT, lw=1.8, radius=0.14)
    add_rich_lines(b_opt, [
        [("2. Lease Frontier", 15.5, True, False, C_COBALT)],
        [("PD-Split / B&R on ", 13.8, False, False, C_INK), ("A", 13.8, False, True, C_INK),
         ("±", 10.5, False, False, C_INK, -25000)],
        [("EV(κ) vs. keep-old", 13.6, False, False, C_MUTED)],
    ], space_after=1.4)

    add_arrow(slide, 230.7, 82.3, 230.7, 89.2, C_INK, lw=2.0)

    b_com = add_round_box(slide, 205.2, 89.6, 51.1, 29.0, C_TEAL_BG, C_TEAL, lw=1.8, radius=0.14)
    add_rich_lines(b_com, [
        [("3. PREPARE & Commit", 15.4, True, False, C_TEAL)],
        [("Install ", 14.4, False, False, C_INK), ("Y", 14.4, False, True, C_INK),
         ("acc", 10.8, False, False, C_INK, -25000), (" at clock ", 14.4, False, False, C_INK),
         ("c", 14.4, False, True, C_INK)],
        [("safe core ", 14.0, False, False, C_MUTED), ("S", 14.0, False, True, C_MUTED),
         (" protected", 14.0, False, False, C_MUTED)],
    ], pad_x=1.2, space_after=1.2)

    # ==================================================================
    # Bottom clean operational contract bar
    # ==================================================================
    add_textbox(slide, 2.0, 124.2, 257.5, 10.8, [[
        ("Convergence & information boundary: ", 13.8, True, False, C_INK),
        ("Φ ⇄ Ψ terminates in ", 13.8, False, False, C_MUTED),
        ("O", 13.8, False, True, C_MUTED), ("(", 13.8, False, False, C_MUTED),
        ("n", 13.8, False, True, C_MUTED), ("2", 10.4, False, False, C_MUTED, 28000),
        (") arc-addition rounds on fixed public prefix ", 13.8, False, False, C_MUTED),
        ("v", 13.8, False, True, C_MUTED),
        ("; ", 13.8, False, False, C_MUTED), ("Z", 13.8, False, True, C_MUTED),
        ("-aware rollout ranks candidates only; hidden physical truth is audit-only.", 13.8, False, False, C_MUTED),
    ]], align=PP_ALIGN.LEFT)

    OUT_PPTX.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(OUT_PPTX))
    export_with_system_fonts(OUT_PPTX, BASE)
    subprocess.run([
        "/opt/homebrew/bin/pdftoppm", "-png", "-r", "300", "-singlefile",
        str(OUT_PDF), str(BASE / "fig2_architecture")
    ], check=True)
    Image.open(OUT_PNG).convert("L").save(OUT_GRAY)
    print("Polished Fig 2 exported cleanly!")


if __name__ == "__main__":
    main()
