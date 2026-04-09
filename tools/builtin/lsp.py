"""LSP tool - Language Server Protocol operations for code intelligence.

This tool provides access to LSP operations like:
- goToDefinition: Jump to symbol definition
- findReferences: Find all references to a symbol
- hover: Get type/documentation info
- documentSymbol: List all symbols in a file
- completion: Get autocomplete suggestions

Based on OpenCode's lsp tool implementation.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Literal

from pydantic import Field

from fmuscoder.tools.base import Tool, ToolContext, ToolParameters, ToolResult
from fmuscoder.lsp.client import LSPClient, get_lsp_client


LSPOperation = Literal[
    "goToDefinition",
    "goToImplementation",
    "findReferences",
    "hover",
    "documentSymbol",
    "workspaceSymbol",
    "completion",
    "callHierarchy",
]


class LSPParameters(ToolParameters):
    """Parameters for the LSP tool."""

    operation: LSPOperation = Field(
        ...,
        description="The LSP operation to perform",
    )
    file_path: str = Field(
        ...,
        description="The absolute or relative path to the file",
    )
    line: int | None = Field(
        None,
        description="The line number (1-based, as shown in editors). Required for goToDefinition, findReferences, hover",
    )
    character: int | None = Field(
        None,
        description="The character offset (1-based, as shown in editors). Required for goToDefinition, findReferences, hover",
    )
    query: str | None = Field(
        None,
        description="Query string for workspaceSymbol operation",
    )


class LSPTool(Tool):
    """Tool for Language Server Protocol operations.

    This tool provides code intelligence via LSP servers:
    - goToDefinition: Jump to where a symbol is defined
    - findReferences: Find all usages of a symbol
    - hover: Get type information and documentation
    - documentSymbol: List all symbols in a file
    - workspaceSymbol: Search symbols across the workspace
    - completion: Get autocomplete suggestions

    Requires an LSP server to be running for the file type.
    Common LSP servers:
    - TypeScript: typescript-language-server
    - Python: pylsp, pyright
    - Rust: rust-analyzer
    - Go: gopls

    Example usage:
      {
        "operation": "goToDefinition",
        "file_path": "src/main.ts",
        "line": 42,
        "character": 15
      }
    """

    tool_id = "lsp"
    description = """Use Language Server Protocol for code intelligence operations.

This tool provides advanced code navigation and analysis via LSP servers.

Operations:
- goToDefinition: Jump to where a symbol is defined
- goToImplementation: Find implementations of interfaces/abstract methods
- findReferences: Find all usages of a symbol across the codebase
- hover: Get type information, documentation, and signatures
- documentSymbol: List all symbols (functions, classes, variables) in a file
- workspaceSymbol: Search for symbols across the entire workspace
- completion: Get autocomplete suggestions at a position
- callHierarchy: View who calls a function and what it calls

Requirements:
- An LSP server must be installed and running for the file type
- Line and character numbers are 1-based (as shown in editors)

Examples:

Go to definition:
  {
    "operation": "goToDefinition",
    "file_path": "src/main.ts",
    "line": 42,
    "character": 15
  }

Find implementations:
  {
    "operation": "goToImplementation",
    "file_path": "src/interfaces.ts",
    "line": 10,
    "character": 20
  }

Find references:
  {
    "operation": "findReferences",
    "file_path": "src/utils.ts",
    "line": 10,
    "character": 5
  }

Get hover info:
  {
    "operation": "hover",
    "file_path": "src/types.ts",
    "line": 25,
    "character": 10
  }

List symbols in file:
  {
    "operation": "documentSymbol",
    "file_path": "src/components/Button.tsx"
  }

Search workspace symbols:
  {
    "operation": "workspaceSymbol",
    "query": "UserController"
  }

View call hierarchy:
  {
    "operation": "callHierarchy",
    "file_path": "src/service.ts",
    "line": 15,
    "character": 8
  }
