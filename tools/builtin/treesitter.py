"""Tree-sitter tools for FmusCoder.

These tools allow the LLM to use tree-sitter capabilities directly.
"""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import Field

from fmuscoder.core.tree_sitter import (
    get_parser_pool,
    SymbolKind,
    MermaidGenerator,
    generate_metrics_table,
)
from fmuscoder.tools.base import Tool, ToolContext, ToolParameters, ToolResult
from fmuscoder.tools.codebase import CodebaseIndexer


_cached_index = None
_cached_root = None


def _get_index(working_dir: str):
    global _cached_index, _cached_root
    if _cached_root != working_dir or _cached_index is None:
        indexer = CodebaseIndexer(working_dir)
        _cached_index = indexer.index()
        _cached_root = working_dir
    return _cached_index


class IndexCodebaseParameters(ToolParameters):
    """Parameters for indexing codebase."""

    path: str | None = Field(None, description="Path to index (default: current directory)")


class IndexCodebaseTool(Tool):
    """Tool to index the codebase for analysis."""

    tool_id = "index_codebase"
    description = (
        "Index the codebase for analysis. Must be called before using other tree-sitter tools."
    )
    parameters = IndexCodebaseParameters

    async def execute(self, params: IndexCodebaseParameters, ctx: ToolContext) -> ToolResult:
        try:
            target_path = params.path or ctx.working_dir
            indexer = CodebaseIndexer(target_path)
            index = indexer.index()

            global _cached_index, _cached_root
            _cached_index = index
            _cached_root = target_path

            total_lines = sum(m.lines_of_code for m in index.file_metrics.values())
            total_funcs = sum(m.function_count for m in index.file_metrics.values())
            total_classes = sum(m.class_count for m in index.file_metrics.values())

            return ToolResult(
                output=f"Indexed {len(index.files)} files, {total_lines} lines, {total_funcs} functions, {total_classes} classes",
            )
        except Exception as e:
            return ToolResult(output=f"Error: {e}", success=False)


class SearchSymbolsParameters(ToolParameters):
    """Parameters for searching symbols."""

    query: str = Field(..., description="Symbol name to search for")
    kind: str | None = Field(None, description="Filter by kind: function, class, method, variable")


class SearchSymbolsTool(Tool):
    """Tool to search for symbols in the codebase."""

    tool_id = "search_symbols"
    description = "Search for symbols (functions, classes, etc.) in the indexed codebase."
    parameters = SearchSymbolsParameters

    async def execute(self, params: SearchSymbolsParameters, ctx: ToolContext) -> ToolResult:
        try:
            index = _get_index(ctx.working_dir)

            kind = None
            if params.kind:
                kind_map = {
                    "function": SymbolKind.FUNCTION,
                    "class": SymbolKind.CLASS,
                    "method": SymbolKind.METHOD,
                    "variable": SymbolKind.VARIABLE,
                }
                kind = kind_map.get(params.kind.lower())

            symbols = index.search_symbols(params.query, kind)

            if not symbols:
                return ToolResult(output=f"No symbols found for '{params.query}'")

            lines = [f"Found {len(symbols)} symbols:"]
            for s in symbols[:10]:
                lines.append(
                    f"  {s.name} ({s.kind.value}) - {Path(s.file_path).name}:{s.start_line + 1}"
                )

            return ToolResult(output="\n".join(lines))
        except Exception as e:
            return ToolResult(output=f"Error: {e}", success=False)


class FindDefinitionParameters(ToolParameters):
    """Parameters for finding definition."""

    symbol: str = Field(..., description="Symbol name to find")


class FindDefinitionTool(Tool):
    """Tool to find the definition of a symbol."""

    tool_id = "find_definition"
    description = "Find the definition of a symbol in the codebase."
    parameters = FindDefinitionParameters

    async def execute(self, params: FindDefinitionParameters, ctx: ToolContext) -> ToolResult:
        try:
            index = _get_index(ctx.working_dir)
            symbols = index.symbol_table.find_by_name(params.symbol)

            if not symbols:
                return ToolResult(output=f"Symbol '{params.symbol}' not found")

            s = symbols[0]
            return ToolResult(
                output=f"📍 {s.name} ({s.kind.value})\n  File: {s.file_path}:{s.start_line + 1}"
            )
        except Exception as e:
            return ToolResult(output=f"Error: {e}", success=False)


class CodeMetricsParameters(ToolParameters):
    """Parameters for code metrics."""

    path: str | None = Field(None, description="Path to analyze")


class CodeMetricsTool(Tool):
    """Tool to get code metrics."""

    tool_id = "code_metrics"
    description = "Get code metrics (lines, functions, classes) for the codebase."
    parameters = CodeMetricsParameters

    async def execute(self, params: CodeMetricsParameters, ctx: ToolContext) -> ToolResult:
        try:
            target_path = params.path or ctx.working_dir
            index = _get_index(target_path)

            output = generate_metrics_table(index)
            return ToolResult(output=output)
        except Exception as e:
            return ToolResult(output=f"Error: {e}", success=False)


