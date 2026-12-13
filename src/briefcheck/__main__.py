"""Allow invoking `python -m briefcheck ...`."""

import sys

from briefcheck.cli import main

if __name__ == "__main__":
    sys.exit(main())

