import os
import datetime
import pymupdf as fitz

PT_TO_MM = 25.4 / 72.0
MM_TO_PT = 72.0 / 25.4


def _fit_font_size(font_obj, text, max_width, start_size=9.5, min_size=4.5):
    """Returns the largest font size <= start_size that fits within max_width."""
    sz = start_size
    while sz > min_size:
        w = font_obj.text_length(str(text), fontsize=sz)
        if w <= max_width:
            return sz
        sz -= 0.25
    return min_size


def generate_approval_pdf(
    source_file_path=None,
    preview_image_path=None,
    data=None,
    output_pdf_path=None
):
    if data is None:
        data = {}

    doc = fitz.open()
    # A4 Landscape: 841.89 x 595.28 pt (297 x 210 mm)
    page_w = 841.89
    page_h = 595.28
    page = doc.new_page(width=page_w, height=page_h)

    # Fonts
    font_bold = "core/fonts/DejaVuSans-Bold.ttf" if os.path.exists("core/fonts/DejaVuSans-Bold.ttf") else None
    font_reg = "core/fonts/DejaVuSans.ttf" if os.path.exists("core/fonts/DejaVuSans.ttf") else None

    fname_bold = "CustomBold"
    fname_reg = "CustomReg"
    if font_bold and font_reg:
        page.insert_font(fontname=fname_bold, fontfile=font_bold)
        page.insert_font(fontname=fname_reg, fontfile=font_reg)
        fobj_bold = fitz.Font(fontfile=font_bold)
        fobj_reg = fitz.Font(fontfile=font_reg)
    else:
        fname_bold = "hebo"
        fname_reg = "helv"
        fobj_bold = fitz.Font("hebo")
        fobj_reg = fitz.Font("helv")

    # Colors matched to sample template
    c_header_cyan = (0.0, 0.682, 0.937)     # #00aeef
    c_light_cyan = (0.553, 0.847, 0.973)     # #8dd8f8
    c_yellow = (1.0, 0.949, 0.0)             # #fff200
    c_red_border = (0.925, 0.110, 0.141)     # #ed1c24
    c_red_text = (0.824, 0.137, 0.165)       # #d2232a
    c_dark = (0.137, 0.122, 0.125)           # #231f20
    c_white = (1.0, 1.0, 1.0)
    c_magenta = (0.925, 0.0, 0.549)          # #ec008c

    # Extract fields with defaults
    today_str = data.get("date") or datetime.date.today().strftime("%d.%m.%Y")
    filename_str = data.get("filename") or "макет_етикетки"
    label_w = float(data.get("label_width", 72.0))
    label_h = float(data.get("label_height", 36.0))
    shape = data.get("shape", "rect")
    is_circle = shape in ("circle", "round")
    if is_circle:
        dims_str = f"{label_w:g}x{label_h:g}мм"
    else:
        dims_str = f"{label_w:g}x{label_h:g}мм"
    circulation_str = f"{data.get('circulation', '10000')} шт"
    roll_w_str = f"{data.get('roll_width', '330')} мм"
    exit_w_str = data.get("exit_width", "")
    knife_str = data.get("knife", "")
    material_str = data.get("material", "білий глянцевий поліпропілен")
    glue_type = data.get("glue", "acrylic")
    applicator_type = data.get("application_type", "auto")
    labels_per_roll_raw = str(data.get("labels_per_roll") or "").strip()
    labels_per_roll_str = labels_per_roll_raw if (not labels_per_roll_raw or "шт" in labels_per_roll_raw or "мм" in labels_per_roll_raw) else f"{labels_per_roll_raw} шт"
    gap_str = data.get("gap", "4 мм (стандарт)")
    lanes_raw = str(data.get("lanes", "1 шт")).strip()
    lanes_str = lanes_raw if "шт" in lanes_raw else f"{lanes_raw} шт"
    core_raw = str(data.get("core", "76")).replace("мм", "").strip()
    core_str = f"{core_raw} мм"
    manager_str = data.get("manager", "")
    designer_str = data.get("designer", "")
    approved_str = data.get("approved_by", "")
    approval_date_str = data.get("approval_date", "")
    pantone_str = data.get("pantone", "відсутні")
    no_branding = bool(data.get("no_branding", False))
    raw_show_cut = data.get("show_cut_contour", True)
    show_cut_contour = raw_show_cut if isinstance(raw_show_cut, bool) else str(raw_show_cut).lower() not in ("false", "0", "no")
    cut_contour_points = data.get("cut_contour_points")
    if not isinstance(cut_contour_points, list) or len(cut_contour_points) < 3:
        cut_contour_points = None
    winding_scheme = int(data.get("winding_scheme", 1))
    rot_map = {1: 0, 2: 180, 3: 90, 4: 270}
    if "roll_rotation" in data and data.get("roll_rotation") not in (None, ""):
        layout_rot = int(float(data.get("roll_rotation"))) % 360
    else:
        layout_rot = rot_map.get(winding_scheme, 0)

    # =========================================================================
    # 1. TOP HEADER BANNER
    # =========================================================================
    page.draw_rect(fitz.Rect(0, 0, page_w, 44.8), color=None, fill=c_header_cyan)

    title_text = "ТЕХНІЧНЕ ЗАВДАННЯ НА ВИГОТОВЛЕННЯ ЕТИКЕТКИ ЦИФРОВИЙ РУЛОННИЙ ДРУК"
    title_sz = _fit_font_size(fobj_bold, title_text, 654, start_size=16.0, min_size=11.0)
    page.insert_text(fitz.Point(14, 28), title_text, fontname=fname_bold, fontsize=title_sz, color=c_white)

    page.insert_text(fitz.Point(676, 28), "ДАТА:", fontname=fname_bold, fontsize=13.0, color=c_white)
    date_rect = fitz.Rect(728, 14, 830, 34)
    page.draw_rect(date_rect, color=c_dark, fill=c_white, width=1.0)
    page.insert_text(fitz.Point(date_rect.x0 + 11, date_rect.y0 + 14), today_str, fontname=fname_bold, fontsize=11.5, color=c_dark)

    # =========================================================================
    # 2. SUBHEADER (Filename + Cut Contour)
    # =========================================================================
    sb_x0 = 524
    page.draw_rect(fitz.Rect(0, 44.8, sb_x0, 68), color=None, fill=c_light_cyan)
    page.insert_text(fitz.Point(14, 61), "Назва файлу", fontname=fname_bold, fontsize=11.5, color=c_dark)

    fn_rect = fitz.Rect(108, 48, 342, 65)
    page.draw_rect(fn_rect, color=c_dark, fill=c_white, width=1.0)
    fn_sz = _fit_font_size(fobj_bold, filename_str, fn_rect.width - 10, start_size=9.5, min_size=5.0)
    page.insert_text(fitz.Point(fn_rect.x0 + 6, fn_rect.y0 + 12), filename_str, fontname=fname_bold, fontsize=fn_sz, color=c_dark)

    # Cut Contour Box (Yellow with Magenta Dashed Line)
    cut_box = fitz.Rect(350, 48, 516, 65)
    page.draw_rect(cut_box, color=c_magenta, fill=c_yellow, width=1.0)
    page.insert_text(fitz.Point(cut_box.x0 + 8, cut_box.y0 + 12), "Контур різу", fontname=fname_bold, fontsize=10.5, color=c_dark)
    page.draw_line(
        fitz.Point(cut_box.x0 + 82, cut_box.y0 + 8.5),
        fitz.Point(cut_box.x1 - 8, cut_box.y0 + 8.5),
        color=c_magenta,
        width=2.0,
        dashes="[4 3] 0"
    )

    # =========================================================================
    # 3. RIGHT SIDEBAR (Shifted left for large labels and wide 192pt value boxes)
    # =========================================================================
    page.draw_rect(fitz.Rect(sb_x0, 44.8, page_w, page_h), color=None, fill=c_light_cyan)

    def draw_param_row(label_lines, y_center, box_x0=638, box_w=192, box_h=17, val="", val_color=c_red_text, font_sz=10.5):
        box_rect = fitz.Rect(box_x0, y_center - box_h / 2, box_x0 + box_w, y_center + box_h / 2)
        if isinstance(label_lines, str):
            label_lines = [label_lines]

        lbl_max_w = box_x0 - (sb_x0 + 12)
        if len(label_lines) == 1:
            l_sz = _fit_font_size(fobj_bold, label_lines[0], lbl_max_w, start_size=11.5, min_size=8.5)
            page.insert_text(fitz.Point(sb_x0 + 6, y_center + 4), label_lines[0], fontname=fname_bold, fontsize=l_sz, color=c_dark)
        else:
            l0_sz = _fit_font_size(fobj_bold, label_lines[0], lbl_max_w, start_size=10.5, min_size=8.0)
            l1_sz = _fit_font_size(fobj_bold, label_lines[1], lbl_max_w, start_size=10.5, min_size=8.0)
            l_sz = min(l0_sz, l1_sz)
            page.insert_text(fitz.Point(sb_x0 + 6, y_center - 2.2), label_lines[0], fontname=fname_bold, fontsize=l_sz, color=c_dark)
            page.insert_text(fitz.Point(sb_x0 + 6, y_center + 10.2), label_lines[1], fontname=fname_bold, fontsize=l_sz, color=c_dark)

        page.draw_rect(box_rect, color=c_dark, fill=c_white, width=1.0)
        if val:
            fit_sz = _fit_font_size(fobj_bold, str(val), box_w - 10, start_size=font_sz, min_size=5.0)
            page.insert_text(fitz.Point(box_rect.x0 + 5, box_rect.y0 + box_h - 4.8), str(val), fontname=fname_bold, fontsize=fit_sz, color=val_color)
        return box_rect

    # Block 1: Print run, roll dimensions, material
    draw_param_row("Тираж, шт", 84, val=circulation_str)

    # Вихід з рулону & Ніж
    draw_param_row(["Вихід з рулону", "(ширина, мм)"], 111, box_w=84, val=exit_w_str)
    page.insert_text(fitz.Point(732, 115), "НІЖ", fontname=fname_bold, fontsize=11.0, color=c_dark)
    page.draw_rect(fitz.Rect(764, 102.5, 830, 119.5), color=c_dark, fill=c_white, width=1.0)
    if knife_str:
        k_sz = _fit_font_size(fobj_bold, knife_str, 56, start_size=10.0, min_size=6.0)
        page.insert_text(fitz.Point(769, 115), knife_str, fontname=fname_bold, fontsize=k_sz, color=c_red_text)

    draw_param_row("Ширина, мм", 138, box_w=84, val=roll_w_str)
    draw_param_row("Матеріал", 163, val=material_str, font_sz=9.8)

    # Block 2: Glue & Applicator
    # Клей: Акрил + / Каучук
    page.insert_text(fitz.Point(sb_x0 + 6, 196), "Клей", fontname=fname_bold, fontsize=11.5, color=c_dark)
    page.insert_text(fitz.Point(638, 196), "Акрил", fontname=fname_bold, fontsize=10.0, color=c_dark)
    b_akr = fitz.Rect(682, 184, 700, 200)
    page.draw_rect(b_akr, color=c_dark, fill=c_white, width=1.0)
    if glue_type == "acrylic":
        page.insert_text(fitz.Point(b_akr.x0 + 4.5, b_akr.y0 + 12), "+", fontname=fname_bold, fontsize=12.0, color=c_red_text)

    page.insert_text(fitz.Point(722, 196), "Каучук", fontname=fname_bold, fontsize=10.0, color=c_dark)
    b_kauc = fitz.Rect(776, 184, 794, 200)
    page.draw_rect(b_kauc, color=c_dark, fill=c_white, width=1.0)
    if glue_type == "rubber":
        page.insert_text(fitz.Point(b_kauc.x0 + 4.5, b_kauc.y0 + 12), "+", fontname=fname_bold, fontsize=12.0, color=c_red_text)

    # Поклейщик: Автм. + / Ручний
    page.insert_text(fitz.Point(sb_x0 + 6, 222), "Поклейщик", fontname=fname_bold, fontsize=11.5, color=c_dark)
    page.insert_text(fitz.Point(638, 222), "Автм.", fontname=fname_bold, fontsize=10.0, color=c_dark)
    b_avt = fitz.Rect(682, 210, 700, 226)
    page.draw_rect(b_avt, color=c_dark, fill=c_white, width=1.0)
    if applicator_type == "auto":
        page.insert_text(fitz.Point(b_avt.x0 + 4.5, b_avt.y0 + 12), "+", fontname=fname_bold, fontsize=12.0, color=c_red_text)

    page.insert_text(fitz.Point(722, 222), "Ручний", fontname=fname_bold, fontsize=10.0, color=c_dark)
    b_ruch = fitz.Rect(776, 210, 794, 226)
    page.draw_rect(b_ruch, color=c_dark, fill=c_white, width=1.0)
    if applicator_type == "manual":
        page.insert_text(fitz.Point(b_ruch.x0 + 4.5, b_ruch.y0 + 12), "+", fontname=fname_bold, fontsize=12.0, color=c_red_text)

    # Block 3: Winding & Roll Specs
    draw_param_row(["К-сть. етикеток", "в рулоні, шт"], 249, val=labels_per_roll_str)
    draw_param_row(["Відстань між", "етикетками,мм"], 279, val=gap_str, font_sz=10.0)
    draw_param_row(["Кількість рядів", "в рулоні, шт"], 309, val=lanes_str)
    draw_param_row("Втулка, мм", 336, val=core_str)

    # Block 4: Signature Fields
    sig_fields = [
        ("Менеджер:", manager_str, 366),
        ("Дизайнер:", designer_str, 391),
        ("Затвердив:", approved_str, 416),
        ("Дата:", approval_date_str, 441),
    ]
    for lbl, val, y in sig_fields:
        page.insert_text(fitz.Point(sb_x0 + 6, y + 4), lbl, fontname=fname_bold, fontsize=11.5, color=c_dark)
        b_sig = fitz.Rect(638, y - 9, 830, y + 9)
        page.draw_rect(b_sig, color=c_dark, fill=c_white, width=1.0)
        if val:
            s_sz = _fit_font_size(fobj_reg, val, b_sig.width - 10, start_size=9.5, min_size=6.5)
            page.insert_text(fitz.Point(b_sig.x0 + 6, b_sig.y0 + 13), val, fontname=fname_reg, fontsize=s_sz, color=c_dark)

    # Block 5: Yellow Attention Warning Box
    warn_rect = fitz.Rect(sb_x0 + 10, 466, 830, 584)
    page.draw_rect(warn_rect, color=c_red_border, fill=c_yellow, width=1.5)
    page.insert_text(fitz.Point(warn_rect.x0 + 12, warn_rect.y0 + 18), "Будь ласка, будьте уважні!", fontname=fname_bold, fontsize=12.5, color=c_dark)

    warn_lines = [
        "Після затвердження макета Замовник несе",
        "відповідальність за правильність всієї вказаної",
        "інформації, а саме: дані по матеріалу, розміри",
        "та конфігурація етикетки, намотка, текстова",
        "інформація, штрих-код, наявність та",
        "розташування знаків та елементів дизайну."
    ]
    wy = warn_rect.y0 + 36
    for wl in warn_lines:
        page.insert_text(fitz.Point(warn_rect.x0 + 12, wy), wl, fontname=fname_reg, fontsize=10.0, color=c_dark)
        wy += 14.0

    # =========================================================================
    # 4. MIDDLE STRIP: CMYK, PANTONE, BRANDING
    # =========================================================================
    mid_y0 = 368
    mid_y1 = 402
    page.draw_rect(fitz.Rect(0, mid_y0, sb_x0, mid_y1), color=None, fill=c_light_cyan)

    cmyk_defs = [
        ("C", (0.0, 0.682, 0.937), c_white),
        ("M", (0.925, 0.0, 0.549), c_white),
        ("Y", (1.0, 0.949, 0.0), c_dark),
        ("K", (0.137, 0.122, 0.125), c_white)
    ]
    cx = 16
    for letter, bg, fg in cmyk_defs:
        sq = fitz.Rect(cx, mid_y0 + 4, cx + 23, mid_y1 - 4)
        page.draw_rect(sq, color=c_dark, fill=bg, width=0.8)
        page.insert_text(fitz.Point(sq.x0 + 6, sq.y0 + 20), letter, fontname=fname_bold, fontsize=15.0, color=fg)
        cx += 26

    page.insert_text(fitz.Point(124, mid_y0 + 22), "Додаткові кольори (Pantone)", fontname=fname_bold, fontsize=9.5, color=c_dark)
    p_box = fitz.Rect(294, mid_y0 + 7, 366, mid_y1 - 7)
    page.draw_rect(p_box, color=c_dark, fill=c_white, width=1.0)
    p_sz = _fit_font_size(fobj_bold, pantone_str, p_box.width - 10, start_size=9.0, min_size=6.5)
    page.insert_text(fitz.Point(p_box.x0 + 6, p_box.y0 + 14), pantone_str, fontname=fname_bold, fontsize=p_sz, color=c_dark)

    page.insert_text(fitz.Point(376, mid_y0 + 22), "Без брендування", fontname=fname_bold, fontsize=9.5, color=c_dark)
    nb_box = fitz.Rect(482, mid_y0 + 7, 502, mid_y1 - 7)
    page.draw_rect(nb_box, color=c_dark, fill=c_white, width=1.0)
    if no_branding:
        page.insert_text(fitz.Point(nb_box.x0 + 4, nb_box.y0 + 15), "+", fontname=fname_bold, fontsize=13.0, color=c_red_text)

    # =========================================================================
    # 5. CENTRAL ARTWORK AREA (Top)
    # =========================================================================
    has_art = False
    art_aspect = label_w / label_h if label_h > 0 else 1.0
    art_path = source_file_path or preview_image_path

    # Generous central area spanning across the sheet up to right sidebar
    # Starts at y=130 so dimension text has safe headroom at y=106..118 without touching artwork
    target_art_rect = fitz.Rect(28, 130, 508, 345)
    acx = (target_art_rect.x0 + target_art_rect.x1) / 2.0
    dims_str = f"{label_w:g}x{label_h:g}мм"

    if art_path and os.path.exists(art_path):
        try:
            art_w_mm = label_w
            art_h_mm = label_h

            if art_path.lower().endswith(".pdf"):
                src_doc = fitz.open(art_path)
                p0 = src_doc[0]
                art_w_mm = p0.rect.width * PT_TO_MM
                art_h_mm = p0.rect.height * PT_TO_MM
                art_aspect = p0.rect.width / p0.rect.height if p0.rect.height > 0 else 1.0
                src_doc.close()
            else:
                from PIL import Image
                im = Image.open(art_path)
                art_aspect = im.width / im.height if im.height > 0 else 1.0
                art_w_mm = label_w
                art_h_mm = label_h

            avail_w = target_art_rect.width
            avail_h = target_art_rect.height
            if avail_w / avail_h > art_aspect:
                w = avail_h * art_aspect
                h = avail_h
            else:
                w = avail_w
                h = avail_w / art_aspect

            acy = (target_art_rect.y0 + target_art_rect.y1) / 2.0
            placed_rect = fitz.Rect(acx - w / 2.0, acy - h / 2.0, acx + w / 2.0, acy + h / 2.0)

            if art_path.lower().endswith(".pdf"):
                src_doc = fitz.open(art_path)
                page.show_pdf_page(placed_rect, src_doc, 0)
                src_doc.close()
            else:
                page.insert_image(placed_rect, filename=art_path)

            # Determine cut contour position (inset if file has bleeds)
            if art_w_mm > (label_w + 0.1) or art_h_mm > (label_h + 0.1):
                bleed_ratio_x = max(0.0, (art_w_mm - label_w) / (2.0 * art_w_mm))
                bleed_ratio_y = max(0.0, (art_h_mm - label_h) / (2.0 * art_h_mm))
                cut_rect = fitz.Rect(
                    placed_rect.x0 + placed_rect.width * bleed_ratio_x,
                    placed_rect.y0 + placed_rect.height * bleed_ratio_y,
                    placed_rect.x1 - placed_rect.width * bleed_ratio_x,
                    placed_rect.y1 - placed_rect.height * bleed_ratio_y
                )
            else:
                cut_rect = placed_rect

            if show_cut_contour:
                if cut_contour_points:
                    poly_pts = [
                        fitz.Point(
                            placed_rect.x0 + pt[0] * placed_rect.width,
                            placed_rect.y0 + pt[1] * placed_rect.height
                        )
                        for pt in cut_contour_points
                    ]
                    page.draw_polyline(poly_pts, color=c_magenta, width=1.2, dashes="[5 3] 0", closePath=True)
                elif is_circle:
                    page.draw_rect(cut_rect, color=(0.55, 0.60, 0.65), width=0.4, dashes="[2.5 2] 0")
                    page.draw_oval(cut_rect, color=c_magenta, width=1.2, dashes="[5 3] 0")
                else:
                    page.draw_rect(cut_rect, color=c_magenta, width=1.2, dashes="[5 3] 0")

            # Centered dimension text strictly above the artwork (no overlapping)
            d_sz = _fit_font_size(fobj_bold, dims_str, 280, start_size=19.0, min_size=13.0)
            tw = fobj_bold.text_length(dims_str, fontsize=d_sz) if fobj_bold else len(dims_str) * d_sz * 0.6
            cx = (cut_rect.x0 + cut_rect.x1) / 2.0
            ty = min(placed_rect.y0 - 10.0, max(84.0, cut_rect.y0 - 12.0))
            page.insert_text(fitz.Point(cx - tw / 2.0, ty), dims_str, fontname=fname_bold, fontsize=d_sz, color=c_dark)
            has_art = True
        except Exception as e:
            print(f"Error placing central artwork: {e}")

    if not has_art:
        ph_rect = fitz.Rect(acx - 140, 140, acx + 140, 320)
        if is_circle:
            page.draw_rect(ph_rect, color=(0.55, 0.60, 0.65), width=0.4, dashes="[2.5 2] 0")
            page.draw_oval(ph_rect, color=c_magenta, fill=(0.98, 0.98, 0.99), width=1.5, dashes="[5 3] 0")
        else:
            page.draw_rect(ph_rect, color=c_magenta, fill=(0.98, 0.98, 0.99), width=1.5, dashes="[5 3] 0")
        page.insert_text(fitz.Point(ph_rect.x0 + 45, ph_rect.y0 + 75), "МАКЕТ ЕТИКЕТКИ", fontname=fname_bold, fontsize=14.0, color=(0.6, 0.6, 0.7))
        d_sz = _fit_font_size(fobj_bold, dims_str, 240, start_size=18.0, min_size=12.0)
        tw = fobj_bold.text_length(dims_str, fontsize=d_sz) if fobj_bold else len(dims_str) * d_sz * 0.6
        page.insert_text(fitz.Point(acx - tw / 2.0, ph_rect.y0 - 10.0), dims_str, fontname=fname_bold, fontsize=d_sz, color=c_dark)

    # =========================================================================
    # 6. BOTTOM UNWINDING SCHEME (Clean roll + web + undistorted labels)
    # =========================================================================
    # Roll Cylinder on Left
    rx_c = 130
    ry_c = 445
    r_major = 54
    r_minor = 16

    # Roll Top Ellipse
    page.draw_oval(fitz.Rect(rx_c - r_major, ry_c - r_minor, rx_c + r_major, ry_c + r_minor), color=c_dark, fill=c_white, width=1.2)
    # Core Hole
    core_w = 20
    core_h = 6
    page.draw_oval(fitz.Rect(rx_c - core_w, ry_c - core_h, rx_c + core_w, ry_c + core_h), color=c_dark, fill=(0.85, 0.85, 0.85), width=1.0)

    # Core Size callout lines & label
    page.draw_line(fitz.Point(rx_c - core_w, ry_c - 16), fitz.Point(rx_c - core_w, ry_c + 6), color=c_red_border, width=0.8)
    page.draw_line(fitz.Point(rx_c + core_w, ry_c - 16), fitz.Point(rx_c + core_w, ry_c + 6), color=c_red_border, width=0.8)
    page.draw_line(fitz.Point(rx_c - core_w - 4, ry_c - 16), fitz.Point(rx_c + core_w + 4, ry_c - 16), color=c_red_border, width=0.8)
    page.insert_text(fitz.Point(rx_c - 12, ry_c - 20), core_str, fontname=fname_bold, fontsize=8.0, color=c_dark)

    # Cylinder Body
    cyl_bottom_y = 560
    page.draw_line(fitz.Point(rx_c - r_major, ry_c), fitz.Point(rx_c - r_major, cyl_bottom_y), color=c_dark, width=1.2)
    page.draw_bezier(
        fitz.Point(rx_c - r_major, cyl_bottom_y),
        fitz.Point(rx_c - r_major / 2, cyl_bottom_y + r_minor),
        fitz.Point(rx_c + r_major / 2, cyl_bottom_y + r_minor),
        fitz.Point(rx_c + r_major, cyl_bottom_y),
        color=c_dark,
        width=1.2
    )

    # Web unwinding to right
    # Match roll cylinder height: web matches roll bounds cleanly
    web_y0 = ry_c + 20
    web_y1 = cyl_bottom_y
    web_x0 = rx_c
    web_x1 = 506
    page.draw_rect(fitz.Rect(web_x0, web_y0, web_x1, web_y1), color=c_dark, fill=c_white, width=1.0)

    # Clean Red Arrow at Top of Web showing unwinding direction
    arr_y = web_y0 - 9
    page.draw_line(fitz.Point(web_x0 + 40, arr_y), fitz.Point(web_x1, arr_y), color=c_red_border, width=1.5)
    page.draw_polyline([
        fitz.Point(web_x1 - 6, arr_y - 3),
        fitz.Point(web_x1, arr_y),
        fitz.Point(web_x1 - 6, arr_y + 3)
    ], color=c_red_border, fill=c_red_border)

    # Compute exact undistorted label size on the horizontal unwinding web
    # Matches roll imposition convention: (layout_rot + 270) % 360
    web_rot = (layout_rot + 270) % 360
    is_rot_90 = web_rot in (90, 270)
    vis_aspect = (1.0 / art_aspect) if (is_rot_90 and art_aspect > 0) else art_aspect

    web_h = web_y1 - web_y0
    pad_y = 1.5 # ~2mm minimal bleed margin
    max_lbl_h = web_h - 2 * pad_y
    gap_between = 6.0
    avail_web_w = (web_x1 - web_x0) - 16.0 # 8pt left/right margin

    # Start with height = max_lbl_h and derive proportional width
    vis_h = max_lbl_h
    vis_w = vis_h * vis_aspect

    # Make sure at least 2 repeats fit inside avail_web_w without deformation
    max_two_w = (avail_web_w - gap_between) / 2.0
    if vis_w > max_two_w:
        vis_w = max_two_w
        vis_h = vis_w / vis_aspect if vis_aspect > 0 else max_lbl_h

    # Decide repeat count (2 to 6)
    repeats = int((avail_web_w + gap_between) // (vis_w + gap_between))
    repeats = max(2, min(6, repeats))

    # Center labels vertically and horizontally on the web
    ly0 = web_y0 + (web_h - vis_h) / 2.0
    start_lx = web_x0 + 8.0

    has_bleeds_web = (art_w_mm > (label_w + 0.1) or art_h_mm > (label_h + 0.1))
    raw_bleed_ratio_x = max(0.0, (art_w_mm - label_w) / (2.0 * art_w_mm)) if has_bleeds_web else 0.0
    raw_bleed_ratio_y = max(0.0, (art_h_mm - label_h) / (2.0 * art_h_mm)) if has_bleeds_web else 0.0

    for i in range(repeats):
        lx0 = start_lx + i * (vis_w + gap_between)
        l_rect = fitz.Rect(lx0, ly0, lx0 + vis_w, ly0 + vis_h)

        if art_path and os.path.exists(art_path):
            try:
                if art_path.lower().endswith(".pdf"):
                    sdoc = fitz.open(art_path)
                    page.show_pdf_page(l_rect, sdoc, 0, rotate=web_rot)
                    sdoc.close()
                else:
                    page.insert_image(l_rect, filename=art_path, rotate=web_rot)
            except Exception:
                pass
        else:
            page.draw_rect(l_rect, color=None, fill=(0.99, 0.99, 1.0))
            page.insert_text(fitz.Point(l_rect.x0 + 8, l_rect.y0 + vis_h / 2 + 3), f"ЕТИКЕТКА {i+1}", fontname=fname_bold, fontsize=7.5, color=(0.5, 0.5, 0.6))

        # Cut contour inset calculation on web
        if has_bleeds_web:
            bx = raw_bleed_ratio_y if is_rot_90 else raw_bleed_ratio_x
            by = raw_bleed_ratio_x if is_rot_90 else raw_bleed_ratio_y
            c_rect = fitz.Rect(
                l_rect.x0 + l_rect.width * bx,
                l_rect.y0 + l_rect.height * by,
                l_rect.x1 - l_rect.width * bx,
                l_rect.y1 - l_rect.height * by
            )
        else:
            c_rect = l_rect

        # Draw cut contour line on top (optional for custom die-cut shapes)
        if show_cut_contour:
            if cut_contour_points:
                web_poly = []
                for pt in cut_contour_points:
                    nx, ny = float(pt[0]), float(pt[1])
                    if web_rot == 90:
                        u, v = 1.0 - ny, nx
                    elif web_rot == 180:
                        u, v = 1.0 - nx, 1.0 - ny
                    elif web_rot == 270:
                        u, v = ny, 1.0 - nx
                    else:
                        u, v = nx, ny
                    web_poly.append(fitz.Point(l_rect.x0 + u * l_rect.width, l_rect.y0 + v * l_rect.height))
                page.draw_polyline(web_poly, color=c_magenta, width=0.8, dashes="[3 2] 0", closePath=True)
            elif is_circle:
                page.draw_rect(c_rect, color=(0.55, 0.60, 0.65), width=0.4, dashes="[2.5 2] 0")
                page.draw_oval(c_rect, color=c_magenta, width=0.8, dashes="[3 2] 0")
            else:
                page.draw_rect(c_rect, color=c_magenta, width=0.8, dashes="[3 2] 0")

    # Dimension lines and red ticks across web edges (callout showing roll edge margin)
    dim_x = web_x1 + 14
    page.draw_line(fitz.Point(web_x1, web_y0), fitz.Point(dim_x + 16, web_y0), color=c_red_border, width=0.8)
    page.draw_line(fitz.Point(web_x1, web_y1), fitz.Point(dim_x + 16, web_y1), color=c_red_border, width=0.8)
    page.draw_line(fitz.Point(dim_x, web_y0 - 4), fitz.Point(dim_x, web_y1 + 4), color=c_red_border, width=0.8)
    page.draw_polyline([fitz.Point(dim_x - 3, web_y0 + 5), fitz.Point(dim_x, web_y0), fitz.Point(dim_x + 3, web_y0 + 5)], color=c_red_border)
    page.draw_polyline([fitz.Point(dim_x - 3, web_y1 - 5), fitz.Point(dim_x, web_y1), fitz.Point(dim_x + 3, web_y1 - 5)], color=c_red_border)

    # Save to bytes or file
    if output_pdf_path:
        doc.save(output_pdf_path, deflate=True, garbage=4)
        doc.close()
        return output_pdf_path
    else:
        pdf_bytes = doc.tobytes(deflate=True, garbage=4)
        doc.close()
        return pdf_bytes


if __name__ == "__main__":
    out_pdf = "temp_previews/test_kefir_v2.pdf"
    generate_approval_pdf(
        preview_image_path="samples/Kefir_1000g_1%_US_05 (новий).png",
        data={
            "filename": "Kefir_1000g_1%_US_05",
            "date": "11.11.2026",
            "label_width": 256.1,
            "label_height": 114.1,
            "circulation": "10000",
            "roll_width": "330",
            "material": "білий глянцевий крейдований папір",
            "glue": "acrylic",
            "application_type": "manual",
            "labels_per_roll": "1000",
            "gap": "4 мм (стандарт)",
            "lanes": "1 шт",
            "core": "76",
            "manager": "",
            "designer": "",
            "approved_by": "",
            "winding_scheme": 1
        },
        output_pdf_path=out_pdf
    )
    doc = fitz.open(out_pdf)
    pix = doc[0].get_pixmap(dpi=150)
    out_png = "temp_previews/test_kefir_v2.png"
    pix.save(out_png)
    doc.close()
    print("Saved preview to:", out_png)