"""
    parameters = LSPParameters

    def _get_language_from_path(self, file_path: str) -> str:
        """Determine language from file extension."""
        ext = Path(file_path).suffix.lower()
        language_map = {
            ".ts": "typescript",
            ".tsx": "typescript",
            ".js": "javascript",
            ".jsx": "javascript",
            ".py": "python",
            ".rs": "rust",
            ".go": "go",
            ".java": "java",
            ".kt": "kotlin",
            ".scala": "scala",
            ".rb": "ruby",
            ".php": "php",
            ".cs": "csharp",
            ".cpp": "cpp",
            ".c": "c",
            ".h": "c",
            ".swift": "swift",
            ".dart": "dart",
        }
        return language_map.get(ext, "unknown")

    def _format_location(self, location: dict) -> str:
        """Format an LSP location for display."""
        if not location:
            return "Unknown location"

        uri = location.get("uri", "")
        range_info = location.get("range", {})
        start = range_info.get("start", {})
        line = start.get("line", 0) + 1  # Convert to 1-based
        character = start.get("character", 0) + 1

        # Extract file path from URI
        file_path = uri.replace("file://", "")

        return f"{file_path}:{line}:{character}"

    def _format_symbol(self, symbol: dict) -> str:
        """Format a symbol for display."""
        name = symbol.get("name", "Unknown")
        kind = symbol.get("kind", 0)
        kind_names = {
            1: "File",
            2: "Module",
            3: "Namespace",
            4: "Package",
            5: "Class",
            6: "Method",
            7: "Property",
            8: "Field",
            9: "Constructor",
            10: "Enum",
            11: "Interface",
            12: "Function",
            13: "Variable",
            14: "Constant",
            15: "String",
            16: "Number",
            17: "Boolean",
            18: "Array",
            19: "Object",
            20: "Key",
            21: "Null",
            22: "EnumMember",
            23: "Struct",
            24: "Event",
            25: "Operator",
            26: "TypeParameter",
        }
        kind_name = kind_names.get(kind, "Unknown")

        location = ""
        if "location" in symbol:
            location = f" at {self._format_location(symbol['location'])}"
        elif "range" in symbol:
            start = symbol["range"].get("start", {})
            line = start.get("line", 0) + 1
            location = f" (line {line})"

        return f"[{kind_name}] {name}{location}"

    async def execute(self, params: LSPParameters, ctx: ToolContext) -> ToolResult:
        """Execute an LSP operation."""
        try:
            # Resolve file path
            file_path = Path(params.file_path)
            if not file_path.is_absolute():
                file_path = Path(ctx.working_dir) / file_path
            file_path = file_path.resolve()

            if not file_path.exists() and params.operation != "workspaceSymbol":
                return ToolResult(
                    output=f"Error: File not found: {params.file_path}",
                    success=False,
                )

            # Get LSP client
            language = self._get_language_from_path(str(file_path))
            client = get_lsp_client(language)

            if not client:
                # Try to provide helpful guidance
                return ToolResult(
                    output=f"Error: No LSP server available for {language} files.\n\n"
                    f"To use LSP features for {language}, you need to:\n"
                    f"1. Install a language server for {language}\n"
                    f"2. Start the LSP server before running this tool\n\n"
                    f"Common language servers:\n"
                    f"- TypeScript: npm install -g typescript-language-server\n"
                    f"- Python: pip install python-lsp-server\n"
                    f"- Rust: rustup component add rust-analyzer\n"
                    f"- Go: go install golang.org/x/tools/gopls@latest",
                    success=False,
                )

            # Convert 1-based to 0-based line/character
            line = (params.line - 1) if params.line is not None else 0
            character = (params.character - 1) if params.character is not None else 0

            # Ensure file is opened in LSP
            if params.operation != "workspaceSymbol":
                content = file_path.read_text(encoding="utf-8") if file_path.exists() else ""
                await client.did_open(str(file_path), language, content)

            # Execute operation
            if params.operation == "goToDefinition":
                if params.line is None or params.character is None:
                    return ToolResult(
                        output="Error: line and character are required for goToDefinition",
                        success=False,
                    )

                result = await client.definition(str(file_path), line, character)

                if not result:
                    return ToolResult(output="No definition found")

                locations = [self._format_location(loc) for loc in result]
                return ToolResult(
                    output=f"Found {len(locations)} definition(s):\n"
                    + "\n".join(f"  - {loc}" for loc in locations),
                    metadata={"locations": result},
                )

            elif params.operation == "hover":
                if params.line is None or params.character is None:
                    return ToolResult(
                        output="Error: line and character are required for hover",
                        success=False,
                    )

                result = await client.hover(str(file_path), line, character)

                if not result:
                    return ToolResult(output="No hover information available")

                return ToolResult(
                    output=result,
                    metadata={"hover": result},
                )

            elif params.operation == "completion":
                if params.line is None or params.character is None:
                    return ToolResult(
                        output="Error: line and character are required for completion",
                        success=False,
                    )

                result = await client.completion(str(file_path), line, character)

                if not result:
                    return ToolResult(output="No completions available")

                completions = [f"  - {c.label} ({c.kind})" for c in result[:20]]  # Limit to 20
                return ToolResult(
                    output=f"Found {len(result)} completion(s):\n" + "\n".join(completions),
                    metadata={"completions": [{"label": c.label, "kind": c.kind} for c in result]},
                )

            elif params.operation == "documentSymbol":
                result = await client.document_symbol(str(file_path))

                if not result:
                    return ToolResult(output="No symbols found in file")

                symbols = [self._format_symbol(s) for s in result[:50]]  # Limit to 50
                return ToolResult(
                    output=f"Found {len(result)} symbol(s) in {params.file_path}:\n\n"
                    + "\n".join(f"  {s}" for s in symbols),
                    metadata={
                        "symbols": [{"name": s.get("name"), "kind": s.get("kind")} for s in result]
                    },
                )

            elif params.operation == "workspaceSymbol":
                if not params.query:
                    return ToolResult(
                        output="Error: query is required for workspaceSymbol",
                        success=False,
                    )

                result = await client.workspace_symbol(params.query)

                if not result:
                    return ToolResult(output=f"No symbols matching '{params.query}' found")

                symbols = [self._format_symbol(s) for s in result[:20]]  # Limit to 20
                return ToolResult(
                    output=f"Found {len(result)} symbol(s) matching '{params.query}':\n\n"
                    + "\n".join(f"  {s}" for s in symbols),
                    metadata={
                        "symbols": [
                            {
                                "name": s.get("name"),
                                "kind": s.get("kind"),
                                "container": s.get("containerName"),
                            }
                            for s in result
                        ]
                    },
                )

            elif params.operation == "goToImplementation":
                if params.line is None or params.character is None:
                    return ToolResult(
                        output="Error: line and character are required for goToImplementation",
                        success=False,
                    )

                result = await client.implementation(str(file_path), line, character)

                if not result:
                    return ToolResult(output="No implementations found")

                locations = [self._format_location(loc) for loc in result]
                return ToolResult(
                    output=f"Found {len(locations)} implementation(s):\n"
                    + "\n".join(f"  - {loc}" for loc in locations),
                    metadata={"locations": result},
                )

            elif params.operation == "callHierarchy":
                if params.line is None or params.character is None:
                    return ToolResult(
                        output="Error: line and character are required for callHierarchy",
                        success=False,
                    )

                # Prepare call hierarchy
                items = await client.prepare_call_hierarchy(str(file_path), line, character)

                if not items:
                    return ToolResult(output="No call hierarchy information available")

                # Get incoming and outgoing calls for the first item
                item = items[0]
                incoming = await client.incoming_calls(item)
                outgoing = await client.outgoing_calls(item)

                output_lines = [
                    f"Call hierarchy for {item.get('name', 'unknown')}:",
                    "",
                    f"## Incoming Calls ({len(incoming)}):",
                ]

                if incoming:
                    for call in incoming[:10]:  # Limit to 10
                        from_item = call.get("from", {})
                        from_name = from_item.get("name", "unknown")
                        from_uri = from_item.get("uri", "").replace("file://", "")
                        range_info = from_item.get("range", {}).get("start", {})
                        line_num = range_info.get("line", 0) + 1
                        output_lines.append(f"  - {from_name} at {from_uri}:{line_num}")
                else:
                    output_lines.append("  (none)")

                output_lines.extend(
                    [
                        "",
                        f"## Outgoing Calls ({len(outgoing)}):",
                    ]
                )

                if outgoing:
                    for call in outgoing[:10]:  # Limit to 10
                        to_item = call.get("to", {})
                        to_name = to_item.get("name", "unknown")
                        to_uri = to_item.get("uri", "").replace("file://", "")
                        range_info = to_item.get("range", {}).get("start", {})
                        line_num = range_info.get("line", 0) + 1
                        output_lines.append(f"  - {to_name} at {to_uri}:{line_num}")
                else:
                    output_lines.append("  (none)")

                return ToolResult(
                    output="\n".join(output_lines),
                    metadata={
                        "item": item,
                        "incoming_count": len(incoming),
                        "outgoing_count": len(outgoing),
                    },
                )

            else:
                return ToolResult(
                    output=f"Error: Unknown operation: {params.operation}",
                    success=False,
                )

        except Exception as e:
            return ToolResult(
                output=f"Error executing LSP operation: {e}",
                success=False,
            )
