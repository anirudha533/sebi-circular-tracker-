import re
from pathlib import Path

from pypdf import PdfReader

DATA_FOLDER = Path(__file__).resolve().parent / "data"
PDF_FILES = [
    DATA_FOLDER / "sebi-2023.pdf",
    DATA_FOLDER / "sebi-2025.pdf",
]


def search_passages(phrase, excerpt_length=240):
    pattern = re.compile(re.escape(" ".join(phrase.split())), re.IGNORECASE)

    for pdf_file in PDF_FILES:
        reader = PdfReader(pdf_file)

        for page_number, page in enumerate(reader.pages, start=1):
            text = " ".join((page.extract_text() or "").split())
            match = pattern.search(text)

            if match:
                start = match.start()
                yield pdf_file.name, page_number, text[start : start + excerpt_length]


if __name__ == "__main__":
    for filename, page_number, excerpt in search_passages(
        "minimum application size", excerpt_length=200
    ):
        print(f"\n{filename} | page {page_number}")
        print(excerpt)
