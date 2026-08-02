"""Immutable local source storage and PDF-to-evidence extraction."""

from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
from pathlib import Path
from typing import Iterable
from uuid import UUID

from app.database import Database


class ArtifactStore:
    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def run_dir(self, run_id: UUID | str) -> Path:
        directory = self.root / str(run_id)
        directory.mkdir(parents=True, exist_ok=True)
        return directory

    def save_upload(self, run_id: UUID | str, filename: str, source) -> tuple[Path, str]:
        safe_name = Path(filename).name or "source.pdf"
        target = self.run_dir(run_id) / "sources" / safe_name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("wb") as output:
            shutil.copyfileobj(source, output)
        return target, self.sha256(target)

    @staticmethod
    def sha256(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    def report_path(self, run_id: UUID | str) -> Path:
        return self.run_dir(run_id) / "report.md"

    def draft_report_path(self, run_id: UUID | str) -> Path:
        return self.run_dir(run_id) / "draft_report.md"

    def qualitative_report_path(self, run_id: UUID | str) -> Path:
        return self.run_dir(run_id) / "qualitative_report.md"

    def complete_report_path(self, run_id: UUID | str) -> Path:
        return self.run_dir(run_id) / "turtle_analysis_report.md"

    def model_report_path(self, run_id: UUID | str) -> Path:
        return self.run_dir(run_id) / "model_generated_report.md"

    def rejected_model_report_path(self, run_id: UUID | str) -> Path:
        return self.run_dir(run_id) / "model_generated_report_rejected.md"

    def validation_diagnostics_path(self, run_id: UUID | str) -> Path:
        return self.run_dir(run_id) / "validation_diagnostics.md"

    def pdf_strategy_data_pack_path(self, run_id: UUID | str) -> Path:
        """Compatibility artifact for original Phase 2 PDF extraction."""
        return self.run_dir(run_id) / "data_pack_report.md"


def extract_pdf_evidence(db: Database, run_id: UUID | str, source_id: UUID | str, pdf_path: Path) -> int:
    """Extract page-local evidence. Empty/garbled pages are not treated as proof."""
    try:
        import pdfplumber
    except ImportError as exc:  # pragma: no cover - installation guard
        raise RuntimeError("pdfplumber is required for PDF extraction") from exc

    inserted = 0
    with pdfplumber.open(pdf_path) as pdf:
        for page_number, page in enumerate(pdf.pages, start=1):
            text = (page.extract_text() or "").strip()
            if len(text) < 30:
                continue
            quality = "high" if len(text) >= 200 else "medium"
            # Keep evidence chunks page-bound so a citation never crosses a page boundary.
            for start in range(0, len(text), 5000):
                chunk = text[start:start + 5000]
                db.add_evidence(run_id, source_id, page=page_number, char_start=start,
                                char_end=start + len(chunk), text=chunk, extraction_quality=quality)
                inserted += 1
    return inserted


def create_ocr_derivative(pdf_path: Path) -> Path | None:
    """Run local OCR when available; never send source documents to an OCR service."""
    executable = shutil.which("ocrmypdf")
    if not executable:
        return None
    target = pdf_path.with_name(f"{pdf_path.stem}.ocr.pdf")
    try:
        completed = subprocess.run([executable, "--skip-text", "--force-ocr", str(pdf_path), str(target)],
                                   capture_output=True, text=True, timeout=600, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if completed.returncode != 0 or not target.exists():
        return None
    return target


def extract_web_evidence(db: Database, run_id: UUID | str, source_id: UUID | str, content: bytes) -> int:
    """Create immutable evidence chunks from a captured allowlisted web page."""
    text = content.decode("utf-8", errors="replace")
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", text, flags=re.I | re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    count = 0
    for start in range(0, len(text), 5000):
        chunk = text[start:start + 5000]
        if len(chunk) < 30:
            continue
        db.add_evidence(run_id, source_id, page=None, char_start=start, char_end=start + len(chunk),
                        text=chunk, extraction_quality="medium")
        count += 1
    return count


def source_coverage(sources: Iterable[dict], evidence: Iterable[dict]) -> dict[str, int]:
    return {"sources": len(list(sources)), "evidence_blocks": len(list(evidence))}
