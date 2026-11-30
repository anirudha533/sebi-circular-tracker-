from pathlib import Path

from pypdf import PdfReader

pdf_files = [
    Path("data/sebi-2023.pdf"),
    Path("data/sebi-2025.pdf"),
]

phrase = "minimum application size"

for pdf_file in pdf_files:
    reader = PdfReader(pdf_file)

    for page_number, page in enumerate(reader.pages, start=1):
        text = " ".join((page.extract_text() or "").split())
        match = text.lower().find(phrase)

        if match != -1:
            excerpt = text[match : match + 200]
            print(f"\n{pdf_file.name} | page {page_number}")
            print(excerpt)
