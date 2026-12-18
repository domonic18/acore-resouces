"""支持 `python3 -m m2conv <command> ...`（委托给 .cli.main）。"""

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
