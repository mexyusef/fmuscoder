"""Web search tool using Tavily API with key rotation."""

import json
from typing import Any

import httpx
import structlog
from pydantic import Field

from fmuscoder.tools.base import Tool, ToolContext, ToolParameters, ToolResult
from fmuscoder.core.key_rotation import get_key_rotator, get_key

logger = structlog.get_logger()


class WebSearchParameters(ToolParameters):
    """Parameters for the web search tool."""

    query: str = Field(..., description="The search query")
    max_results: int = Field(5, description="Maximum number of results to return")
    search_depth: str = Field("basic", description="Search depth: 'basic' or 'advanced'")
    include_domains: list[str] | None = Field(
        None, description="List of domains to include in search"
    )
    exclude_domains: list[str] | None = Field(
        None, description="List of domains to exclude from search"
    )
    include_answer: bool = Field(False, description="Include an AI-generated answer")
    include_raw_content: bool = Field(
        False, description="Include raw content of search results"
    )


class WebSearchTool(Tool):
    """Tool for web search using Tavily API.

    Features:
    - AI-optimized search results
    - Key rotation support for multiple API keys
    - Domain filtering
    - Optional AI-generated answers
    """

    tool_id = "websearch"
    description = (
        "Search the web for information. Use this to find current information, "
        "documentation, news, or any content available online. "
        "Returns relevant search results with titles, URLs, and snippets."
    )
    parameters = WebSearchParameters

    async def execute(self, params: WebSearchParameters, ctx: ToolContext) -> ToolResult:
        """Execute web search using Tavily API."""
        # Get API key from rotation system
        api_key = get_key("tavily")
        
        if not api_key:
            return ToolResult(
                output="Error: No Tavily API key configured. "
                "Add keys to ~/TAVILY_API_KEYS.json or set TAVILY_API_KEY environment variable.\n"
                "Format: [{\"name\": \"key1\", \"key\": \"tvly-xxx\", \"is_valid\": true}]",
                success=False,
            )

        # Build request
        request_data: dict[str, Any] = {
            "query": params.query,
            "max_results": params.max_results,
            "search_depth": params.search_depth,
            "include_answer": params.include_answer,
            "include_raw_content": params.include_raw_content,
        }

        if params.include_domains:
            request_data["include_domains"] = params.include_domains
        if params.exclude_domains:
            request_data["exclude_domains"] = params.exclude_domains

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(
                    "https://api.tavily.com/search",
                    headers={
                        "Content-Type": "application/json",
                        "Authorization": f"Bearer {api_key}",
                    },
                    json=request_data,
                )
                response.raise_for_status()
                data = response.json()

            # Format results
            results = self._format_results(data, params)
            
            # Mark success for key tracking
            rotator = get_key_rotator("tavily")
            # Find the key that was used and mark success
            for key_info in rotator._keys:
                if key_info.key == api_key:
                    rotator.mark_success(key_info)
                    break

            return ToolResult(
                output=results,
                metadata={
                    "query": params.query,
                    "num_results": len(data.get("results", [])),
                    "search_depth": params.search_depth,
                },
            )

        except httpx.HTTPStatusError as e:
            # Mark key error
            from fmuscoder.core.key_rotation import mark_key_error
            mark_key_error("tavily", str(e))
            
            if e.response.status_code == 401:
                return ToolResult(
                    output="Error: Invalid Tavily API key. Check your key configuration.",
                    success=False,
                )
            elif e.response.status_code == 429:
                return ToolResult(
                    output="Error: Tavily API rate limit exceeded. Try again later or add more keys.",
                    success=False,
                )
            else:
                return ToolResult(
                    output=f"Error: Tavily API error ({e.response.status_code}): {e.response.text}",
                    success=False,
                )
        except httpx.TimeoutException:
            return ToolResult(
                output="Error: Tavily API request timed out",
                success=False,
            )
        except Exception as e:
            logger.error(f"Web search error: {e}")
            return ToolResult(
                output=f"Error performing web search: {e}",
                success=False,
            )

    def _format_results(self, data: dict, params: WebSearchParameters) -> str:
        """Format search results for display."""
        lines = []

        # Include AI answer if available
        if params.include_answer and data.get("answer"):
            lines.append("## Answer")
            lines.append(data["answer"])
            lines.append("")

        # Format search results
        results = data.get("results", [])
        if not results:
            return "No results found for your query."

        lines.append(f"## Search Results ({len(results)} found)")
        lines.append("")

        for i, result in enumerate(results, 1):
            title = result.get("title", "Untitled")
            url = result.get("url", "")
            content = result.get("content", "")
            score = result.get("score", 0)

            lines.append(f"### {i}. {title}")
            lines.append(f"**URL:** {url}")
            lines.append(f"**Relevance:** {score:.2f}")
            lines.append(f"**Snippet:** {content}")
            
            if params.include_raw_content and result.get("raw_content"):
                raw = result["raw_content"]
                if len(raw) > 500:
                    raw = raw[:500] + "..."
                lines.append(f"**Content:** {raw}")
            
            lines.append("")

        return "\n".join(lines)


class WebSearchExtractParameters(ToolParameters):
    """Parameters for extract tool."""

    urls: list[str] = Field(..., description="List of URLs to extract content from")


class WebSearchExtractTool(Tool):
    """Tool for extracting content from URLs using Tavily Extract API."""

    tool_id = "webextract"
    description = (
        "Extract content from specific URLs. Use this to get the full content "
        "from web pages when you have specific URLs."
    )
    parameters = WebSearchExtractParameters

    async def execute(
        self, params: WebSearchExtractParameters, ctx: ToolContext
    ) -> ToolResult:
        """Extract content from URLs using Tavily Extract API."""
        api_key = get_key("tavily")
        
        if not api_key:
            return ToolResult(
                output="Error: No Tavily API key configured.",
                success=False,
            )

        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.post(
                    "https://api.tavily.com/extract",
                    headers={
                        "Content-Type": "application/json",
                        "Authorization": f"Bearer {api_key}",
                    },
                    json={"urls": params.urls},
                )
                response.raise_for_status()
                data = response.json()

            results = data.get("results", [])
            failed = data.get("failed", [])

            lines = ["## Extracted Content", ""]

            for result in results:
                url = result.get("url", "")
                content = result.get("raw_content", "")
                lines.append(f"### {url}")
                lines.append(content[:5000] if len(content) > 5000 else content)
                lines.append("")

            if failed:
                lines.append("### Failed URLs")
                for f in failed:
                    lines.append(f"- {f.get('url', 'unknown')}: {f.get('error', 'unknown error')}")

            return ToolResult(
                output="\n".join(lines),
                metadata={"num_extracted": len(results), "num_failed": len(failed)},
            )

        except Exception as e:
            from fmuscoder.core.key_rotation import mark_key_error
            mark_key_error("tavily", str(e))
            return ToolResult(
                output=f"Error extracting content: {e}",
                success=False,
            )