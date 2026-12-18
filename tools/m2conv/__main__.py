"""Allow `python3 -m m2conv <command> ...` (delegates to .cli.main)."""

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
