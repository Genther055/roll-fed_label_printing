import os
import sys
import json
import uuid
import re
import urllib.parse
import shutil
import tornado.ioloop
import tornado.web
from tornado.escape import json_decode

from core.pdf_inspector import inspect_file
from core.layout_engine import calculate_layout, FINAT_SCHEMES
from core.pdf_imposer import generate_imposition_pdf

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SAMPLES_DIR = os.path.join(BASE_DIR, "samples")
UPLOADS_DIR = os.path.join(BASE_DIR, "uploads")
if os.environ.get("VERCEL") or not os.access(BASE_DIR, os.W_OK):
    import tempfile
    UPLOADS_DIR = os.path.join(tempfile.gettempdir(), "uploads")
STATIC_DIR = os.path.join(BASE_DIR, "static")

LOCAL_LAYOUT_DIR = r"D:\бланки  і спуски\розкладка"
LOCAL_APPROVAL_DIR = r"D:\бланки  і спуски\бланки"

os.makedirs(UPLOADS_DIR, exist_ok=True)
os.makedirs(SAMPLES_DIR, exist_ok=True)

SUPPORTED_EXTS = (".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp")

class BaseHandler(tornado.web.RequestHandler):
    def set_default_headers(self):
        self.set_header("Access-Control-Allow-Origin", "*")
        self.set_header("Access-Control-Allow-Headers", "x-requested-with, content-type")
        self.set_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")

    def options(self, *args, **kwargs):
        self.set_status(204)
        self.finish()

class SamplesHandler(BaseHandler):
    def get(self):
        samples = []
        if os.path.exists(SAMPLES_DIR):
            for fname in os.listdir(SAMPLES_DIR):
                if fname.lower().endswith(SUPPORTED_EXTS):
                    fpath = os.path.join(SAMPLES_DIR, fname)
                    try:
                        info = inspect_file(fpath)
                        clean_name = os.path.splitext(fname)[0]
                        samples.append({
                            "id": fname,
                            "name": clean_name,
                            "filename": fname,
                            "original_filename": fname,
                            "file_type": info["file_type"],
                            "type": "sample",
                            "total_width_mm": info.get("total_width_mm", info["cut_width_mm"]),
                            "total_height_mm": info.get("total_height_mm", info["cut_height_mm"]),
                            "cut_width_mm": info["cut_width_mm"],
                            "cut_height_mm": info["cut_height_mm"],
                            "bleed_mm": info["bleed_mm"],
                            "has_cut_contour": info.get("has_cut_contour", False),
                            "cut_contour_points": info.get("cut_contour_points"),
                            "preview_data_url": info["preview_data_url"]
                        })
                    except Exception as e:
                        print(f"Error inspecting sample {fname}: {e}")
        self.write({"samples": samples})

class UploadHandler(BaseHandler):
    def post(self):
        if "file" not in self.request.files:
            self.set_status(400)
            self.write({"error": "No file uploaded"})
            return

        file_info = self.request.files["file"][0]
        filename = file_info["filename"]
        unique_name = f"{uuid.uuid4().hex[:8]}_{filename}"
        fpath = os.path.join(UPLOADS_DIR, unique_name)

        with open(fpath, "wb") as f:
            f.write(file_info["body"])

        try:
            info = inspect_file(fpath)
            self.write({
                "id": unique_name,
                "name": os.path.splitext(filename)[0],
                "filename": unique_name,
                "original_filename": filename,
                "file_type": info["file_type"],
                "type": "upload",
                "total_width_mm": info.get("total_width_mm", info["cut_width_mm"]),
                "total_height_mm": info.get("total_height_mm", info["cut_height_mm"]),
                "cut_width_mm": info["cut_width_mm"],
                "cut_height_mm": info["cut_height_mm"],
                "bleed_mm": info["bleed_mm"],
                "has_cut_contour": info.get("has_cut_contour", False),
                "cut_contour_points": info.get("cut_contour_points"),
                "preview_data_url": info["preview_data_url"]
            })
        except Exception as e:
            self.set_status(500)
            self.write({"error": f"Failed to inspect file: {str(e)}"})

