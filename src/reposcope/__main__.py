"""Allow ``python -m reposcope``."""

import sys

from reposcope.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
