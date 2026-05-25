import io

import pdfplumber


class PDFTextExtractionError(Exception):
    pass


def extract_text(pdf_bytes: bytes) -> str:
    if not pdf_bytes.startswith(b"%PDF"):
        raise PDFTextExtractionError("File is not a valid PDF")

    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        parts = [page.extract_text() or "" for page in pdf.pages]

    text = "\n".join(parts).strip().replace("\n", " ")
    if not text:
        raise PDFTextExtractionError("PDF contains no extractable text")

    return text
