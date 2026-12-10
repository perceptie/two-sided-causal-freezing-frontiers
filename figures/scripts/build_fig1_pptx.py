"""Build Figure 1 (3D Warehouse Contention Scene + Dual-Track Protocol Clock) as native editable PPTX.

Authoring canvas: 2x scale (261.48 mm x 162.0 mm) -> embeds 1:1 at 31pc (130.74 mm x 81.0 mm).
The 3D local warehouse bay is rendered at 600 DPI in Blender from exact spatial_warehouse-16-6008
station coordinates; all labels, leaders, legends, timeline bars, and phase markers are native PPTX vectors.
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
IMG_3D = BASE / "masters" / "fig1a_warehouse_3d.png"
OUT_PPTX = BASE / "masters" / "fig1_scene_protocol.pptx"
OUT_PDF = BASE / "fig1_scene_protocol.pdf"
OUT_PNG = BASE / "fig1_scene_protocol.png"
OUT_GRAY = BASE / "fig1_scene_protocol_gray.png"

# Unified ORIJ Design Tokens
C_INK = RGBColor(0x20, 0x2A, 0x34)
C_MUTED = RGBColor(0x4A, 0x55, 0x62)
C_SLATE = RGBColor(0x62, 0x6E, 0x79)
C_FRAME = RGBColor(0x94, 0xA3, 0xB2)
C_COBALT = RGBColor(0x00, 0x5C, 0x91)   # WCAG >= 7.0:1 text & border
C_COBALT_BG = RGBColor(0xE6, 0xF2, 0xFA)
C_SKY = RGBColor(0x56, 0xB4, 0xE9)
C_VERM = RGBColor(0xB3, 0x4A, 0x00)     # WCAG >= 5.3:1 text & border
C_VERM_BG = RGBColor(0xFD, 0xEE, 0xE2)
C_AMBER = RGBColor(0x8A, 0x56, 0x00)    # WCAG >= 6.6:1 text & border
C_AMBER_BG = RGBColor(0xFF, 0xF5, 0xD9)
C_TEAL = RGBColor(0x00, 0x73, 0x54)     # WCAG >= 5.7:1 text & border
C_TEAL_BG = RGBColor(0xE5, 0xF6, 0xF0)
C_GRAY_BG = RGBColor(0xF5, 0xF7, 0xFA)
C_LIGHT_LINE = RGBColor(0xD5, 0xDD, 0xE5)
C_WHITE = RGBColor(0xFF, 0xFF, 0xFF)

FONT = "Times New Roman"


def strip_shadow(shp):
    shp.shadow.inherit = False
    el = shp._element
    spPr = el.spPr
    for child in list(spPr):
        if child.tag.endswith("effectLst"):
            spPr.remove(child)
    spPr.append(OxmlElement("a:effectLst"))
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
        el.set("w", "sm")
        el.set("len", "sm")
        ln.append(el)
    if head:
        el = OxmlElement("a:tailEnd")
        el.set("type", "triangle")
        el.set("w", "sm")
        el.set("len", "sm")
        ln.append(el)


def add_box(slide, x, y, w, h, fill, border, lw=1.4, dashed=False, rounded=True, radius=0.14):
    kind = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
    shp = slide.shapes.add_shape(kind, Mm(x), Mm(y), Mm(w), Mm(h))
    if rounded:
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


def add_dot(slide, cx, cy, d, fill, border=C_WHITE, lw=1.2):
    shp = slide.shapes.add_shape(MSO_SHAPE.OVAL, Mm(cx - d/2), Mm(cy - d/2), Mm(d), Mm(d))
    shp.fill.solid()
    shp.fill.fore_color.rgb = fill
    shp.line.color.rgb = border
    shp.line.width = Pt(lw)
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


def add_rich_lines(shp, lines, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE, pad_x=1.4, pad_y=0.7, space_after=1.2):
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


def add_textbox(slide, x, y, w, h, lines, align=PP_ALIGN.LEFT, valign=MSO_ANCHOR.MIDDLE, pad_x=0.3, pad_y=0.2, space_after=1.0):
    tb = slide.shapes.add_textbox(Mm(x), Mm(y), Mm(w), Mm(h))
    add_rich_lines(tb, lines, align=align, valign=valign, pad_x=pad_x, pad_y=pad_y, space_after=space_after)
    return tb


def add_line(slide, x1, y1, x2, y2, color, lw=1.4, dashed=False, head=False, tail=False):
    conn = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Mm(x1), Mm(y1), Mm(x2), Mm(y2))
    conn.line.color.rgb = color
    conn.line.width = Pt(lw)
    if dashed:
        set_dash(conn.line, "dash")
    if head or tail:
        add_arrow_end(conn, tail=tail, head=head)
    strip_shadow(conn)
    return conn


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
    prs.slide_height = Mm(166.0)   # exact 2x of 83.0 mm
    slide = prs.slides.add_slide(prs.slide_layouts[6])

    bg = slide.background
    bg.fill.solid()
    bg.fill.fore_color.rgb = C_WHITE

    # ==================================================================
    # PANEL (a): Orthographic 3D Local Bay + Operational Contention Card
    # ==================================================================
    add_textbox(slide, 1.5, 1.0, 258.0, 7.5, [[
        ("(a) ", 20.0, True, False, C_INK),
        ("Local multi-robot contention in ", 17.5, True, False, C_INK),
        ("spatial_warehouse-16-6008", 16.5, False, True, C_INK),
        (" (exact 6×4 bay coordinates)", 15.5, False, False, C_MUTED),
    ]], align=PP_ALIGN.LEFT)

    # Place high-res 600 DPI Blender 3D render cleanly on the left 64% of Panel (a)
    img_x, img_y, img_w = 2.0, 9.2, 162.0
    img_h = img_w * (1350.0 / 2400.0)  # 91.125 mm
    slide.shapes.add_picture(str(IMG_3D), Mm(img_x), Mm(img_y), width=Mm(img_w), height=Mm(img_h))

    # Crisp native PPTX callout badges anchored cleanly around the 3D scene (ZERO overlap over robots/stations!)
    # Context stations s0 (far-left) and s3 (top-left)
    add_textbox(slide, 4.5, 45.5, 16.0, 6.5, [
        [("s", 14.5, True, True, C_SLATE), ("0", 10.5, True, False, C_SLATE, -25000)],
    ], align=PP_ALIGN.CENTER)
    add_textbox(slide, 46.5, 10.5, 16.0, 6.5, [
        [("s", 14.5, True, True, C_SLATE), ("3", 10.5, True, False, C_SLATE, -25000)],
    ], align=PP_ALIGN.CENTER)

    # Active station s4 (top-right, vermilion — Task 20 core)
    b_s4 = add_box(slide, 114.5, 11.2, 48.0, 12.8, C_VERM_BG, C_VERM, lw=1.4, radius=0.18)
    add_rich_lines(b_s4, [
        [("s", 13.8, True, True, C_VERM), ("4", 10.2, True, False, C_VERM, -25000),
         (": Task 20 (core)", 13.8, True, False, C_INK)],
        [("team {", 12.2, False, False, C_MUTED), ("r", 12.2, False, True, C_MUTED),
         ("1", 9.2, False, False, C_MUTED, -25000), (", ", 12.2, False, False, C_MUTED),
         ("r", 12.2, True, True, C_VERM), ("7", 9.2, True, False, C_VERM, -25000),
         (", ", 12.2, False, False, C_MUTED), ("r", 12.2, False, True, C_MUTED),
         ("12", 9.2, False, False, C_MUTED, -25000), ("}", 12.2, False, False, C_MUTED)],
    ], pad_x=1.0, pad_y=0.5, space_after=0.6)
    add_line(slide, 114.5, 22.0, 107.0, 29.0, C_VERM, lw=1.3, head=True)

    # Leased robot r7 (center-right vermilion turret + ring)
    b_r7 = add_box(slide, 119.0, 44.5, 44.5, 12.8, C_VERM_BG, C_VERM, lw=1.6, radius=0.18)
    add_rich_lines(b_r7, [
        [("Lease ", 13.8, True, False, C_VERM), ("r", 13.8, True, True, C_VERM),
         ("7", 10.2, True, False, C_VERM, -25000), (" (1 lock)", 13.8, True, False, C_INK)],
        [("vetoes new starts on ", 12.0, False, False, C_MUTED), ("r", 12.0, False, True, C_MUTED),
         ("7", 9.0, False, False, C_MUTED, -25000)],
    ], pad_x=1.0, pad_y=0.5, space_after=0.6)
    add_line(slide, 119.0, 52.5, 108.5, 57.5, C_VERM, lw=1.5, head=True)

    # Active station s1 (mid-left amber — Task 13 optional, already started!)
    b_s1 = add_box(slide, 1.8, 70.5, 50.5, 12.8, C_AMBER_BG, C_AMBER, lw=1.4, radius=0.18)
    add_rich_lines(b_s1, [
        [("s", 13.8, True, True, C_AMBER), ("1", 10.2, True, False, C_AMBER, -25000),
         (": Task 13 (opt.)", 13.8, True, False, C_INK)],
        [("team {", 12.2, False, False, C_MUTED), ("r", 12.2, False, True, C_MUTED),
         ("1", 9.2, False, False, C_MUTED, -25000), (", ", 12.2, False, False, C_MUTED),
         ("r", 12.2, True, True, C_VERM), ("7", 9.2, True, False, C_VERM, -25000),
         (", ", 12.2, False, False, C_MUTED), ("r", 12.2, False, True, C_MUTED),
         ("11", 9.2, False, False, C_MUTED, -25000), ("}", 12.2, False, False, C_MUTED)],
    ], pad_x=1.0, pad_y=0.5, space_after=0.6)
    add_line(slide, 45.0, 70.5, 54.5, 65.5, C_AMBER, lw=1.3, head=True)

    # Active station s2 (bottom-right cobalt — Trigger Task 6 & Unreported Task 94)
    b_s2 = add_box(slide, 118.0, 74.5, 52.0, 13.8, C_COBALT_BG, C_COBALT, lw=1.5, radius=0.18)
    add_rich_lines(b_s2, [
        [("s", 13.8, True, True, C_COBALT), ("2", 10.2, True, False, C_COBALT, -25000),
         (": Tasks 6 & 94", 13.8, True, False, C_INK)],
        [("6: {", 12.0, False, False, C_MUTED), ("r", 12.0, False, True, C_MUTED),
         ("0", 9.0, False, False, C_MUTED, -25000), (",", 12.0, False, False, C_MUTED),
         ("r", 12.0, True, True, C_VERM), ("7", 9.0, True, False, C_VERM, -25000),
         ("}; 94: {", 12.0, False, False, C_MUTED), ("r", 12.0, False, True, C_MUTED),
         ("1", 9.0, False, False, C_MUTED, -25000), (",", 12.0, False, False, C_MUTED),
         ("r", 12.0, True, True, C_VERM), ("7", 9.0, True, False, C_VERM, -25000), ("}", 12.0, False, False, C_MUTED)],
    ], pad_x=1.0, pad_y=0.5, space_after=0.6)
    add_line(slide, 118.0, 81.5, 110.5, 81.5, C_COBALT, lw=1.4, head=True)

    # Shared carrier r1 tag cleanly below r1
    b_r1 = add_box(slide, 55.5, 86.2, 33.0, 8.8, C_WHITE, C_COBALT, lw=1.2, radius=0.22)
    add_rich_lines(b_r1, [
        [("r", 13.2, True, True, C_COBALT), ("1", 9.8, True, False, C_COBALT, -25000),
         (" (shared)", 12.8, False, False, C_INK)],
    ], pad_x=0.6, pad_y=0.3)
    add_line(slide, 77.0, 86.2, 83.2, 76.5, C_COBALT, lw=1.2, head=True)

    # Right-side Compact Operational Key & Role Legend Card (x=172..259.5, y=10..95)
    add_box(slide, 172.0, 10.0, 87.5, 86.0, C_GRAY_BG, C_FRAME, lw=1.2, dashed=True, radius=0.06)
    add_textbox(slide, 175.0, 11.4, 81.5, 6.0, [
        ("Why online repair conflicts", 14.8, True, False, C_INK),
    ], align=PP_ALIGN.LEFT)

    # Three crisp numbered operational takeaways (100% faithful to spatial_warehouse-16-6008 trace!)
    add_textbox(slide, 175.0, 18.0, 82.0, 48.0, [
        [("1. Unreported start (in Z): ", 12.2, True, False, C_VERM),
         ("Task 94 ran [0, 10] on ", 11.8, False, False, C_INK),
         ("s", 11.8, False, True, C_INK), ("2", 9.0, False, False, C_INK, -25000),
         (" without report by cutoff ", 11.8, False, False, C_INK),
         ("t", 11.8, False, True, C_INK), ("trig", 8.8, False, False, C_INK, -25000),
         (" = 66.", 11.8, False, False, C_INK)],
        [("2. Sparse-log hazard: ", 12.2, True, False, C_AMBER),
         ("Task 13 ran [26, 43] on ", 11.8, False, False, C_INK),
         ("s", 11.8, False, True, C_INK), ("1", 9.0, False, False, C_INK, -25000),
         (" unlogged; old dispatch stays live during (66, 69].", 11.8, False, False, C_INK)],
        [("3. Surgical protection: ", 12.2, True, False, C_COBALT),
         ("Old-Edge holds 11 locks & aborts; FAPR-2S strips 94, proves 94→20 (", 11.8, False, False, C_INK),
         ("ℓ", 11.8, False, False, C_INK), ("−", 8.8, False, False, C_INK, 28000),
         ("20", 8.8, False, False, C_INK, -25000), ("=71>", 11.8, False, False, C_INK),
         ("a", 11.8, False, True, C_INK), ("), holds ", 11.8, False, False, C_INK),
         ("r", 11.8, True, True, C_VERM), ("7", 9.0, True, False, C_VERM, -25000),
         (" only.", 11.8, False, False, C_INK)],
    ], align=PP_ALIGN.LEFT, valign=MSO_ANCHOR.TOP, space_after=1.8)

    # Compact visual role swatch key inside bottom of right card
    add_line(slide, 175.5, 69.5, 256.0, 69.5, C_LIGHT_LINE, lw=1.0)
    add_textbox(slide, 175.0, 70.6, 81.5, 5.4, [
        ("Heterogeneous fleet & exclusive stations", 12.4, True, True, C_MUTED),
    ], align=PP_ALIGN.LEFT)

    def add_swatch(x, y, col, label):
        add_box(slide, x, y + 0.8, 4.6, 3.8, col, C_INK, lw=0.7, radius=0.2)
        add_textbox(slide, x + 5.8, y, 36.5, 5.4, [(label, 11.8, False, False, C_INK)], align=PP_ALIGN.LEFT)

    add_swatch(175.5, 77.2, C_COBALT, "Role 0: r0, r1")
    add_swatch(217.5, 77.2, C_VERM, "Role 1 lease: r7")
    add_swatch(175.5, 84.4, C_SKY, "Role 2: r11, r12")
    add_swatch(217.5, 84.4, C_AMBER, "Active: s1, s2, s4")

    # Divider between Panel (a) and Panel (b)
    add_line(slide, 2.0, 99.0, 259.5, 99.0, C_LIGHT_LINE, lw=1.1)

    # ==================================================================
    # PANEL (b): WEAVE-Style Dual-Track Execution & Protocol Clock
    # ==================================================================
    add_textbox(slide, 1.5, 100.5, 258.0, 7.2, [[
        ("(b) ", 20.0, True, False, C_INK),
        ("Shared protocol clock (", 17.5, True, False, C_INK),
        ("t", 17.5, True, True, C_INK), ("trig", 12.5, True, False, C_INK, -25000),
        (" = 66, ", 17.5, True, False, C_INK),
        ("a", 17.5, True, True, C_INK), (" = 69, ", 17.5, True, False, C_INK),
        ("b", 17.5, True, True, C_INK), (" = 82, ", 17.5, True, False, C_INK),
        ("c", 17.5, True, True, C_INK), (" = 88; ", 17.5, True, False, C_INK),
        ("λ", 17.5, True, False, C_INK), (" = 3)", 17.5, True, False, C_INK),
    ]], align=PP_ALIGN.LEFT)

    # Horizontal mapping for Panel (b):
    # Left track labels: x=2..41 mm
    # Compressed past [0..10]: x=44..72 mm | break "//" at x=75..81 mm
    # Linear focal window [60..92]: x=84..254 mm  (5.3125 mm per time unit!)
    def tx_map(t):
        return 84.0 + (t - 60.0) * (170.0 / 32.0)

    x_trig = tx_map(66.0)   # 115.875
    x_a    = tx_map(69.0)   # 131.8125
    x_71   = tx_map(71.0)   # 142.4375
    x_b    = tx_map(82.0)   # 200.875
    x_85   = tx_map(85.0)   # 216.8125
    x_c    = tx_map(88.0)   # 232.75

    y_tr1_top, y_tr1_h = 113.0, 17.5   # Track 1: Physical floor / old dispatch
    y_tr2_top, y_tr2_h = 135.0, 17.5   # Track 2: Repair & lease control plane
    y_axis = 155.5

    # Track background lanes
    add_box(slide, 43.0, y_tr1_top, 215.0, y_tr1_h, C_GRAY_BG, C_LIGHT_LINE, lw=0.9, rounded=False)
    add_box(slide, 43.0, y_tr2_top, 215.0, y_tr2_h, C_GRAY_BG, C_LIGHT_LINE, lw=0.9, rounded=False)

    # Shaded windows spanning across Track 1 (and/or both tracks)
    # In-flight unguarded window (t_trig=66 .. a=69): pale amber
    add_box(slide, x_trig, y_tr1_top, x_a - x_trig, y_tr1_h, C_AMBER_BG, None, rounded=False)
    # Active hold window (a=69 .. b=82): pale cobalt
    add_box(slide, x_a, y_tr1_top, x_b - x_a, y_tr1_h, C_COBALT_BG, None, rounded=False)
    # Commit verification gap (b=82 .. c=88): pale teal
    add_box(slide, x_b, y_tr2_top, x_c - x_b, y_tr2_h, C_TEAL_BG, None, rounded=False)

    # Left Track Labels
    add_textbox(slide, 1.5, y_tr1_top, 40.5, y_tr1_h, [
        ("Physical Floor", 14.2, True, False, C_INK),
        ("(old dispatch)", 12.6, False, True, C_MUTED),
    ], align=PP_ALIGN.RIGHT)
    add_textbox(slide, 1.5, y_tr2_top, 40.5, y_tr2_h, [
        ("Control Plane", 14.2, True, False, C_COBALT),
        ("(lease / commit)", 12.6, False, True, C_MUTED),
    ], align=PP_ALIGN.RIGHT)

    # Vertical dashed phase-alignment lines BEHIND boxes across both tracks (WEAVE grammar!)
    for xp, col in [(x_trig, C_INK), (x_a, C_COBALT), (x_b, C_VERM), (x_c, C_TEAL)]:
        add_line(slide, xp, y_tr1_top - 4.0, xp, y_axis, col, lw=1.35, dashed=True)

    # Track 1 physical events & task bars
    # Unobserved past runs: Task 94 [0,10] (in Z) & Task 13 [26,43] (unobserved opt.)
    b_t94 = add_box(slide, 43.6, y_tr1_top + 1.2, 31.0, 15.1, C_VERM_BG, C_VERM, lw=1.4, dashed=True, radius=0.14)
    add_rich_lines(b_t94, [
        [("94 [0,10] ∈ Z", 11.2, True, False, C_VERM)],
        [("13 [26,43] unlog.", 10.6, False, True, C_INK)],
    ], pad_x=0.3, pad_y=0.25, space_after=0.3)

    # Axis break symbol "//" between compressed [0..43] and [60..92]
    add_textbox(slide, 74.5, y_tr1_top + 2.5, 8.5, 12.0, [("//", 16.0, True, False, C_SLATE)], align=PP_ALIGN.CENTER)
    add_textbox(slide, 74.5, y_tr2_top + 2.5, 8.5, 12.0, [("//", 16.0, True, False, C_SLATE)], align=PP_ALIGN.CENTER)

    # Task 6 finishing at t_trig=66
    b_t6 = add_box(slide, 84.5, y_tr1_top + 2.5, x_trig - 85.2, 12.5, C_COBALT_BG, C_COBALT, lw=1.3, radius=0.14)
    add_rich_lines(b_t6, [
        [("Task 6 ends", 12.0, True, False, C_COBALT)],
        [("at ", 11.2, False, False, C_INK), ("t", 11.2, False, True, C_INK),
         ("trig", 8.5, False, False, C_INK, -25000), (" = 66", 11.2, False, False, C_INK)],
    ], pad_x=0.4, pad_y=0.3, space_after=0.2)

    # In-flight label inside (66..69)
    add_textbox(slide, x_trig - 1.5, y_tr1_top + 0.8, (x_a - x_trig) + 3.0, 15.8, [
        ("in-", 11.0, True, False, C_AMBER),
        ("flight", 11.0, True, False, C_AMBER),
    ], align=PP_ALIGN.CENTER, space_after=0.2)

    # Task 20 floor 71 > a=69 during active hold window
    b_t20 = add_box(slide, x_71 - 2.0, y_tr1_top + 2.2, x_b - x_71 + 0.5, 13.0, C_WHITE, C_COBALT, lw=1.4, radius=0.14)
    add_rich_lines(b_t20, [
        [("Lease r", 12.0, True, False, C_VERM), ("7", 9.0, True, False, C_VERM, -25000),
         (" active (a, b]", 12.0, True, False, C_COBALT)],
        [("Task 20: ℓ", 11.2, False, False, C_INK), ("−", 8.5, False, False, C_INK, 28000),
         (" = 71 > a (safe)", 11.2, False, False, C_INK)],
    ], pad_x=0.5, pad_y=0.3, space_after=0.3)

    # Post-commit installed plan after c=88
    b_inst = add_box(slide, x_c + 1.5, y_tr1_top + 2.5, 23.0, 12.5, C_TEAL_BG, C_TEAL, lw=1.4, radius=0.14)
    add_rich_lines(b_inst, [
        [("New plan", 12.0, True, False, C_TEAL)],
        [("8/9 edits", 11.2, False, False, C_INK)],
    ], pad_x=0.4, pad_y=0.3, space_after=0.2)

    # Track 2 control-plane actions (drawn OVER vertical lines so zero line crosses text!)
    b_c1 = add_box(slide, 84.5, y_tr2_top + 2.5, x_a - 85.8, 12.5, C_WHITE, C_SLATE, lw=1.2, radius=0.14)
    add_rich_lines(b_c1, [
        [("FAPR-2S on prefix v", 12.0, True, False, C_INK)],
        [("strip 94; select lock r", 11.0, False, False, C_MUTED), ("7", 8.4, False, False, C_MUTED, -25000)],
    ], pad_x=0.5, pad_y=0.3, space_after=0.2)

    b_c2 = add_box(slide, x_a + 1.5, y_tr2_top + 2.5, x_b - x_a - 3.0, 12.5, C_VERM_BG, C_VERM, lw=1.4, radius=0.14)
    add_rich_lines(b_c2, [
        [("Hold window: 1 lock (r", 12.0, True, False, C_VERM), ("7", 9.0, True, False, C_VERM, -25000),
         (")", 12.0, True, False, C_VERM)],
        [("vs. Old-Edge 11 locks", 11.2, False, True, C_MUTED)],
    ], pad_x=0.5, pad_y=0.3, space_after=0.2)

    b_c3 = add_box(slide, x_b + 1.2, y_tr2_top + 2.5, x_c - x_b - 2.4, 12.5, C_TEAL_BG, C_TEAL, lw=1.4, radius=0.14)
    add_rich_lines(b_c3, [
        [("PREPARE", 11.8, True, False, C_TEAL)],
        [("drop 13; 5/5 core", 10.6, False, False, C_INK)],
    ], pad_x=0.3, pad_y=0.3, space_after=0.2)

    b_c4 = add_box(slide, x_c + 1.5, y_tr2_top + 2.5, 23.0, 12.5, C_TEAL_BG, C_TEAL, lw=1.5, radius=0.14)
    add_rich_lines(b_c4, [
        [("COMMIT", 12.0, True, False, C_TEAL)],
        [("at c = 88", 11.2, False, False, C_INK)],
    ], pad_x=0.4, pad_y=0.3, space_after=0.2)

    # Phase markers on timeline axis + crisp non-overlapping labels
    add_line(slide, 43.0, y_axis, 258.0, y_axis, C_INK, lw=1.4, head=True)
    for xp, col in [(x_trig, C_INK), (x_a, C_COBALT), (x_b, C_VERM), (x_85, C_SLATE), (x_c, C_TEAL)]:
        add_dot(slide, xp, y_axis, 4.2, col, C_WHITE, lw=1.0)

    # Bottom axis tick labels (well-separated; OE abort badge neatly centered above Track 1 gap!)
    add_textbox(slide, 43.0, y_axis + 1.8, 32.0, 7.2, [("t = 0 .. 43", 13.0, False, False, C_MUTED)], align=PP_ALIGN.CENTER)
    add_textbox(slide, x_trig - 14.0, y_axis + 1.8, 28.0, 7.2, [[
        ("t", 12.6, True, True, C_INK), ("trig", 9.4, True, False, C_INK, -25000), ("=66", 12.6, True, False, C_INK)
    ]], align=PP_ALIGN.CENTER)
    add_textbox(slide, x_a - 11.0, y_axis + 1.8, 22.0, 7.2, [[
        ("a", 12.6, True, True, C_COBALT), ("=69", 12.6, True, False, C_COBALT)
    ]], align=PP_ALIGN.CENTER)
    add_textbox(slide, x_b - 11.0, y_axis + 1.8, 22.0, 7.2, [[
        ("b", 12.6, True, True, C_VERM), ("=82", 12.6, True, False, C_VERM)
    ]], align=PP_ALIGN.CENTER)
    add_textbox(slide, x_85 - 5.5, y_axis + 1.8, 11.0, 7.2, [
        ("85", 11.6, True, False, C_SLATE),
    ], align=PP_ALIGN.CENTER)
    add_textbox(slide, x_c - 11.0, y_axis + 1.8, 22.0, 7.2, [[
        ("c", 12.6, True, True, C_TEAL), ("=88", 12.6, True, False, C_TEAL)
    ]], align=PP_ALIGN.CENTER)
    # Clean Old-Edge abort badge inside Track 1's open space between b=82 and c=88!
    b_oe = add_box(slide, x_b + 1.8, y_tr1_top + 2.5, x_c - x_b - 3.6, 12.5, C_WHITE, C_SLATE, lw=1.1, dashed=True, radius=0.14)
    add_rich_lines(b_oe, [
        [("Old-Edge", 11.2, True, False, C_SLATE)],
        [("NEG ACK (85)", 10.2, False, True, C_SLATE)],
    ], pad_x=0.3, pad_y=0.3, space_after=0.2)

    # Top tiny phase headers above vertical alignment lines
    add_textbox(slide, x_trig - 12.0, y_tr1_top - 6.8, 24.0, 5.5, [("cutoff", 11.8, True, True, C_INK)], align=PP_ALIGN.CENTER)
    add_textbox(slide, x_a - 12.0, y_tr1_top - 6.8, 24.0, 5.5, [("activate", 11.8, True, True, C_COBALT)], align=PP_ALIGN.CENTER)
    add_textbox(slide, x_b - 12.0, y_tr1_top - 6.8, 24.0, 5.5, [("verify", 11.8, True, True, C_VERM)], align=PP_ALIGN.CENTER)
    add_textbox(slide, x_c - 12.0, y_tr1_top - 6.8, 24.0, 5.5, [("install", 11.8, True, True, C_TEAL)], align=PP_ALIGN.CENTER)

    OUT_PPTX.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(OUT_PPTX))
    export_with_system_fonts(OUT_PPTX, BASE)
    subprocess.run([
        "/opt/homebrew/bin/pdftoppm", "-png", "-r", "300", "-singlefile",
        str(OUT_PDF), str(BASE / "fig1_scene_protocol")
    ], check=True)
    Image.open(OUT_PNG).convert("L").save(OUT_GRAY)
    print("Fig 1 PPTX + PDF + PNG + Gray exported cleanly!")


if __name__ == "__main__":
    main()
