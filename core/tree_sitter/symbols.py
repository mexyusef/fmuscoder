"""Symbol extraction and management.

Provides symbol table building and lookup capabilities.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Optional
import structlog

from .parser import ASTNode, ParseResult, get_parser_pool
from .queries import QueryEngine, get_query_engine

logger = structlog.get_logger()


class SymbolKind(Enum):
    """Kind of symbol."""
    FUNCTION = "function"
    CLASS = "class"
    METHOD = "method"
    VARIABLE = "variable"
    CONSTANT = "constant"
    IMPORT = "import"
    MODULE = "module"
    INTERFACE = "interface"
    STRUCT = "struct"
    ENUM = "enum"
    TRAIT = "trait"
    PROPERTY = "property"
    PARAMETER = "parameter"


@dataclass
class Symbol:
    """Represents a symbol in code."""
    
    name: str
    kind: SymbolKind
    file_path: str
    start_line: int
    start_column: int
    end_line: int
    end_column: int
    start_byte: int
    end_byte: int
    
    # Additional info
    signature: Optional[str] = None
    docstring: Optional[str] = None
    parent: Optional[str] = None  # Parent symbol name (for methods, nested classes)
    visibility: str = "public"  # public, private, protected
    
    # For imports
    imported_from: Optional[str] = None
    
    # Source context
    source_line: Optional[str] = None
    
    @property
    def location(self) -> str:
        """Get location string for display."""
        return f"{self.file_path}:{self.start_line + 1}:{self.start_column + 1}"
    
    @property
    def range_tuple(self) -> tuple[int, int, int, int]:
        """Get range as tuple (start_line, start_col, end_line, end_col)."""
        return (self.start_line, self.start_column, self.end_line, self.end_column)
    
    def to_dict(self) -> dict:
        """Convert to dictionary for serialization."""
        return {
            "name": self.name,
            "kind": self.kind.value,
            "file_path": self.file_path,
            "location": self.location,
            "signature": self.signature,
            "docstring": self.docstring,
            "parent": self.parent,
            "visibility": self.visibility,
        }


@dataclass
class SymbolTable:
    """Table of symbols from a codebase."""
    
    symbols: list[Symbol] = field(default_factory=list)
    _by_name: dict[str, list[Symbol]] = field(default_factory=dict)
    _by_file: dict[str, list[Symbol]] = field(default_factory=dict)
    
    def add(self, symbol: Symbol) -> None:
        """Add a symbol to the table."""
        self.symbols.append(symbol)
        
        # Index by name
        if symbol.name not in self._by_name:
            self._by_name[symbol.name] = []
        self._by_name[symbol.name].append(symbol)
        
        # Index by file
        if symbol.file_path not in self._by_file:
            self._by_file[symbol.file_path] = []
        self._by_file[symbol.file_path].append(symbol)
    
    def find_by_name(self, name: str) -> list[Symbol]:
        """Find symbols by name."""
        return self._by_name.get(name, [])
    
    def find_by_file(self, file_path: str) -> list[Symbol]:
        """Find symbols in a file."""
        return self._by_file.get(file_path, [])
    
    def find_functions(self) -> list[Symbol]:
        """Get all function symbols."""
        return [s for s in self.symbols if s.kind == SymbolKind.FUNCTION]
    
    def find_classes(self) -> list[Symbol]:
        """Get all class symbols."""
        return [s for s in self.symbols if s.kind in (SymbolKind.CLASS, SymbolKind.STRUCT)]
    
    def find_methods(self) -> list[Symbol]:
        """Get all method symbols."""
        return [s for s in self.symbols if s.kind == SymbolKind.METHOD]
    
    def search(self, query: str, fuzzy: bool = True) -> list[Symbol]:
        """Search for symbols matching a query."""
        query_lower = query.lower()
        results = []
        
        for symbol in self.symbols:
            if fuzzy:
                if query_lower in symbol.name.lower():
                    results.append(symbol)
            else:
                if symbol.name.lower().startswith(query_lower):
                    results.append(symbol)
        
        # Sort by relevance (exact match first, then by name length)
        def sort_key(s: Symbol) -> tuple[int, int]:
            exact = 0 if s.name.lower() == query_lower else 1
            return (exact, len(s.name))
        
        results.sort(key=sort_key)
        return results
    
    def clear(self) -> None:
        """Clear all symbols."""
        self.symbols.clear()
        self._by_name.clear()
        self._by_file.clear()


class SymbolExtractor:
    """Extract symbols from parsed code."""
    
    def __init__(self):
        self._query_engine = get_query_engine()
    
    def extract(self, parse_result: ParseResult) -> list[Symbol]:
        """Extract all symbols from a parse result."""
        if not parse_result.success:
            return []
        
        symbols = []
        
        # Extract functions
        symbols.extend(self._extract_functions(parse_result))
        
        # Extract classes
        symbols.extend(self._extract_classes(parse_result))
        
        # Extract imports
        symbols.extend(self._extract_imports(parse_result))
        
        # Extract variables
        symbols.extend(self._extract_variables(parse_result))
        
        return symbols
    
    def _extract_functions(self, parse_result: ParseResult) -> list[Symbol]:
        """Extract function definitions."""
        result = self._query_engine.query_functions(parse_result)
        symbols = []
        
        for node in result.get("function"):
            name_node = result.first("name")
            if not name_node:
                # Try to find name in children
                name_node = node.find_first("identifier")
            
            if name_node:
                symbol = Symbol(
                    name=name_node.text,
                    kind=SymbolKind.FUNCTION,
                    file_path=parse_result.file_path,
                    start_line=node.start_point[0],
                    start_column=node.start_point[1],
                    end_line=node.end_point[0],
                    end_column=node.end_point[1],
                    start_byte=node.start_byte,
                    end_byte=node.end_byte,
                    signature=self._extract_signature(node, parse_result.source),
                    source_line=self._get_source_line(parse_result.source, node.start_point[0]),
                )
                symbols.append(symbol)
        
        # Also check for methods
        for node in result.get("method"):
            name_node = result.first("name")
            if not name_node:
                name_node = node.find_first("property_identifier") or node.find_first("identifier")
            
            if name_node:
                symbol = Symbol(
                    name=name_node.text,
                    kind=SymbolKind.METHOD,
                    file_path=parse_result.file_path,
                    start_line=node.start_point[0],
                    start_column=node.start_point[1],
                    end_line=node.end_point[0],
                    end_column=node.end_point[1],
                    start_byte=node.start_byte,
                    end_byte=node.end_byte,
                    signature=self._extract_signature(node, parse_result.source),
                    source_line=self._get_source_line(parse_result.source, node.start_point[0]),
                )
                symbols.append(symbol)
        
        return symbols
    
    def _extract_classes(self, parse_result: ParseResult) -> list[Symbol]:
        """Extract class/struct definitions."""
        result = self._query_engine.query_classes(parse_result)
        symbols = []
        
        for capture_name in ["class", "struct", "interface", "enum", "trait"]:
            for node in result.get(capture_name):
                name_node = result.first("name")
                if not name_node:
                    name_node = node.find_first("identifier") or node.find_first("type_identifier")
                
                if name_node:
                    kind = {
                        "class": SymbolKind.CLASS,
                        "struct": SymbolKind.STRUCT,
                        "interface": SymbolKind.INTERFACE,
                        "enum": SymbolKind.ENUM,
                        "trait": SymbolKind.TRAIT,
                    }.get(capture_name, SymbolKind.CLASS)
                    
                    symbol = Symbol(
                        name=name_node.text,
                        kind=kind,
                        file_path=parse_result.file_path,
                        start_line=node.start_point[0],
                        start_column=node.start_point[1],
                        end_line=node.end_point[0],
                        end_column=node.end_point[1],
                        start_byte=node.start_byte,
                        end_byte=node.end_byte,
                        source_line=self._get_source_line(parse_result.source, node.start_point[0]),
                    )
                    symbols.append(symbol)
        
        return symbols
    
    def _extract_imports(self, parse_result: ParseResult) -> list[Symbol]:
        """Extract import statements."""
        result = self._query_engine.query_imports(parse_result)
        symbols = []
        
        for node in result.all_nodes():
            if node.type in ("import_statement", "import_from_statement", "import_declaration"):
                # Extract the imported module/package
                module_node = (
                    result.first("module") or 
                    result.first("source") or 
                    result.first("path")
                )
                
                if module_node:
                    symbol = Symbol(
                        name=module_node.text.strip('"\''),
                        kind=SymbolKind.IMPORT,
                        file_path=parse_result.file_path,
                        start_line=node.start_point[0],
                        start_column=node.start_point[1],
                        end_line=node.end_point[0],
                        end_column=node.end_point[1],
                        start_byte=node.start_byte,
                        end_byte=node.end_byte,
                        imported_from=module_node.text.strip('"\''),
                        source_line=self._get_source_line(parse_result.source, node.start_point[0]),
                    )
                    symbols.append(symbol)
        
        return symbols
    
    def _extract_variables(self, parse_result: ParseResult) -> list[Symbol]:
        """Extract variable declarations."""
        result = self._query_engine.query_variables(parse_result)
        symbols = []
        
        for node in result.get("variable") + result.get("assignment"):
            name_node = result.first("name")
            if not name_node:
                name_node = node.find_first("identifier")
            
            if name_node:
                # Determine if constant
                kind = SymbolKind.VARIABLE
                if node.type == "constant_declaration":
                    kind = SymbolKind.CONSTANT
                
                symbol = Symbol(
                    name=name_node.text,
                    kind=kind,
                    file_path=parse_result.file_path,
                    start_line=node.start_point[0],
                    start_column=node.start_point[1],
                    end_line=node.end_point[0],
                    end_column=node.end_point[1],
                    start_byte=node.start_byte,
                    end_byte=node.end_byte,
                    source_line=self._get_source_line(parse_result.source, node.start_point[0]),
                )
                symbols.append(symbol)
        
        return symbols
    
    def _extract_signature(self, node: ASTNode, source: str) -> str:
        """Extract function signature from node."""
        # Get the first line or up to first '{'
        text = node.text.split('\n')[0]
        if '{' in text:
            text = text.split('{')[0].strip()
        if len(text) > 80:
            text = text[:77] + "..."
        return text
    
    def _get_source_line(self, source: str, line: int) -> str:
        """Get a specific line from source."""
        lines = source.split('\n')
        if 0 <= line < len(lines):
            return lines[line]
        return ""


def extract_symbols(file_path: str | Path) -> list[Symbol]:
    """Convenience function to extract symbols from a file."""
    pool = get_parser_pool()
    result = pool.parse_file(file_path)
    
    if not result.success:
        return []
    
    extractor = SymbolExtractor()
    return extractor.extract(result)


def build_symbol_table(files: list[str | Path]) -> SymbolTable:
    """Build a symbol table from multiple files."""
    table = SymbolTable()
    pool = get_parser_pool()
    extractor = SymbolExtractor()
    
    for file_path in files:
        result = pool.parse_file(file_path)
        if result.success:
            symbols = extractor.extract(result)
            for symbol in symbols:
                table.add(symbol)
    
    return table