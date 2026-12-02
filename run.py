"""Launch the Polaroid Generator desktop app: python run.py [files or folders...]"""

import sys

from polaroid.ui.app import main

if __name__ == "__main__":
    sys.exit(main())
