"""Replace generated comic lettering with the saved script."""

import json
import subprocess
import sys

from PIL import Image

from caption_overlay import reletter


def main():
    source, font, mode = sys.argv[1:]
    panels = json.load(sys.stdin)
    with Image.open(source) as original:
        image = original.convert("RGBA")
    try:
        reletter(image, panels, font, mode)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2
    except (OSError, subprocess.SubprocessError):
        return 1
    image.save(sys.stdout.buffer, format="PNG")
    return 0


if __name__ == "__main__":
    sys.exit(main())
