"""Convert uploaded KYC PDFs into 200 DPI PNG page images."""
import os
import fitz


def pdf_to_images(pdf_paths: list[str], subject_id: str, output_dir: str) -> list[dict]:
    """Render each PDF page as a 200 DPI PNG and group paths by document."""
    os.makedirs(output_dir, exist_ok=True)
    results = []

    for pdf_path in pdf_paths:
        doc_name = os.path.basename(pdf_path).replace(".pdf", "")
        print(f"  [pdf_to_images] Converting {doc_name}.pdf for {subject_id}...")

        try:
            doc = fitz.open(pdf_path)
        except Exception as exc:
            print(f"  [pdf_to_images] Failed to open {pdf_path}: {exc}")
            continue

        paths = []
        mat = fitz.Matrix(200 / 72, 200 / 72)
        for i, page in enumerate(doc):
            pix = page.get_pixmap(matrix=mat)
            out_path = os.path.join(output_dir, f"{doc_name}_page_{i}.png")
            pix.save(out_path)
            paths.append(out_path)

        results.append({"doc_name": doc_name, "pages": paths})

    return results
