from __future__ import annotations

from typing import Optional


def _decode_bytes_fallback(raw: bytes) -> str:
    if not raw:
        return ""
    # Try common encodings first.
    for enc in ("utf-8", "utf-16", "latin-1"):
        try:
            return raw.decode(enc, errors="ignore")
        except Exception:
            continue
    return raw.decode("utf-8", errors="ignore")


def extract_text_from_txt(file_bytes: bytes) -> str:
    return _decode_bytes_fallback(file_bytes)


def extract_text_from_pdf(file_bytes: bytes) -> str:
    """Extract text from an in-memory PDF.

    Uses PyMuPDF (fitz).
    """
    if not file_bytes:
        return ""

    try:
        import fitz  # PyMuPDF
    except Exception as e:
        raise RuntimeError(
            "PyMuPDF is required for PDF parsing. Install with: pip install pymupdf"
        ) from e

    try:
        doc = fitz.open(stream=file_bytes, filetype="pdf")
    except Exception as e:
        raise RuntimeError("Failed to open PDF") from e

    chunks = []
    for page in doc:
        try:
            txt = page.get_text("text")
        except Exception:
            txt = ""
        if txt:
            chunks.append(txt)

    return "\n".join(chunks).strip()


def extract_text_from_resume_upload(
    *,
    filename: Optional[str],
    content_type: Optional[str],
    file_bytes: bytes,
) -> str:
    """Route by extension/content_type; raise on unsupported files."""

    name = (filename or "").lower().strip()
    ctype = (content_type or "").lower().strip()

    if name.endswith(".pdf") or "pdf" in ctype:
        return extract_text_from_pdf(file_bytes)

    if name.endswith(".txt") or "text/plain" in ctype or "text" in ctype:
        return extract_text_from_txt(file_bytes)

    # If no reliable hints, try txt as a best-effort before failing.
    if not name and not ctype:
        return extract_text_from_txt(file_bytes)

    raise RuntimeError(f"Unsupported resume file type: filename={filename!r}, content_type={content_type!r}")

