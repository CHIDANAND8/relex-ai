import csv
import os
import re
import zipfile
from io import BytesIO, StringIO
from urllib.parse import quote

import requests
from fastapi import HTTPException, Response, UploadFile
from openpyxl import Workbook, load_workbook
from PIL import Image
from services.workspace_files import convert, read_document

OUTPUTS = {
    "docx": r"docx?|word(?: document)?",
    "xlsx": r"xlsx?|excel|xl|spreadsheet",
    "csv": r"csv", "pdf": r"pdf", "txt": r"txt|plain text|text",
    "mp4": r"video|mp4", "jpg": r"image|frame|photo|picture|png|jpg|jpeg",
    "mp3": r"sound|music|audio|mp3",
}
MIME = {"docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "csv": "text/csv", "pdf": "application/pdf", "txt": "text/plain",
        "mp4": "video/mp4", "jpg": "image/jpeg", "mp3": "audio/mpeg"}


def intent(prompt):
    prefix = (r"\b(?:to|into|as|extract|generate|make|create|produce|draw|export|save|convert to|give me|turn into)"
              r"\s+(?:(?:an?|the|this|new|short|animated|editable|downloadable|an? \d+ second)\s+)*")
    options = []
    instruction = prompt.split("\n", 1)[0].split(":", 1)[0]
    if re.match(r"^(?:how (?:do|can|to)|what (?:is|does)|why)\b", instruction, re.I):
        return None, ""
    for target, pattern in OUTPUTS.items():
        for match in re.finditer(prefix + r"(?:" + pattern + r")\b", instruction, re.I):
            options.append((match.start(), match.end(), target))
    if not options:
        return None, ""
    start, end, target = max(options)
    content = re.sub(r"^(?:\s+(?:file|sheets?|document|workbook)\b)?\s*(?:(?:from|of|with|for|showing|about|containing)\b)?\s*[:\-–]?\s*",
                     "", prompt[end:], count=1, flags=re.I)
    content = re.sub(r"^(?:(?:this|the following|my)\s+)?(?:text|data|table|description)\s*:\s*", "", content, flags=re.I)
    if re.fullmatch(r"(?:this|the following|my)(?: text| data| file| pdf| image| video)?[.!]?", content, re.I):
        content = ""
    if not content and start and not re.match(r"^(?:please |can you )?(?:convert|turn|export|save|change|cvert|make|put|text|this|pdf|video|image|csv|docx?|file)\b", prompt, re.I):
        content = prompt[:start].strip()
    return target, content.strip()


def sheet_text(data):
    with zipfile.ZipFile(BytesIO(data)) as archive:
        if sum(x.file_size for x in archive.infolist()) > 20000000:
            raise ValueError()
    book = load_workbook(BytesIO(data), read_only=True, data_only=True)
    buf = StringIO()
    try:
        sheet = book.active
        if (sheet.max_row or 0) * (sheet.max_column or 0) > 100000:
            raise ValueError()
        writer = csv.writer(buf)
        for row in sheet.values:
            writer.writerow(row)
            if buf.tell() > 500000:
                raise ValueError()
        return buf.getvalue()
    finally:
        book.close()


def tabulate(text, target):
    first = text.splitlines()[0]
    delimiter = next((d for d in ("\t", "|", ";", ",") if d in first), ",")
    rows = csv.reader(StringIO(text), delimiter=delimiter, skipinitialspace=True)
    output = StringIO()
    if target == "xlsx":
        book = Workbook(write_only=True)
        writer = book.create_sheet("Data").append
    else:
        writer = csv.writer(output).writerow
    for row in rows:
        if len(row) > 16384 or any(len(cell) > 32767 for cell in row):
            raise HTTPException(400, "Please split long cells or rows into smaller ones.")
        writer(["'" + cell if cell.lstrip().startswith(("=", "+", "-", "@")) and
                not re.fullmatch(r"[+-]?\d+(\.\d+)?", cell) else cell for cell in row])
    if target == "csv":
        return output.getvalue().encode("utf-8-sig")
    buf = BytesIO()
    book.save(buf)
    return buf.getvalue()


def visual(prompt, target):
    if len(prompt) > 1200:
        raise HTTPException(400, "Use a shorter visual description (up to 1,200 characters).")
    # Only explicit visual prompts use an external provider. Never forward attachments.
    endpoint = os.getenv("HR_VIDEO_URL" if target == "mp4" else "HR_IMAGE_URL")
    try:
        if endpoint:
            key = os.getenv("HR_MEDIA_KEY")
            headers = {"Authorization": "Bearer " + key} if key else {}
            response = requests.post(endpoint, json={"prompt": prompt}, headers=headers, timeout=100, stream=True)
        else:
            response = requests.get("https://image.pollinations.ai/prompt/" + quote(prompt, safe=""),
                                    params={"width": 1024, "height": 576, "nologo": "true"},
                                    timeout=60, stream=True)
        with response:
            response.raise_for_status()
            buf = BytesIO()
            for chunk in response.iter_content(65536):
                buf.write(chunk)
                if buf.tell() > 25000000:
                    raise ValueError()
        if endpoint and target == "mp4":
            if buf.getvalue()[4:8] != b"ftyp":
                raise ValueError()
            return buf.getvalue()
        buf.seek(0)
        with Image.open(buf, formats=["PNG", "JPEG", "WEBP"]) as image:
            if image.width * image.height > 20000000:
                raise ValueError()
            out = BytesIO()
            image.convert("RGB").save(out, "JPEG", quality=94)
    except Exception as exc:
        raise HTTPException(503, "The visual generator is unavailable. Check the server's image or video provider.") from exc
    if target == "mp4":
        out.seek(0)
        return convert("mp4", UploadFile(out, filename="scene.jpg"), "", 0).body
    return out.getvalue()


def build_file(target, content, file, prompt):
    ext = (file.filename or "").split(".")[-1].lower() if file else ""
    if file and ext in {"mp4", "mov", "webm", "png", "jpg", "jpeg"}:
        if target not in {"mp4", "jpg", "mp3"}:
            raise HTTPException(400, "Use a document or paste text for this output.")
        timestamp = re.search(r"\b(\d+(?:\.\d+)?)\s*(?:s|sec|seconds?)\b", prompt, re.I)
        data = convert(target, file, "", float(timestamp[1]) if timestamp else 0).body
    elif target == "docx" and ext == "pdf":
        data = convert(target, file, "", 0).body
    elif target in {"jpg", "mp4"}:
        if file or not content:
            raise HTTPException(400, "Type a visual description, or attach an image for video or a video for frame extraction.")
        data = visual(content, target)
    elif target == "mp3":
        raise HTTPException(400, "Attach a video with + to extract its audio.")
    else:
        if file:
            raw = file.file.read(5000001)
            if len(raw) > 5000000:
                raise HTTPException(413, "Use a document up to 5 MB.")
            try:
                content = sheet_text(raw) if ext == "xlsx" else read_document(raw, "txt" if ext == "csv" else ext)
            except Exception as exc:
                raise HTTPException(400, "Use a readable PDF, DOCX, CSV, XLSX or TXT file.") from exc
        if not content.strip() or len(content) >= 500000:
            raise HTTPException(400, "Attach a readable document with + or paste your text after a colon.")
        if target in {"csv", "xlsx"}:
            data = tabulate(content, target)
        elif target == "txt":
            data = content.encode()
        else:
            data = convert(target, None, content, 0).body
    return Response(data, media_type=MIME[target], headers={"Cache-Control": "no-store",
                    "Content-Disposition": f'attachment; filename="relex.{target}"'})
