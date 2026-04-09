"""FmusCoder tools package.

This package contains built-in tools for code analysis and manipulation.
"""

# Import tree-sitter tools to register slash commands
from . import tree_sitter_tools

__all__ = ["tree_sitter_tools"]