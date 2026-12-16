from app.services.text_cleaner import clean_text
from app.services.text_chunking import chunk_text
from app.services.text_chunking import chunk_pages
from app.services.text_extractor import extract_pdf_pages
import os

def process_extracted_text(text_path: str):
    # Load extracted text
    with open(text_path, "r", encoding="utf-8") as f:
        raw_text = f.read()

    # Clean text
    cleaned_text = clean_text(raw_text)

    # Chunk text
    chunks = chunk_text(cleaned_text)

    return chunks


def process_document(file_path: str, text_path: str):
    """Return (page_number, chunk_text) pairs; non-PDF formats have null pages."""
    if os.path.splitext(file_path)[1].lower() == ".pdf":
        pages = [(number, clean_text(text)) for number, text in extract_pdf_pages(file_path)]
        return chunk_pages(pages)
    return [(None, chunk) for chunk in process_extracted_text(text_path)]
