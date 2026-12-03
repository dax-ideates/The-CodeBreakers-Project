"""Index a PDF so it can be selected in a ClearClause conversation."""

import argparse

from src.ingest import file_path
from src.pipeline import document_id_for_pdf, index_document


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", nargs="?", default=file_path)
    args = parser.parse_args()
    count = index_document(args.pdf)
    print(f"Indexed {count} chunks. Document ID: {document_id_for_pdf(args.pdf)}")
