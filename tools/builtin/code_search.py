"""Code search tool - Exa AI-powered code search.

This tool provides TWO methods for code search:
1. Exa API - Direct API access for semantic code search
2. Exa MCP - Model Context Protocol for rich code context

Use this for:
- Finding API documentation and examples
- Getting code snippets for libraries/frameworks
- Understanding best practices and patterns
- Up-to-date integration guides

Examples:
  {
    "query": "React useState hook examples",
    "method": "mcp",
    "tokens_num": 5000
  }

  {
    "query": "Python pandas dataframe filtering",
    "method": "api",
    "max_results": 5
  }
"""

from __future__ import annotations

import os
from typing import Any, Literal

import httpx
from pydantic import Field

from fmuscoder.tools.base import Tool, ToolContext, ToolParameters, ToolResult


class CodeSearchParameters(ToolParameters):
    """Parameters for code search."""

    query: str = Field(
        ...,
        description="Search query (e.g., 'React useState hook examples', 'Python pandas filtering')",
    )
    method: Literal["api", "mcp"] = Field(
        default="mcp",
        description="Search method: 'mcp' for rich context (default), 'api' for quick results",
    )
    # API method params
    max_results: int = Field(
        default=5,
        description="Maximum results (for API method)",
        ge=1,
        le=10,
    )
    # MCP method params
    tokens_num: int = Field(
        default=5000,
        description="Context size in tokens (for MCP method, 1000-50000)",
        ge=1000,
        le=50000,
    )


class ExaSearchTool(Tool):
    """Tool for AI-powered code search using Exa.

    This tool provides access to Exa's powerful code search through two methods:

    1. MCP Method (default) - Best for learning and understanding:
       - Returns rich, contextual code examples
       - Up to 50,000 tokens of content
       - Best for: API docs, patterns, best practices

    2. API Method - Best for quick lookups:
       - Returns structured search results
       - Links to source code
       - Best for: Finding repositories, quick references

    Examples:

    MCP method (rich context):
      {
        "query": "React useState hook examples",
        "method": "mcp",
        "tokens_num": 5000
      }

    API method (quick results):
      {
        "query": "Python pandas dataframe filtering",
        "method": "api",
        "max_results": 5
      }
    """

    tool_id = "code_search"
    description = """Search for code using Exa's AI-powered search.

Provides rich code context and examples for any programming task.

Two search methods:
- MCP (default): Rich contextual results, great for learning
- API: Quick structured results with links

Examples:
  {
    "query": "React useState hook examples",
    "method": "mcp",
    "tokens_num": 5000
  }

  {
    "query": "Python pandas filtering",
    "method": "api",
    "max_results": 5
  }
"""
    parameters = CodeSearchParameters

    # Exa MCP endpoint
    EXA_MCP_URL = "https://mcp.exa.ai/mcp"

    async def execute(self, params: CodeSearchParameters, ctx: ToolContext) -> ToolResult:
        """Execute code search using selected method."""
        if params.method == "mcp":
            return await self._search_mcp(params)
        else:
            return await self._search_api(params)

    async def _search_mcp(self, params: CodeSearchParameters) -> ToolResult:
        """Search using Exa MCP for rich context."""
        try:
            # Build MCP request
            request_body = {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "get_code_context_exa",
                    "arguments": {
                        "query": params.query,
                        "tokensNum": params.tokens_num,
                    },
                },
            }

            # Make request to Exa MCP
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.post(
                    self.EXA_MCP_URL,
                    json=request_body,
                    headers={
                        "Content-Type": "application/json",
                        "Accept": "application/json",
                    },
                )

                if response.status_code != 200:
                    return ToolResult(
                        output=f"Error: Exa MCP returned status {response.status_code}",
                        success=False,
                    )

                data = response.json()

                # Check for errors
                if "error" in data:
                    error_msg = data["error"].get("message", "Unknown error")
                    return ToolResult(
                        output=f"Exa MCP Error: {error_msg}",
                        success=False,
                    )

                # Extract result
                result = data.get("result", {})
                content = result.get("content", "") if isinstance(result, dict) else ""

                if not content:
                    return ToolResult(
                        output="No results found for the query.",
                        metadata={"query": params.query, "method": "mcp"},
                    )

                # Format output
                output_lines = [
                    f"## Code Search Results (MCP)",
                    f"Query: {params.query}",
                    f"Context: ~{params.tokens_num} tokens",
                    "",
                    "---",
                    "",
                    content,
                ]

                return ToolResult(
                    output="\n".join(output_lines),
                    metadata={
                        "query": params.query,
                        "method": "mcp",
                        "tokens_requested": params.tokens_num,
                        "content_length": len(content),
                    },
                )

        except httpx.TimeoutException:
            return ToolResult(
                output="Error: Request to Exa MCP timed out. Please try again.",
                success=False,
            )
        except Exception as e:
            return ToolResult(
                output=f"Error searching with MCP: {e}",
                success=False,
            )

    async def _search_api(self, params: CodeSearchParameters) -> ToolResult:
        """Search using Exa API for structured results."""
        try:
            # Try to import exa-py
            try:
                from exa import Exa
            except ImportError:
                return ToolResult(
                    output="Error: Exa SDK not installed. Install with: pip install exa-py",
                    success=False,
                )

            # Get API key
            api_key = os.environ.get("EXA_API_KEY")
            if not api_key:
                return ToolResult(
                    output="Error: EXA_API_KEY not set. Get one at https://exa.ai",
                    success=False,
                )

            exa = Exa(api_key)

            # Search
            query = f"{params.query} language:code"

            results = exa.search(
                query=query,
                num_results=params.max_results,
                type="code",
            )

            if not results or not results.results:
                return ToolResult(
                    output="No results found",
                    metadata={"query": params.query, "method": "api"},
                )

            # Format output
            output_lines = [
                f"## Code Search Results (API)",
                f"Query: {params.query}",
                f"Found: {len(results.results)} results",
                "",
                "---",
                "",
            ]

            for i, r in enumerate(results.results, 1):
                output_lines.append(f"### {i}. {r.title}")
                output_lines.append(f"URL: {r.url}")
                if r.snippet:
                    snippet = r.snippet[:300] + "..." if len(r.snippet) > 300 else r.snippet
                    output_lines.append(f"> {snippet}")
                output_lines.append("")

            return ToolResult(
                output="\n".join(output_lines),
                metadata={
                    "query": params.query,
                    "method": "api",
                    "results": [{"title": r.title, "url": r.url} for r in results.results],
                },
            )

        except Exception as e:
            return ToolResult(
                output=f"Error searching with API: {e}",
                success=False,
            )
