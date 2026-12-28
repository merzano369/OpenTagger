import multiprocessing
import sys

from opentagger.cli import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
