import os
import base64
from PIL import Image
import pymupdf

PT_TO_MM = 25.4 / 72.0
MM_TO_PT = 72.0 / 25.4

def inspect_file(file_path, max_preview_px=900):
    """
    Inspects a PDF or Image (PNG/JPG) file to extract dimensions,
    cut contour, bleed, and generate a fast optimized preview data URL.
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"File not found: {file_path}")

    ext = os.path.splitext(file_path)[1].lower()

    if ext == ".pdf":
        return _inspect_pdf(file_path, max_preview_px=max_preview_px)
    elif ext in [".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp"]:
        return _inspect_image(file_path, max_preview_px=max_preview_px)
    else:
        raise ValueError(f"Unsupported file format: {ext}")

def _sample_cubic_bezier(p0, p1, p2, p3, steps=12):
    pts = []
    for i in range(1, steps + 1):
        t = i / steps
        mt = 1.0 - t
        x = (mt**3) * p0.x + 3 * (mt**2) * t * p1.x + 3 * mt * (t**2) * p2.x + (t**3) * p3.x
        y = (mt**3) * p0.y + 3 * (mt**2) * t * p1.y + 3 * mt * (t**2) * p2.y + (t**3) * p3.y
        pts.append((x, y))
    return pts

def _extract_drawing_points(drawing, page_rect):
    """Converts a PyMuPDF drawing dict into normalized [(nx, ny), ...] coordinates in [0..1] relative to page_rect."""
    pw = page_rect.width
    ph = page_rect.height
    if pw <= 0 or ph <= 0:
        return None
    pts = []
    for item in drawing.get("items", []):
        op = item[0]
        if op == "l":
            p0, p1 = item[1], item[2]
            if not pts or abs(pts[-1][0] - p0.x) > 0.5 or abs(pts[-1][1] - p0.y) > 0.5:
                pts.append((p0.x, p0.y))
            pts.append((p1.x, p1.y))
        elif op == "c":
            p0, p1, p2, p3 = item[1], item[2], item[3], item[4]
            if not pts or abs(pts[-1][0] - p0.x) > 0.5 or abs(pts[-1][1] - p0.y) > 0.5:
                pts.append((p0.x, p0.y))
            pts.extend(_sample_cubic_bezier(p0, p1, p2, p3, steps=12))
        elif op == "re":
            r = item[1]
            pts.extend([(r.x0, r.y0), (r.x1, r.y0), (r.x1, r.y1), (r.x0, r.y1)])
        elif op == "qu":
            q = item[1]
            pts.extend([(q.ul.x, q.ul.y), (q.ur.x, q.ur.y), (q.lr.x, q.lr.y), (q.ll.x, q.ll.y)])
    if len(pts) < 3:
        return None
    norm = []
    for x, y in pts:
        nx = round((x - page_rect.x0) / pw, 5)
        ny = round((y - page_rect.y0) / ph, 5)
        norm.append([nx, ny])
    return norm

def _inspect_pdf(file_path, max_preview_px=900):
    doc = pymupdf.open(file_path)
    if len(doc) == 0:
        raise ValueError("PDF has no pages.")

    page = doc[0]
    rect = page.rect
    total_w_mm = round(rect.width * PT_TO_MM, 2)
    total_h_mm = round(rect.height * PT_TO_MM, 2)

    cut_w_mm = None
    cut_h_mm = None
    bleed_mm = 0.0
    has_cut_contour = False
    cut_rect = None
    cut_contour_points = None

    drawings = page.get_drawings()
    # Pass 1: prefer explicit Cut / DieCut layer
    candidate_drawing = None
    for d in drawings:
        layer = (d.get("layer") or "").lower()
        if any(k in layer for k in ("cut", "die", "ніж", "висіч", "різ")):
            r_rect = d["rect"]
            cand_w = round(r_rect.width * PT_TO_MM, 2)
            cand_h = round(r_rect.height * PT_TO_MM, 2)
            if cand_w > 5 and cand_h > 5 and cand_w <= total_w_mm + 0.5 and cand_h <= total_h_mm + 0.5:
                candidate_drawing = d
                break

    # Pass 2: fallback to red/magenta stroke contour
    if candidate_drawing is None:
        for d in drawings:
            color = d.get("color")
            if color and len(color) >= 3:
                r, g, b = color[0], color[1], color[2]
                if r > 0.7 and g < 0.3 and d.get("fill") is None:
                    r_rect = d["rect"]
                    cand_w = round(r_rect.width * PT_TO_MM, 2)
                    cand_h = round(r_rect.height * PT_TO_MM, 2)
                    if cand_w > 5 and cand_h > 5 and cand_w <= total_w_mm + 0.5 and cand_h <= total_h_mm + 0.5:
                        candidate_drawing = d
                        break

    if candidate_drawing is not None:
        r_rect = candidate_drawing["rect"]
        cut_w_mm = round(r_rect.width * PT_TO_MM, 2)
        cut_h_mm = round(r_rect.height * PT_TO_MM, 2)
        cut_rect = r_rect
        has_cut_contour = True
        cut_contour_points = _extract_drawing_points(candidate_drawing, rect)

    if has_cut_contour and cut_w_mm and cut_h_mm:
        bleed_x = (total_w_mm - cut_w_mm) / 2.0
        bleed_y = (total_h_mm - cut_h_mm) / 2.0
        bleed_mm = round(max(0.0, bleed_x, bleed_y), 2)
    else:
        trimbox = getattr(page, 'trimbox', None)
        if trimbox and (round(trimbox.width, 1) != round(rect.width, 1) or round(trimbox.height, 1) != round(rect.height, 1)):
            cut_w_mm = round(trimbox.width * PT_TO_MM, 2)
            cut_h_mm = round(trimbox.height * PT_TO_MM, 2)
            bleed_mm = round((total_w_mm - cut_w_mm) / 2.0, 2)
            cut_rect = trimbox
            has_cut_contour = True
        else:
            cut_w_mm = total_w_mm
            cut_h_mm = total_h_mm
            cut_rect = rect
            bleed_mm = 0.0

    # Render full page (with bleeds intact) as fast compact JPEG preview (export PDF still uses original vector file)
    # Use explicit Matrix (avoids PyMuPDF fz_pixmap_xres_set int/float error when dpi is float)
    max_dim_in = max(float(rect.width), float(rect.height)) / 72.0
    target_dpi = int(round(min(140.0, max(48.0, float(max_preview_px) / max(0.25, max_dim_in)))))
    scale = target_dpi / 72.0
    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
    img_bytes = pix.tobytes("jpeg", jpg_quality=82)
    base64_preview = base64.b64encode(img_bytes).decode("ascii")
    data_url = f"data:image/jpeg;base64,{base64_preview}"

    doc.close()

    return {
        "filename": os.path.basename(file_path),
        "file_type": "pdf",
        "total_width_mm": total_w_mm,
        "total_height_mm": total_h_mm,
        "cut_width_mm": cut_w_mm,
        "cut_height_mm": cut_h_mm,
        "bleed_mm": bleed_mm,
        "has_cut_contour": has_cut_contour,
        "cut_contour_points": cut_contour_points,
        "preview_data_url": data_url
    }

def _inspect_image(file_path, max_preview_px=900):
    img = Image.open(file_path)
    dpi = img.info.get("dpi", (300, 300))
    dpi_x = float(dpi[0]) if dpi[0] > 0 else 300.0
    dpi_y = float(dpi[1]) if dpi[1] > 0 else 300.0

    w_px, h_px = img.size
    w_mm = round((w_px / dpi_x) * 25.4, 1)
    h_mm = round((h_px / dpi_y) * 25.4, 1)

    # Fast compact JPEG preview flattened on white background
    thumb = img.copy()
    thumb.thumbnail((int(max_preview_px), int(max_preview_px)), Image.Resampling.BILINEAR)
    if thumb.mode in ("RGBA", "LA", "P"):
        rgba = thumb.convert("RGBA")
        bg = Image.new("RGB", rgba.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.split()[3])
        thumb = bg
    elif thumb.mode != "RGB":
        thumb = thumb.convert("RGB")
    import io
    buf = io.BytesIO()
    thumb.save(buf, format="JPEG", quality=82, optimize=False)
    base64_preview = base64.b64encode(buf.getvalue()).decode("ascii")
    data_url = f"data:image/jpeg;base64,{base64_preview}"

    return {
        "filename": os.path.basename(file_path),
        "file_type": "image",
        "total_width_mm": w_mm,
        "total_height_mm": h_mm,
        "cut_width_mm": w_mm,
        "cut_height_mm": h_mm,
        "bleed_mm": 0.0,
        "has_cut_contour": False,
        "preview_data_url": data_url
    }

# Backward compatibility alias
inspect_pdf = inspect_file
