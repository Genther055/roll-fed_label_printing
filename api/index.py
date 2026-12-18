import os
import json
import sys
import uuid
import re
import urllib.parse
from flask import Flask, request, jsonify, send_file, Response

# Ensure project root is in sys.path
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from core.pdf_inspector import inspect_file
from core.layout_engine import calculate_layout, FINAT_SCHEMES
from core.pdf_imposer import generate_imposition_pdf

def get_static_folder():
    for candidate in [
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "static"),
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static"),
        os.path.join(os.getcwd(), "static"),
        os.path.join(os.getcwd(), "public", "static"),
        "/var/task/api/static",
        "/var/task/static",
    ]:
        if os.path.exists(candidate) and os.path.isdir(candidate):
            return candidate
    return os.path.join(BASE_DIR, "static")

LOCAL_LAYOUT_DIR = r"D:\бланки  і спуски\розкладка"
LOCAL_APPROVAL_DIR = r"D:\бланки  і спуски\бланки"

app = Flask(__name__, static_folder=get_static_folder(), static_url_path="/static")

class VercelPathMiddleware:
    def __init__(self, wsgi_app):
        self.wsgi_app = wsgi_app

    def __call__(self, environ, start_response):
        query = environ.get("QUERY_STRING", "")
        if query:
            qs = urllib.parse.parse_qs(query)
            if "__path__" in qs and qs["__path__"]:
                environ["PATH_INFO"] = qs["__path__"][0]
            elif "match" in qs and qs["match"]:
                m = qs["match"][0]
                environ["PATH_INFO"] = m if m.startswith("/") else f"/api/{m}"
        elif environ.get("HTTP_X_MATCHED_PATH"):
            hp = environ.get("HTTP_X_MATCHED_PATH")
            if hp not in ("/api/index.py", "/api/index"):
                environ["PATH_INFO"] = hp

        return self.wsgi_app(environ, start_response)

app.wsgi_app = VercelPathMiddleware(app.wsgi_app)

def find_dir(name):
    for root in [
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        os.path.dirname(os.path.abspath(__file__)),
        os.getcwd(),
        "/var/task"
    ]:
        p = os.path.join(root, name)
        if os.path.exists(p) and os.path.isdir(p):
            return p
    return os.path.join(BASE_DIR, name)

SAMPLES_DIR = find_dir("samples")

# Vercel serverless has a read-only filesystem except /tmp
if os.environ.get("VERCEL") or not os.access(os.path.join(BASE_DIR, "uploads"), os.W_OK):
    UPLOADS_DIR = os.path.join("/tmp", "uploads")
else:
    UPLOADS_DIR = os.path.join(BASE_DIR, "uploads")

os.makedirs(UPLOADS_DIR, exist_ok=True)
SUPPORTED_EXTS = (".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp")

@app.after_request
def add_cors_headers(response):
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization, x-requested-with"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    return response

@app.route("/", methods=["GET"])
@app.route("/index.html", methods=["GET"])
def index():
    for candidate in [
        os.path.join(BASE_DIR, "public", "index.html"),
        os.path.join(BASE_DIR, "index.html"),
        os.path.join(BASE_DIR, "static", "index.html"),
        os.path.join(os.getcwd(), "public", "index.html"),
        os.path.join(os.getcwd(), "index.html"),
    ]:
        if os.path.exists(candidate) and os.path.isfile(candidate):
            return send_file(candidate, mimetype="text/html")
    return "ROLL-PRINT CAD is running."

_SAMPLES_CACHE = None
_INSPECT_CACHE = {}

@app.route("/api/ping", methods=["GET"])
@app.route("/ping", methods=["GET"])
def api_ping():
    return jsonify({"ok": True})

@app.route("/api/samples", methods=["GET"])
@app.route("/samples", methods=["GET"])
def api_samples():
    global _SAMPLES_CACHE
    if _SAMPLES_CACHE is not None:
        resp = jsonify({"samples": _SAMPLES_CACHE})
        resp.headers["Cache-Control"] = "public, max-age=3600"
        return resp

    samples = []
    if os.path.exists(SAMPLES_DIR):
        for fname in os.listdir(SAMPLES_DIR):
            if fname.lower().endswith(SUPPORTED_EXTS):
                fpath = os.path.join(SAMPLES_DIR, fname)
                try:
                    info = inspect_file(fpath, max_preview_px=240)
                    clean_name = os.path.splitext(fname)[0]
                    samples.append({
                        "id": fname,
                        "name": clean_name,
                        "filename": fname,
                        "original_filename": fname,
                        "file_type": info["file_type"],
                        "type": "sample",
                        "cut_width_mm": info["cut_width_mm"],
                        "cut_height_mm": info["cut_height_mm"],
                        "bleed_mm": info["bleed_mm"],
                        "preview_data_url": info["preview_data_url"]
                    })
                except Exception as e:
                    print(f"Error inspecting sample {fname}: {e}")
    _SAMPLES_CACHE = samples
    resp = jsonify({"samples": samples})
    resp.headers["Cache-Control"] = "public, max-age=3600"
    return resp

