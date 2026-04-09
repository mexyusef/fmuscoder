"""Markdown frontmatter parser utility."""

from typing import Tuple

try:
    import yaml
except Exception:  # pragma: no cover - optional dependency
    yaml = None


def parse_frontmatter(content: str) -> Tuple[dict, str]:
    """Parse frontmatter from markdown content.

    Args:
        content: Raw markdown content

    Returns:
        Tuple of (frontmatter dict, body content)
    """
    # Check for frontmatter
    if not content.startswith("---"):
        return {}, content

    # Split on first --- after the opening ---
    parts = content[4:].split("\n---", 1)

    if len(parts) < 2:
        return {}, content

    frontmatter_text = parts[0].strip()
    body = parts[1].strip() if len(parts) > 1 else ""

    if yaml is not None:
        try:
            parsed = yaml.safe_load(frontmatter_text)
            if isinstance(parsed, dict):
                return parsed, body
        except Exception:
            pass

    # Fallback: parse simple YAML-like frontmatter
    frontmatter = {}
    for line in frontmatter_text.split("\n"):
        if ":" in line:
            key, value = line.split(":", 1)
            frontmatter[key.strip()] = value.strip()

    return frontmatter, body


def extract_frontmatter(content: str) -> str:
    """Extract just the frontmatter section."""
    if not content.startswith("---"):
        return ""

    parts = content[4:].split("\n---", 1)
    if len(parts) < 2:
        return ""

    return parts[0].strip()
