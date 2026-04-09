"""Codebase analysis tools for FmusCoder.

Provides tools for indexing, searching, and analyzing codebases.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional
from dataclasses import dataclass, field
import structlog

from ..core.tree_sitter import (
    get_parser_pool,
    get_query_engine,
    SymbolExtractor,
    SymbolTable,
    Symbol,
    SymbolKind,
    ImportResolver,
    ReferenceFinder,
    MetricsCalculator,
    CodeMetrics,
    SUPPORTED_LANGUAGES,
)

logger = structlog.get_logger()


# File patterns to include/exclude
INCLUDE_PATTERNS = {
    ".py", ".pyi", ".pyw",
    ".js", ".jsx", ".mjs", ".cjs",
    ".ts", ".tsx", ".mts", ".cts",
    ".go", ".rs", ".java",
    ".c", ".h", ".cpp", ".cc", ".cxx", ".hpp", ".hh",
    ".json", ".yaml", ".yml",
    ".md", ".markdown",
}

EXCLUDE_DIRS = {
    "node_modules", "venv", ".venv", "env", ".env",
    "__pycache__", ".git", ".hg", ".svn",
    "dist", "build", "target", "out",
    ".next", ".nuxt", "coverage",
    "vendor", "third_party",
}


@dataclass
class CodebaseIndex:
    """Index of a codebase."""
    
    root_path: str
    files: list[str] = field(default_factory=list)
    symbol_table: SymbolTable = field(default_factory=SymbolTable)
    file_metrics: dict[str, CodeMetrics] = field(default_factory=dict)
    dependencies: dict[str, list[str]] = field(default_factory=dict)
    
    def search_symbols(self, query: str, kind: Optional[SymbolKind] = None) -> list[Symbol]:
        """Search for symbols matching a query."""
        results = self.symbol_table.search(query)
        if kind:
            results = [s for s in results if s.kind == kind]
        return results
    
    def get_file_symbols(self, file_path: str) -> list[Symbol]:
        """Get all symbols in a file."""
        return self.symbol_table.find_by_file(file_path)
    
    def get_metrics(self, file_path: str) -> Optional[CodeMetrics]:
        """Get metrics for a file."""
        return self.file_metrics.get(file_path)


class CodebaseIndexer:
    """Index a codebase for analysis."""
    
    def __init__(self, root_path: str | Path):
        self.root_path = Path(root_path).resolve()
        self._parser_pool = get_parser_pool()
        self._query_engine = get_query_engine()
        self._symbol_extractor = SymbolExtractor()
        self._metrics_calculator = MetricsCalculator()
        self._import_resolver = ImportResolver(self.root_path)
    
    def index(self, max_files: int = 1000) -> CodebaseIndex:
        """Index the codebase."""
        index = CodebaseIndex(root_path=str(self.root_path))
        
        # Find all source files
        files = self._find_source_files(max_files)
        index.files = [str(f) for f in files]
        
        logger.info(f"Indexing {len(files)} files...")
        
        # Process each file
        for file_path in files:
            try:
                self._index_file(file_path, index)
            except Exception as e:
                logger.warning(f"Failed to index {file_path}: {e}")
        
        logger.info(f"Indexed {len(index.symbol_table.symbols)} symbols")
        return index
    
    def _find_source_files(self, max_files: int) -> list[Path]:
        """Find all source files in the codebase."""
        files = []
        
        for root, dirs, filenames in os.walk(self.root_path):
            # Filter out excluded directories
            dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS]
            
            for filename in filenames:
                ext = Path(filename).suffix.lower()
                if ext in INCLUDE_PATTERNS:
                    files.append(Path(root) / filename)
                    
                    if len(files) >= max_files:
                        return files
        
        return files
    
    def _index_file(self, file_path: Path, index: CodebaseIndex) -> None:
        """Index a single file."""
        # Parse the file
        result = self._parser_pool.parse_file(file_path)
        if not result.success:
            return
        
        # Extract symbols
        symbols = self._symbol_extractor.extract(result)
        for symbol in symbols:
            index.symbol_table.add(symbol)
        
        # Calculate metrics
        metrics = self._metrics_calculator.calculate(result)
        index.file_metrics[str(file_path)] = metrics
        
        # Resolve imports
        imports = self._import_resolver.resolve_imports(result)
        if imports:
            index.dependencies[str(file_path)] = [
                i.resolved_path for i in imports if i.resolved_path
            ]


def format_symbol_result(symbol: Symbol) -> str:
    """Format a symbol for display."""
    kind_icons = {
        SymbolKind.FUNCTION: "ƒ",
        SymbolKind.CLASS: "C",
        SymbolKind.METHOD: "m",
        SymbolKind.VARIABLE: "v",
        SymbolKind.CONSTANT: "K",
        SymbolKind.INTERFACE: "I",
        SymbolKind.STRUCT: "S",
        SymbolKind.ENUM: "E",
    }
    
    icon = kind_icons.get(symbol.kind, "?")
    location = f"{Path(symbol.file_path).name}:{symbol.start_line + 1}"
    
    result = f"{icon} {symbol.name}"
    if symbol.signature:
        result += f" {symbol.signature}"
    result += f" [{location}]"
    
    return result


def format_metrics(metrics: CodeMetrics) -> str:
    """Format metrics for display."""
    lines = [
        f"File: {metrics.file_path}",
        f"  Lines: {metrics.lines_of_code} (blank: {metrics.blank_lines}, comments: {metrics.comment_lines})",
        f"  Functions: {metrics.function_count}, Classes: {metrics.class_count}",
        f"  Complexity: {metrics.cyclomatic_complexity}, Max nesting: {metrics.max_nesting_depth}",
    ]
    return "\n".join(lines)


# Tool functions for use in agents

def index_codebase(path: str = ".", max_files: int = 1000) -> CodebaseIndex:
    """Index a codebase for analysis.
    
    Args:
        path: Root directory to index
        max_files: Maximum number of files to index
        
    Returns:
        CodebaseIndex with symbols, metrics, and dependencies
    """
    indexer = CodebaseIndexer(path)
    return indexer.index(max_files)


def search_symbols(index: CodebaseIndex, query: str, kind: Optional[str] = None) -> list[Symbol]:
    """Search for symbols in an indexed codebase.
    
    Args:
        index: Codebase index
        query: Search query
        kind: Optional symbol kind filter (function, class, method, variable)
        
    Returns:
        List of matching symbols
    """
    kind_enum = SymbolKind(kind) if kind else None
    return index.search_symbols(query, kind_enum)


def get_definition(index: CodebaseIndex, symbol_name: str) -> Optional[Symbol]:
    """Find the definition of a symbol.
    
    Args:
        index: Codebase index
        symbol_name: Name of the symbol to find
        
    Returns:
        Symbol definition or None
    """
    symbols = index.symbol_table.find_by_name(symbol_name)
    for symbol in symbols:
        if symbol.kind in (SymbolKind.FUNCTION, SymbolKind.CLASS, SymbolKind.METHOD):
            return symbol
    return symbols[0] if symbols else None


def get_file_overview(index: CodebaseIndex, file_path: str) -> str:
    """Get an overview of a file.
    
    Args:
        index: Codebase index
        file_path: Path to the file
        
    Returns:
        Formatted overview string
    """
    symbols = index.get_file_symbols(file_path)
    metrics = index.get_metrics(file_path)
    
    lines = [f"=== {file_path} ==="]
    
    if metrics:
        lines.append(f"Lines: {metrics.lines_of_code} | Functions: {metrics.function_count} | Classes: {metrics.class_count}")
    
    lines.append("")
    
    # Group symbols by kind
    functions = [s for s in symbols if s.kind == SymbolKind.FUNCTION]
    classes = [s for s in symbols if s.kind in (SymbolKind.CLASS, SymbolKind.STRUCT)]
    
    if classes:
        lines.append("Classes:")
        for cls in classes:
            lines.append(f"  class {cls.name}")
            # Find methods in this class
            methods = [s for s in symbols if s.kind == SymbolKind.METHOD and s.parent == cls.name]
            for method in methods:
                lines.append(f"    {method.name}()")
    
    if functions:
        lines.append("Functions:")
        for func in functions:
            lines.append(f"  {func.name}()")
    
    return "\n".join(lines)