import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if "--trigger" in sys.argv:
    from runecast.trigger import trigger_cli
    raise SystemExit(trigger_cli(sys.argv))

from runecast.app import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
