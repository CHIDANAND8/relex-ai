from io import BytesIO
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile

import pymupdf as fitz
from docx import Document
from PIL import Image
from fastapi import HTTPException, Response

FORMATS = {"docx": {"pdf", "txt"}, "pdf": {"txt"}, "mp4": {"png", "jpg", "jpeg"},
           "jpg": {"mp4", "mov", "webm"}, "mp3": {"mp4", "mov", "webm"}}


def read_document(content, ext):
    if ext == "txt":
        return content.decode("utf-8-sig")[:500000]
    if ext == "docx":
        with zipfile.ZipFile(BytesIO(content)) as archive:
            if sum(item.file_size for item in archive.infolist()) > 20000000:
                raise ValueError("Document too large")
        doc = Document(BytesIO(content))
        lines = [p.text for p in doc.paragraphs]
        lines.extend(" | ".join(c.text for c in row.cells) for t in doc.tables for row in t.rows)
        return "\n".join(lines)[:500000]
    if ext != "pdf":
        raise ValueError("Unsupported document")
    with fitz.open(stream=content, filetype="pdf") as doc:
        if doc.needs_pass or len(doc) > 150:
            raise ValueError("Protected or long PDF")
        return "\f".join(page.get_text() for page in doc)[:500000]


def make_pdf(text):
    if not text.strip() or len(text) > 100000:
        raise HTTPException(400, "Provide 1–100,000 characters of text.")
    import html
    story = fitz.Story(html="<div>" + html.escape(text).replace("\n", "<br>") + "</div>")
    output = BytesIO()
    writer = fitz.DocumentWriter(output)
    rect = fitz.paper_rect("a4")
    for _ in range(200):
        device = writer.begin_page(rect)
        more, _ = story.place(rect + (42, 42, -42, -42))
        story.draw(device)
        writer.end_page()
        if not more:
            writer.close()
            return output.getvalue()
    raise HTTPException(400, "Please split this text into shorter sections.")


def media(content, ext, target, seconds):
    binary = shutil.which("ffmpeg")
    if not binary:
        raise HTTPException(503, "FFmpeg is required on the server for media conversion.")
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / ("source." + ext)
        output = Path(folder) / ("result." + target)
        args = [binary, "-nostdin", "-v", "error", "-threads", "2", "-protocol_whitelist", "file"]
        if target == "mp4":
            with Image.open(BytesIO(content), formats=["PNG", "JPEG"]) as img:
                if img.width * img.height > 20000000:
                    raise ValueError()
                img.thumbnail((1280, 1280))
                source = Path(folder) / "frame.png"
                img.convert("RGB").save(source)
            width, height = img.width + img.width % 2, img.height + img.height % 2
            args += ["-i", str(source), "-t", "5", "-vf",
                     f"pad={width}:{height},scale=iw*2:ih*2,zoompan=z='1+0.001*on':"
                     f"x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=125:s={width}x{height}:fps=25",
                     "-c:v", "libx264", "-pix_fmt", "yuv420p"]
        else:
            source.write_bytes(content)
            args += ["-f", "matroska" if ext == "webm" else "mov"]
            if target == "jpg":
                args += ["-ss", str(seconds)]
            args += ["-i", str(source)]
            if target == "jpg":
                args += ["-map", "0:v:0", "-frames:v", "1", "-q:v", "2"]
            else:
                args += ["-map", "0:a:0", "-c:a", "libmp3lame", "-b:a", "160k"]
        subprocess.run(args + ["-threads", "2", str(output)], check=True, timeout=60,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not output.exists() or not 0 < output.stat().st_size <= 50000000:
            raise ValueError()
        return output.read_bytes()


def convert(target, file, text, seconds):
    if target not in FORMATS:
        raise HTTPException(400, "Choose a supported output format.")
    ext = (file.filename or "").split(".")[-1].lower() if file else "txt"
    if ext not in FORMATS[target]:
        raise HTTPException(400, "Expected input: " + ", ".join(sorted(FORMATS[target])))
    content = file.file.read(25000001) if file else text.encode()
    if len(content) > 25000000:
        raise HTTPException(413, "Choose a file up to 25 MB.")
    try:
        if target == "docx":
            extracted = read_document(content, ext)
            if not extracted.strip() or len(extracted) >= 500000:
                raise HTTPException(400, "Use a shorter PDF with selectable text.")
            doc = Document()
            for i, page in enumerate(extracted.split("\f")):
                if i:
                    doc.add_page_break()
                doc.add_paragraph(page)
            output = BytesIO()
            doc.save(output)
            result = output.getvalue()
        elif target == "pdf":
            result = make_pdf(content.decode("utf-8-sig"))
        else:
            result = media(content, ext, target, seconds)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(400, "Conversion failed. Check the file, audio track or frame time. PDFs must be unlocked and ≤150 pages.") from exc
    return Response(result, media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="converted.{target}"',
                             "Cache-Control": "no-store"})