@app.route("/api/upload", methods=["POST"])
@app.route("/upload", methods=["POST"])
def api_upload():
    if "file" not in request.files:
        return jsonify({"error": "No file uploaded"}), 400

    file_item = request.files["file"]
    filename = file_item.filename
    unique_name = f"{uuid.uuid4().hex[:8]}_{filename}"
    fpath = os.path.join(UPLOADS_DIR, unique_name)
    file_item.save(fpath)

    try:
        info = inspect_file(fpath)
        meta_w = request.form.get("cut_width_mm") or request.form.get("width_mm")
        meta_h = request.form.get("cut_height_mm") or request.form.get("height_mm")
        meta_b = request.form.get("bleed_mm")
        cut_w = float(meta_w) if meta_w else info["cut_width_mm"]
        cut_h = float(meta_h) if meta_h else info["cut_height_mm"]
        bleed_val = float(meta_b) if meta_b else info["bleed_mm"]
        total_w = float(meta_w) if meta_w else info.get("total_width_mm", cut_w)
        total_h = float(meta_h) if meta_h else info.get("total_height_mm", cut_h)

        return jsonify({
            "id": unique_name,
            "name": os.path.splitext(filename)[0],
            "filename": unique_name,
            "original_filename": filename,
            "file_type": info["file_type"],
            "type": "upload",
            "total_width_mm": total_w,
            "total_height_mm": total_h,
            "cut_width_mm": cut_w,
            "cut_height_mm": cut_h,
            "bleed_mm": bleed_val,
            "has_cut_contour": info.get("has_cut_contour", False),
            "cut_contour_points": info.get("cut_contour_points"),
            "preview_data_url": info["preview_data_url"]
        })
    except Exception as e:
        return jsonify({"error": f"Failed to inspect file: {str(e)}"}), 500

@app.route("/api/inspect", methods=["POST"])
@app.route("/inspect", methods=["POST"])
def api_inspect():
    data = request.get_json(force=True, silent=True) or {}
    filename = data.get("filename")
    file_type = data.get("type", "sample")

    if file_type == "upload":
        fpath = os.path.join(UPLOADS_DIR, filename)
    else:
        fpath = os.path.join(SAMPLES_DIR, filename)

    if not os.path.exists(fpath):
        return jsonify({"error": "File not found"}), 404

    try:
        mtime = os.path.getmtime(fpath)
        cache_key = (fpath, mtime)
        info = _INSPECT_CACHE.get(cache_key)
        if info is None:
            info = inspect_file(fpath, max_preview_px=900)
            if len(_INSPECT_CACHE) > 32:
                _INSPECT_CACHE.clear()
            _INSPECT_CACHE[cache_key] = info
        resp = jsonify(info)
        if file_type == "sample":
            resp.headers["Cache-Control"] = "public, max-age=3600"
        return resp
    except Exception as e:
        return jsonify({"error": str(e)}), 500

def safe_float(val, default=0.0):
    if val is None or val == "":
        return default
    try:
        return float(val)
    except (ValueError, TypeError):
        return default

@app.route("/api/calculate", methods=["POST"])
@app.route("/calculate", methods=["POST"])
def api_calculate():
    data = request.get_json(force=True, silent=True) or {}

    label_w = safe_float(data.get("label_width"), 24.0)
    label_h = safe_float(data.get("label_height"), 40.0)
    bleed = safe_float(data.get("bleed"), 0.0)
    roll_w = safe_float(data.get("roll_width"), 330.0)
    printable_w = safe_float(data.get("printable_width"), 305.0)
    meter_l = safe_float(data.get("meter_length"), 1000.0)
    gap_x = safe_float(data.get("gap_x"), 2.0)
    gap_y = safe_float(data.get("gap_y"), 2.0)
    app_type = data.get("application_type", "manual")
    orient_mode = data.get("orientation_mode", "auto_max")
    winding_scheme = int(data.get("winding_scheme", 1))
    shape = data.get("shape", "rect")

    layout = calculate_layout(
        label_width=label_w,
        label_height=label_h,
        bleed=bleed,
        roll_width=roll_w,
        printable_width=printable_w,
        meter_length=meter_l,
        gap_x=gap_x,
        gap_y=gap_y,
        application_type=app_type,
        orientation_mode=orient_mode,
        winding_scheme=winding_scheme,
        shape=shape
    )

    return jsonify({
        "layout": layout,
        "finat_schemes": FINAT_SCHEMES
    })

