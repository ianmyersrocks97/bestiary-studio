r"""CLI entry point for importing the Bestiary voice recording book.

Parses the source PDF and writes the recording-book.json used by the
voice-intake pipeline.

Usage:
    python import_voice_book.py <source_pdf> <output_json>

Example:
    python scripts\import_voice_book.py \
        C:\Users\ianmy\.t3\userdata\attachments\ea3bc4e0-9af8-4f72-a118-4d2a0551d7a4-403a7e3c-5ff9-402d-8343-93788f5f3fd6-pdf.pdf \
        production\voice-intake-20261117\recording-book.json
"""

import sys
from pathlib import Path

# Ensure the project root is on the path so we can import worker modules
project_root = Path(__file__).resolve().parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from worker.voice_book import write_recording_book


def main() -> None:
    if len(sys.argv) < 3:
        print("Usage: python import_voice_book.py <source_pdf> <output_json>")
        sys.exit(1)

    source_pdf = sys.argv[1]
    output_json = sys.argv[2]

    # Make paths relative to project root if they're not absolute
    src = Path(source_pdf)
    if not src.is_absolute():
        src = project_root / source_pdf

    out = Path(output_json)
    if not out.is_absolute():
        out = project_root / output_json

    write_recording_book(str(src), str(out))


if __name__ == "__main__":
    main()