class FileStructureParameters(ToolParameters):
    """Parameters for file structure."""

    file: str = Field(..., description="File path to analyze")


class FileStructureTool(Tool):
    """Tool to show file structure."""

    tool_id = "file_structure"
    description = "Show the structure of a file with its classes and functions."
    parameters = FileStructureParameters

    async def execute(self, params: FileStructureParameters, ctx: ToolContext) -> ToolResult:
        try:
            file_path = params.file
            if not os.path.isabs(file_path):
                file_path = os.path.join(ctx.working_dir, file_path)

            index = _get_index(ctx.working_dir)
            symbols = index.symbol_table.find_by_file(file_path)

            if not symbols:
                return ToolResult(output=f"No symbols found in {params.file}")

            lines = [f"🏗️ Structure of {os.path.basename(params.file)}:"]

            classes = [s for s in symbols if s.kind == SymbolKind.CLASS]
            functions = [s for s in symbols if s.kind == SymbolKind.FUNCTION]
            methods = [s for s in symbols if s.kind == SymbolKind.METHOD]

            for c in classes:
                lines.append(f"  class {c.name} ({c.start_line + 1})")
            for f in functions:
                lines.append(f"  function {f.name} ({f.start_line + 1})")
            for m in methods:
                lines.append(f"    method {m.name} ({m.start_line + 1})")

            return ToolResult(output="\n".join(lines))
        except Exception as e:
            return ToolResult(output=f"Error: {e}", success=False)


class ShowAstParameters(ToolParameters):
    """Parameters for showing AST."""

    file: str = Field(..., description="File path to parse")


class ShowAstTool(Tool):
    """Tool to show AST of a file."""

    tool_id = "show_ast"
    description = "Show the Abstract Syntax Tree (AST) of a file."
    parameters = ShowAstParameters

    async def execute(self, params: ShowAstParameters, ctx: ToolContext) -> ToolResult:
        try:
            file_path = params.file
            if not os.path.isabs(file_path):
                file_path = os.path.join(ctx.working_dir, file_path)

            if not os.path.exists(file_path):
                return ToolResult(output=f"File not found: {file_path}", success=False)

            from fmuscoder.core.tree_sitter.parser import TreeSitterParser

            parser = TreeSitterParser()
            code = Path(file_path).read_text()
            tree = parser.parse(code, Path(file_path).suffix[1:] or "python")

            if not tree:
                return ToolResult(output=f"Could not parse {params.file}", success=False)

            lines = []
            indent = "  "

            def visit(node, depth=0):
                lines.append(f"{indent * depth}{node.type} [{node.start_point}:{node.end_point}]")
                if node.children:
                    for child in node.children:
                        visit(child, depth + 1)

            visit(tree.root_node)

            output_lines = [f"AST for {os.path.basename(params.file)}:"]
            output_lines.extend(lines[:50])
            if len(lines) > 50:
                output_lines.append(f"... and {len(lines) - 50} more nodes")

            return ToolResult(output="\n".join(output_lines))
        except Exception as e:
            return ToolResult(output=f"Error: {e}", success=False)


class ShowDependenciesParameters(ToolParameters):
    """Parameters for showing dependencies."""

    file: str | None = Field(None, description="File to show deps for (optional)")


class ShowDependenciesTool(Tool):
    """Tool to show dependencies."""

    tool_id = "show_dependencies"
    description = "Show dependencies of a file or the entire project."
    parameters = ShowDependenciesParameters

    async def execute(self, params: ShowDependenciesParameters, ctx: ToolContext) -> ToolResult:
        try:
            index = _get_index(ctx.working_dir)

            if params.file:
                file_path = params.file
                if not os.path.isabs(file_path):
                    file_path = os.path.join(ctx.working_dir, file_path)

                deps = index.dependencies.get(file_path, [])

                if not deps:
                    return ToolResult(output=f"No dependencies found for {params.file}")

                lines = [f"📦 Dependencies for {os.path.basename(params.file)}:"]
                for dep in deps:
                    lines.append(f"  → {os.path.basename(dep)}")

                return ToolResult(output="\n".join(lines))
            else:
                if not index.dependencies:
                    return ToolResult(output="No dependencies indexed. Run index_codebase first.")

                lines = ["📦 All Dependencies:"]
                for fp, deps in index.dependencies.items():
                    lines.append(f"\n{os.path.basename(fp)}:")
                    for dep in deps[:5]:
                        lines.append(f"  → {os.path.basename(dep)}")
                    if len(deps) > 5:
                        lines.append(f"  ... and {len(deps) - 5} more")

                return ToolResult(output="\n".join(lines))
        except Exception as e:
            return ToolResult(output=f"Error: {e}", success=False)
