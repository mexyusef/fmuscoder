"""Built-in tools using Tree-sitter for code analysis."""

from __future__ import annotations

import os
from pathlib import Path

from ..core.tree_sitter import (
    get_parser_pool,
    SymbolKind,
    MermaidGenerator,
    generate_metrics_table,
)
from ..core.slash import SlashContext, get_slash_registry


_cached_index = None
_cached_root = None


def _get_index(ctx: SlashContext):
    global _cached_index, _cached_root
    from .codebase import CodebaseIndexer

    root = ctx.working_dir
    if _cached_root != root or _cached_index is None:
        indexer = CodebaseIndexer(root)
        _cached_index = indexer.index()
        _cached_root = root
    return _cached_index


def cmd_index(args: str, ctx: SlashContext) -> str:
    from .codebase import CodebaseIndexer

    path = args.strip() if args.strip() else ctx.working_dir
    indexer = CodebaseIndexer(path)
    index = indexer.index()

    global _cached_index, _cached_root
    _cached_index = index
    _cached_root = path

    total_lines = sum(m.lines_of_code for m in index.file_metrics.values())
    total_funcs = sum(m.function_count for m in index.file_metrics.values())
    total_classes = sum(m.class_count for m in index.file_metrics.values())

    return f"📊 Indexed {len(index.files)} files, {total_lines} lines, {len(index.symbol_table.symbols)} symbols"


def cmd_symbols(args: str, ctx: SlashContext) -> str:
    if not args.strip():
        return "Usage: /symbols <query>"

    parts = args.split()
    query = parts[0]
    kind = None

    if "--type" in parts:
        idx = parts.index("--type")
        if idx + 1 < len(parts):
            kind_map = {
                "function": SymbolKind.FUNCTION,
                "class": SymbolKind.CLASS,
                "method": SymbolKind.METHOD,
            }
            kind = kind_map.get(parts[idx + 1].lower())

    index = _get_index(ctx)
    symbols = index.search_symbols(query, kind)

    if not symbols:
        return f"No symbols found for '{query}'"

    lines = [f"Found {len(symbols)} symbols:"]
    for s in symbols[:10]:
        lines.append(f"  {s.name} ({s.kind.value}) - {Path(s.file_path).name}:{s.start_line + 1}")
    return "\n".join(lines)


def cmd_define(args: str, ctx: SlashContext) -> str:
    if not args.strip():
        return "Usage: /define <symbol>"

    index = _get_index(ctx)
    symbols = index.symbol_table.find_by_name(args.strip())

    if not symbols:
        return f"Symbol '{args.strip()}' not found"

    s = symbols[0]
    return f"📍 {s.name} ({s.kind.value})\n  File: {s.file_path}:{s.start_line + 1}"


def cmd_metrics(args: str, ctx: SlashContext) -> str:
    path = args.strip() if args.strip() else ctx.working_dir
    if not os.path.isabs(path):
        path = os.path.join(ctx.working_dir, path)

    index = _get_index(ctx)

    if os.path.isfile(path):
        m = index.file_metrics.get(path)
        if not m:
            return f"No metrics for {path}"
        return f"📊 {Path(path).name}: {m.lines_of_code} lines, {m.function_count} functions, complexity {m.cyclomatic_complexity}"
    else:
        metrics = [m for fp, m in index.file_metrics.items() if fp.startswith(path)]
        if not metrics:
            return f"No metrics for {path}"
        total_loc = sum(m.lines_of_code for m in metrics)
        total_funcs = sum(m.function_count for m in metrics)
        return f"📊 {len(metrics)} files, {total_loc} lines, {total_funcs} functions"


def cmd_structure(args: str, ctx: SlashContext) -> str:
    if not args.strip():
        return "Usage: /structure <file>"

    file_path = args.strip()
    if not os.path.isabs(file_path):
        file_path = os.path.join(ctx.working_dir, file_path)

    index = _get_index(ctx)
    symbols = index.get_file_symbols(file_path)

    if not symbols:
        return f"No symbols in {file_path}"

    lines = [f"🏗️ {Path(file_path).name}:"]
    for s in symbols[:15]:
        lines.append(f"  {s.kind.value}: {s.name}")
    return "\n".join(lines)


def cmd_ast(args: str, ctx: SlashContext) -> str:
    """Show AST of a file."""
    parts = args.strip().split()
    if not parts:
        return "Usage: /ast <file> [--depth N]"

    file_path = parts[0]
    if not os.path.isabs(file_path):
        file_path = os.path.join(ctx.working_dir, file_path)

    depth = 5
    if "--depth" in parts:
        idx = parts.index("--depth")
        if idx + 1 < len(parts):
            try:
                depth = int(parts[idx + 1])
            except ValueError:
                pass

    pool = get_parser_pool()
    result = pool.parse_file(file_path)

    if not result.success:
        return f"Failed to parse {file_path}: {result.error}"

    if result.root_node:
        mermaid = MermaidGenerator.ast_tree(result.root_node.to_dict(), depth)
        return f"🌳 AST for {Path(file_path).name}:\n\n```mermaid\n{mermaid}\n```"

    return "No AST generated"


def cmd_deps(args: str, ctx: SlashContext) -> str:
    """Show file dependencies."""
    index = _get_index(ctx)

    if args.strip():
        # Single file
        file_path = args.strip()
        if not os.path.isabs(file_path):
            file_path = os.path.join(ctx.working_dir, file_path)

        deps = index.dependencies.get(file_path, [])

        if not deps:
            return f"No dependencies found for {file_path}"

        lines = [f"📦 Dependencies for {Path(file_path).name}:\n"]
        for dep in deps:
            lines.append(f"  → {Path(dep).name}")

        return "\n".join(lines)
    else:
        # All dependencies
        if not index.dependencies:
            return "No dependencies indexed. Run /index first."

        files = list(index.dependencies.keys())[:20]
        mermaid = MermaidGenerator.dependency_graph(files, index.dependencies)
        return f"📦 Dependency Graph:\n\n```mermaid\n{mermaid}\n```"


def register_tree_sitter_commands():
    registry = get_slash_registry()
    registry.register("index", "Index codebase", cmd_index)
    registry.register("symbols", "Search symbols", cmd_symbols)
    registry.register("define", "Find definition", cmd_define)
    registry.register("metrics", "Code metrics", cmd_metrics)
    registry.register("structure", "File structure", cmd_structure)
    registry.register("ast", "Show AST", cmd_ast)
    registry.register("deps", "Show dependencies", cmd_deps)


register_tree_sitter_commands()