@app.route("/api/export_pdf", methods=["POST"])
@app.route("/export_pdf", methods=["POST"])
def api_export_pdf():
    is_multipart = request.content_type and "multipart/form-data" in request.content_type
    file_item = None
    temp_file_to_clean = None

    if is_multipart:
        data = request.form.to_dict()
        file_item = request.files.get("file")
        layout_raw = data.get("layout")
        layout = json.loads(layout_raw) if layout_raw else {}
    else:
        data = request.get_json(force=True, silent=True) or {}
        layout = data.get("layout")

    filename = data.get("filename")
    original_filename = data.get("original_filename")
    file_type = data.get("type", "sample")

    src_path = None
    if file_item and file_item.filename:
        unique_name = f"{uuid.uuid4().hex[:8]}_{file_item.filename}"
        src_path = os.path.join(UPLOADS_DIR, unique_name)
        file_item.save(src_path)
        temp_file_to_clean = src_path
        if not original_filename:
            original_filename = file_item.filename
    elif file_type == "none" or not filename:
        src_path = None
    elif file_type == "upload":
        src_path = os.path.join(UPLOADS_DIR, filename)
    else:
        src_path = os.path.join(SAMPLES_DIR, filename)

    if src_path and not os.path.exists(src_path):
        return jsonify({"error": "Файл макета не знайдено на сервері. Будь ласка, завантажте макет повторно."}), 404

    if not layout:
        if temp_file_to_clean and os.path.exists(temp_file_to_clean):
            try: os.remove(temp_file_to_clean)
            except Exception: pass
        return jsonify({"error": "No layout provided"}), 400

    if original_filename:
        clean_name = original_filename
    elif src_path:
        clean_name = re.sub(r'^[a-f0-9]{8}_', '', os.path.basename(src_path))
    else:
        w = int(layout.get("params", {}).get("label_width", 50))
        h = int(layout.get("params", {}).get("label_height", 80))
        shape = layout.get("params", {}).get("shape", "rect")
        if shape in ("circle", "round"):
            clean_name = f"спуск_висічки_{w}x{h}мм"
        else:
            clean_name = f"спуск_висічки_{w}x{h}мм"

    base_no_ext = os.path.splitext(clean_name)[0]
    # Always prefix with "спуск_" if not already present
    if not base_no_ext.lower().startswith("спуск"):
        download_name = f"спуск_{base_no_ext}.pdf"
    else:
        download_name = f"{base_no_ext}.pdf"

    circulation = int(data.get("circulation") or 10000)
    waste = str(data.get("waste", "5"))

    def parse_bool(val, default=True):
        if val is None: return default
        if isinstance(val, bool): return val
        return str(val).lower() in ("true", "1", "yes")

    add_eye_marks = parse_bool(data.get("add_eye_marks"), True)
    add_cut_lines = parse_bool(data.get("add_cut_lines"), True)
    add_info_banner = parse_bool(data.get("add_info_banner"), True)
    include_cmyk_scale = parse_bool(data.get("include_cmyk_scale"), True)
    add_print_direction = parse_bool(data.get("add_print_direction"), False)

    try:
        pdf_bytes = generate_imposition_pdf(
            source_file_path=src_path,
            layout_result=layout,
            output_pdf_path=None,
            original_filename=clean_name,
            add_eye_marks=add_eye_marks,
            add_cut_lines=add_cut_lines,
            add_info_banner=add_info_banner,
            include_cmyk_scale=include_cmyk_scale,
            add_print_direction=add_print_direction,
            sheet_number=int(data.get("sheet_number") or 5),
            circulation=circulation,
            waste=waste
        )
        # Auto-save directly to local folder if D: drive / folder exists
        try:
            if os.path.exists(r"D:\бланки  і спуски") or os.path.exists(r"D:\\"):
                os.makedirs(LOCAL_LAYOUT_DIR, exist_ok=True)
                local_dest = os.path.join(LOCAL_LAYOUT_DIR, download_name)
                with open(local_dest, "wb") as f:
                    f.write(pdf_bytes)
        except Exception as save_err:
            print(f"Error saving imposition to {LOCAL_LAYOUT_DIR}: {save_err}")

        response = Response(pdf_bytes, mimetype="application/pdf")
        ascii_fallback = download_name.encode('ascii', 'replace').decode('ascii')
        quoted_utf8 = urllib.parse.quote(download_name)
        response.headers["Content-Disposition"] = f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{quoted_utf8}'
        response.headers["Content-Length"] = str(len(pdf_bytes))
        response.headers["Cache-Control"] = "no-cache"
        response.headers["X-Filename"] = quoted_utf8
        return response
    except Exception as e:
        return jsonify({"error": f"PDF Export failed: {str(e)}"}), 500
    finally:
        if temp_file_to_clean and os.path.exists(temp_file_to_clean):
            try:
                os.remove(temp_file_to_clean)
            except Exception:
                pass

