import argparse

from extract_pdfs import search_passages


def main():
    parser = argparse.ArgumentParser(description="Search the two SEBI circulars.")
    parser.add_argument("phrase", help="Text to search for")
    args = parser.parse_args()

    if not args.phrase.strip():
        parser.error("Enter a phrase to search for.")

    results = list(search_passages(args.phrase))
    if not results:
        print("No matching passages found.")
        return

    for filename, page_number, excerpt in results:
        print(f"\n{filename} | page {page_number}")
        print(excerpt)


if __name__ == "__main__":
    main()
