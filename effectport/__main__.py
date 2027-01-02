"""`python -m effectport` does the same as the `effectport` command."""
import sys

from .tools import cli

sys.exit(cli())