@app.route("/api/export_approval_sheet", methods=["POST"])
@app.route("/export_approval_sheet", methods=["POST"])
def api_export_approval_sheet():
    is_multipart = request.content_type and "multipart/form-data" in request.content_type
    file_item = None
    temp_file_to_clean = None

    if is_multipart:
        data = request.form.to_dict()
        file_item = request.files.get("file")
        approval_data_raw = data.get("approval_data")
        approval_data = json.loads(approval_data_raw) if approval_data_raw else data
    else:
        data = request.get_json(force=True, silent=True) or {}
        approval_data = data.get("approval_data") or data

    filename = data.get("filename")
    original_filename = data.get("original_filename")
    file_type = data.get("type", "sample")

    src_path = None
    if file_item and file_item.filename:
        unique_name = f"{uuid.uuid4().hex[:8]}_{file_item.filename}"
        src_path = os.path.join(UPLOADS_DIR, unique_name)
        file_item.save(src_path)
        temp_file_to_clean = src_path
        if not original_filename:
            original_filename = file_item.filename
    elif file_type == "none" or not filename:
        src_path = None
    elif file_type == "upload":
        src_path = os.path.join(UPLOADS_DIR, filename)
    else:
        src_path = os.path.join(SAMPLES_DIR, filename)

    if original_filename:
        clean_name = original_filename
    elif src_path:
        clean_name = re.sub(r'^[a-f0-9]{8}_', '', os.path.basename(src_path))
    else:
        clean_name = approval_data.get("filename", "макет")

    base_no_ext = os.path.splitext(clean_name)[0]
    download_name = f"бланк_погодження_{base_no_ext}.pdf"

    try:
        from core.approval_sheet_generator import generate_approval_pdf
        pdf_bytes = generate_approval_pdf(
            source_file_path=src_path,
            data=approval_data,
            output_pdf_path=None
        )
        # Auto-save directly to local folder if D: drive / folder exists
        try:
            if os.path.exists(r"D:\бланки  і спуски") or os.path.exists(r"D:\\"):
                os.makedirs(LOCAL_APPROVAL_DIR, exist_ok=True)
                local_dest = os.path.join(LOCAL_APPROVAL_DIR, download_name)
                with open(local_dest, "wb") as f:
                    f.write(pdf_bytes)
        except Exception as save_err:
            print(f"Error saving approval sheet to {LOCAL_APPROVAL_DIR}: {save_err}")

        response = Response(pdf_bytes, mimetype="application/pdf")
        ascii_fallback = download_name.encode('ascii', 'replace').decode('ascii')
        quoted_utf8 = urllib.parse.quote(download_name)
        response.headers["Content-Disposition"] = f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{quoted_utf8}'
        response.headers["Content-Length"] = str(len(pdf_bytes))
        response.headers["Cache-Control"] = "no-cache"
        return response
    except Exception as e:
        return jsonify({"error": f"Failed to generate approval sheet: {str(e)}"}), 500
    finally:
        if temp_file_to_clean and os.path.exists(temp_file_to_clean):
            try:
                os.remove(temp_file_to_clean)
            except Exception:
                pass

@app.route("/download/<path:filename>", methods=["GET"])
@app.route("/api/download/<path:filename>", methods=["GET"])
def api_download(filename):
    fpath = os.path.join(UPLOADS_DIR, filename)
    if not os.path.exists(fpath):
        return jsonify({"error": "File not found"}), 404

    clean_name = re.sub(r'^[a-f0-9]{8}_', '', filename)
    ascii_fallback = clean_name.encode('ascii', 'replace').decode('ascii')
    quoted_utf8 = urllib.parse.quote(clean_name)
    disposition = f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{quoted_utf8}'

    response = send_file(fpath, mimetype="application/pdf", as_attachment=True, download_name=clean_name)
    response.headers["Content-Disposition"] = disposition
    return response

@app.errorhandler(404)
def not_found(e):
    return jsonify({
        "error": "Not Found",
        "path": request.path,
        "full_path": request.full_path,
        "url": request.url,
        "environ_path_info": request.environ.get("PATH_INFO"),
        "environ_request_uri": request.environ.get("REQUEST_URI"),
    }), 404
