"""PyInstaller entry script (a plain top-level script avoids package-relative
import pitfalls in the frozen bundle). Equivalent to ``python -m quotatray``."""

from quotatray.app import main

if __name__ == "__main__":
    raise SystemExit(main())
