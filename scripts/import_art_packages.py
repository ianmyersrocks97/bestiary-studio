"""Run the portable, verified Bestiary source package importer."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "worker"))
from art_catalog import main

if __name__ == "__main__":
    main()
