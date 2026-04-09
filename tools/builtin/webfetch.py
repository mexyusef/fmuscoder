"""Web fetch tool for retrieving web content."""

import asyncio

import httpx
import structlog
from pydantic import Field

from fmuscoder.tools.base import Tool, ToolContext, ToolParameters, ToolResult

logger = structlog.get_logger()


class WebFetchParameters(ToolParameters):
    """Parameters for the web fetch tool."""

    url: str = Field(..., description="URL to fetch")
    max_length: int = Field(5000, description="Maximum characters to return")
    timeout: int = Field(30, description="Request timeout in seconds")


class WebFetchTool(Tool):
    """Tool for fetching web content."""

    tool_id = "webfetch"
    description = "Fetch content from a URL. Use this to read web pages, documentation, etc."
    parameters = WebFetchParameters

    async def execute(self, params: WebFetchParameters, ctx: ToolContext) -> ToolResult:
        """Fetch content from URL."""
        try:
            async with httpx.AsyncClient(timeout=params.timeout, follow_redirects=True) as client:
                response = await client.get(params.url)
                response.raise_for_status()

                # Try to get text content
                content = response.text

                # Basic HTML cleaning (very simple)
                if "<html" in content.lower() or "<!doctype" in content.lower():
                    content = self._extract_text(content)

                # Truncate if too long
                if len(content) > params.max_length:
                    content = (
                        content[: params.max_length]
                        + f"\n... ({len(content) - params.max_length} characters truncated)"
                    )

                return ToolResult(
                    output=content,
                    metadata={
                        "url": str(response.url),
                        "status_code": response.status_code,
                        "content_type": response.headers.get("content-type", "unknown"),
                        "length": len(content),
                    },
                )

        except httpx.TimeoutException:
            return ToolResult(
                output=f"Error: Request timed out after {params.timeout}s",
                success=False,
            )
        except httpx.HTTPStatusError as e:
            return ToolResult(
                output=f"Error: HTTP {e.response.status_code} - {e.response.reason_phrase}",
                success=False,
            )
        except Exception as e:
            return ToolResult(
                output=f"Error fetching URL: {e}",
                success=False,
            )

    def _extract_text(self, html: str) -> str:
        """Simple HTML to text extraction."""
        import re

        # Remove script and style tags
        html = re.sub(r"<script[^>]*>.*?</script>", "", html, flags=re.DOTALL | re.IGNORECASE)
        html = re.sub(r"<style[^>]*>.*?</style>", "", html, flags=re.DOTALL | re.IGNORECASE)

        # Remove common navigation/footer elements
        html = re.sub(r"<nav[^>]*>.*?</nav>", "", html, flags=re.DOTALL | re.IGNORECASE)
        html = re.sub(r"<footer[^>]*>.*?</footer>", "", html, flags=re.DOTALL | re.IGNORECASE)
        html = re.sub(r"<header[^>]*>.*?</header>", "", html, flags=re.DOTALL | re.IGNORECASE)

        # Replace common tags with newlines
        html = re.sub(r"<br\s*/?>", "\n", html, flags=re.IGNORECASE)
        html = re.sub(r"<p[^>]*>", "\n\n", html, flags=re.IGNORECASE)
        html = re.sub(r"</p>", "", html, flags=re.IGNORECASE)
        html = re.sub(r"<div[^>]*>", "\n", html, flags=re.IGNORECASE)
        html = re.sub(r"</div>", "", html, flags=re.IGNORECASE)
        html = re.sub(r"<li[^>]*>", "\n• ", html, flags=re.IGNORECASE)
        html = re.sub(r"</li>", "", html, flags=re.IGNORECASE)
        html = re.sub(r"<h[1-6][^>]*>", "\n\n# ", html, flags=re.IGNORECASE)
        html = re.sub(r"</h[1-6]>", "\n", html, flags=re.IGNORECASE)

        # Remove all remaining tags
        html = re.sub(r"<[^>]+>", "", html)

        # Decode HTML entities
        import html as html_module

        html = html_module.unescape(html)

        # Clean up whitespace
        lines = [line.strip() for line in html.splitlines()]
        lines = [line for line in lines if line]

        return "\n".join(lines)
