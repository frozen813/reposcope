"""Scan directory trees for Git repositories and report their status."""

__version__ = "0.1.0"

from reposcope.models import RepoStatus, ScanResult
from reposcope.scanner import scan

__all__ = ["RepoStatus", "ScanResult", "scan", "__version__"]
