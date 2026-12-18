#!/usr/bin/env python
import os
import sys
from pathlib import Path

import environ


def main():
    # Read .env first so DJANGO_SETTINGS_MODULE can be set there. Real environment
    # variables win over the file.
    environ.Env.read_env(Path(__file__).resolve().parent / ".env")
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")
    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