class InspectHandler(BaseHandler):
    def post(self):
        data = json_decode(self.request.body)
        filename = data.get("filename")
        file_type = data.get("type", "sample")

        if file_type == "upload":
            fpath = os.path.join(UPLOADS_DIR, filename)
        else:
            fpath = os.path.join(SAMPLES_DIR, filename)

        if not os.path.exists(fpath):
            self.set_status(404)
            self.write({"error": "File not found"})
            return

        try:
            info = inspect_file(fpath)
            self.write(info)
        except Exception as e:
            self.set_status(500)
            self.write({"error": str(e)})

def safe_float(val, default=0.0):
    if val is None or val == "":
        return default
    try:
        return float(val)
    except (ValueError, TypeError):
        return default

class CalculateHandler(BaseHandler):
    def post(self):
        data = json_decode(self.request.body)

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

        self.write({
            "layout": layout,
            "finat_schemes": FINAT_SCHEMES
        })

class ExportPdfHandler(BaseHandler):
    def post(self):
        data = json_decode(self.request.body)
        filename = data.get("filename")
        original_filename = data.get("original_filename")
        file_type = data.get("type", "sample")

        if file_type == "none" or not filename:
            src_path = None
        elif file_type == "upload":
            src_path = os.path.join(UPLOADS_DIR, filename)
        else:
            src_path = os.path.join(SAMPLES_DIR, filename)

        if src_path and not os.path.exists(src_path):
            self.set_status(404)
            self.write({"error": "Source file not found"})
            return

        layout = data.get("layout")
        if not layout:
            self.set_status(400)
            self.write({"error": "No layout provided"})
            return

        # Determine clean name like the uploaded file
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
        # Downloaded file name: always prefix with "спуск_" if not already present
        if not base_no_ext.lower().startswith("спуск"):
            download_name = f"спуск_{base_no_ext}.pdf"
        else:
            download_name = f"{base_no_ext}.pdf"

        # Unique file on disk to prevent concurrent collision
        disk_name = f"{uuid.uuid4().hex[:8]}_{download_name}"
        out_path = os.path.join(UPLOADS_DIR, disk_name)

        circulation = int(data.get("circulation") or 10000)
        waste = data.get("waste", "5")

        try:
            generate_imposition_pdf(
                source_file_path=src_path,
                layout_result=layout,
                output_pdf_path=out_path,
                original_filename=clean_name,
                add_eye_marks=data.get("add_eye_marks", True),
                add_cut_lines=data.get("add_cut_lines", True),
                add_info_banner=data.get("add_info_banner", True),
                include_cmyk_scale=data.get("include_cmyk_scale", True),
                add_print_direction=False,
                sheet_number=data.get("sheet_number", 5),
                circulation=circulation,
                waste=waste
            )

            # Auto-save directly to local directory
            try:
                os.makedirs(LOCAL_LAYOUT_DIR, exist_ok=True)
                local_dest = os.path.join(LOCAL_LAYOUT_DIR, download_name)
                shutil.copy2(out_path, local_dest)
            except Exception as save_err:
                print(f"Error copying imposition to {LOCAL_LAYOUT_DIR}: {save_err}")

            with open(out_path, "rb") as f:
                pdf_bytes = f.read()

            self.set_header("Content-Type", "application/pdf")
            ascii_fallback = download_name.encode('ascii', 'replace').decode('ascii')
            quoted_utf8 = urllib.parse.quote(download_name)
            self.set_header("Content-Disposition", f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{quoted_utf8}')
            self.write(pdf_bytes)
        except Exception as e:
            self.set_status(500)
            self.write({"error": f"PDF Export failed: {str(e)}"})


from core.approval_sheet_generator import generate_approval_pdf

class ExportApprovalSheetHandler(BaseHandler):
    def post(self):
        is_multipart = self.request.headers.get("Content-Type", "").startswith("multipart/form-data")
        temp_file_to_clean = None
        src_path = None

        if is_multipart:
            data = {}
            for k, v in self.request.body_arguments.items():
                data[k] = v[0].decode('utf-8', errors='ignore')
            approval_data_raw = data.get("approval_data")
            approval_data = json.loads(approval_data_raw) if approval_data_raw else data
            if "file" in self.request.files:
                file_info = self.request.files["file"][0]
                unique_name = f"{uuid.uuid4().hex[:8]}_{file_info['filename']}"
                src_path = os.path.join(UPLOADS_DIR, unique_name)
                with open(src_path, "wb") as f:
                    f.write(file_info["body"])
                temp_file_to_clean = src_path
                clean_name = file_info["filename"]
            else:
                src_path = None
                clean_name = approval_data.get("filename", "макет")
        else:
            data = json_decode(self.request.body)
            approval_data = data.get("approval_data") or data
            filename = data.get("filename")
            file_type = data.get("type", "sample")
            if file_type == "upload" and filename:
                src_path = os.path.join(UPLOADS_DIR, filename)
            elif filename:
                src_path = os.path.join(SAMPLES_DIR, filename)
            else:
                src_path = None
            clean_name = data.get("original_filename") or approval_data.get("filename", "макет")

        base_no_ext = os.path.splitext(clean_name)[0]
        download_name = f"бланк_погодження_{base_no_ext}.pdf"

        try:
            pdf_bytes = generate_approval_pdf(
                source_file_path=src_path,
                data=approval_data,
                output_pdf_path=None
            )

            # Auto-save directly to local directory
            try:
                os.makedirs(LOCAL_APPROVAL_DIR, exist_ok=True)
                local_dest = os.path.join(LOCAL_APPROVAL_DIR, download_name)
                with open(local_dest, "wb") as f:
                    f.write(pdf_bytes)
            except Exception as save_err:
                print(f"Error saving approval sheet to {LOCAL_APPROVAL_DIR}: {save_err}")

            self.set_header("Content-Type", "application/pdf")
            ascii_fallback = download_name.encode('ascii', 'replace').decode('ascii')
            quoted_utf8 = urllib.parse.quote(download_name)
            self.set_header("Content-Disposition", f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{quoted_utf8}')
            self.write(pdf_bytes)
        except Exception as e:
            self.set_status(500)
            self.write({"error": f"Approval sheet export failed: {str(e)}"})
        finally:
            if temp_file_to_clean and os.path.exists(temp_file_to_clean):
                try:
                    os.remove(temp_file_to_clean)
                except Exception:
                    pass

class DownloadHandler(tornado.web.StaticFileHandler):
    def set_extra_headers(self, path):
        fname = os.path.basename(path)
        clean_name = re.sub(r'^[a-f0-9]{8}_', '', fname)
        ascii_fallback = clean_name.encode('ascii', 'replace').decode('ascii')
        quoted_utf8 = urllib.parse.quote(clean_name)
        # Set Content-Disposition with RFC 5987 / RFC 6266 for UTF-8 Cyrillic file names
        disposition = f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{quoted_utf8}'
        self.set_header("Content-Disposition", disposition)

def make_app():
    return tornado.web.Application([
        (r"/", tornado.web.RedirectHandler, {"url": "/static/index.html"}),
        (r"/api/samples", SamplesHandler),
        (r"/api/upload", UploadHandler),
        (r"/api/inspect", InspectHandler),
        (r"/api/calculate", CalculateHandler),
        (r"/api/export_pdf", ExportPdfHandler),
        (r"/api/export_approval_sheet", ExportApprovalSheetHandler),
        (r"/export_approval_sheet", ExportApprovalSheetHandler),
        (r"/download/(.*)", DownloadHandler, {"path": UPLOADS_DIR}),
        (r"/static/(.*)", tornado.web.StaticFileHandler, {"path": STATIC_DIR}),
    ], debug=False)

if __name__ == "__main__":
    port = 8088
    app = make_app()
    app.listen(port)
    print(f"=== Roll-Fed Label Printing App started on http://localhost:{port} ===")
    tornado.ioloop.IOLoop.current().start()
