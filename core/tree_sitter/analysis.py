"""Code analysis utilities.

Provides import resolution, reference finding, and code metrics.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
import structlog

from .parser import ASTNode, ParseResult, get_parser_pool
from .queries import QueryEngine, get_query_engine
from .symbols import Symbol, SymbolTable, SymbolKind

logger = structlog.get_logger()


@dataclass
class ImportInfo:
    """Information about an import statement."""
    
    module_name: str
    imported_names: list[str]
    file_path: str
    line: int
    is_relative: bool = False
    resolved_path: Optional[str] = None


@dataclass
class Reference:
    """A reference to a symbol."""
    
    symbol_name: str
    file_path: str
    line: int
    column: int
    kind: str  # "definition", "reference", "call"
    context: Optional[str] = None


class ImportResolver:
    """Resolve imports to file paths."""
    
    def __init__(self, workspace_root: str | Path):
        self.workspace_root = Path(workspace_root)
        self._parser_pool = get_parser_pool()
        self._query_engine = get_query_engine()
    
    def resolve_imports(self, parse_result: ParseResult) -> list[ImportInfo]:
        """Extract and resolve imports from a parsed file."""
        if not parse_result.success:
            return []
        
        imports = []
        result = self._query_engine.query_imports(parse_result)
        
        for node in result.all_nodes():
            info = self._parse_import_node(node, parse_result)
            if info:
                info.resolved_path = self._resolve_module(info.module_name, parse_result.file_path)
                imports.append(info)
        
        return imports
    
    def _parse_import_node(self, node: ASTNode, parse_result: ParseResult) -> Optional[ImportInfo]:
        """Parse an import statement node."""
        text = node.text
        
        # Python: import X or from X import Y
        if parse_result.language == "python":
            return self._parse_python_import(node, text, parse_result)
        
        # JavaScript/TypeScript: import X from 'Y'
        elif parse_result.language in ("javascript", "typescript"):
            return self._parse_js_import(node, text, parse_result)
        
        # Go: import "X"
        elif parse_result.language == "go":
            return self._parse_go_import(node, text, parse_result)
        
        return None
    
    def _parse_python_import(self, node: ASTNode, text: str, parse_result: ParseResult) -> Optional[ImportInfo]:
        """Parse Python import statement."""
        if text.startswith("from "):
            # from X import Y
            parts = text.split(" import ")
            if len(parts) == 2:
                module = parts[0][5:].strip()
                names = [n.strip() for n in parts[1].split(",")]
                return ImportInfo(
                    module_name=module,
                    imported_names=names,
                    file_path=parse_result.file_path,
                    line=node.start_point[0],
                    is_relative=module.startswith("."),
                )
        elif text.startswith("import "):
            # import X
            module = text[7:].strip()
            return ImportInfo(
                module_name=module,
                imported_names=[module.split(".")[-1]],
                file_path=parse_result.file_path,
                line=node.start_point[0],
            )
        
        return None
    
    def _parse_js_import(self, node: ASTNode, text: str, parse_result: ParseResult) -> Optional[ImportInfo]:
        """Parse JavaScript/TypeScript import statement."""
        import re
        
        # import X from 'Y'
        # import { X, Y } from 'Z'
        # import * as X from 'Y'
        
        match = re.search(r"from\s+['\"]([^'\"]+)['\"]", text)
        if match:
            module = match.group(1)
            
            # Extract imported names
            names = []
            if "import {" in text:
                # import { X, Y } from 'Z'
                brace_match = re.search(r"import\s+\{([^}]+)\}", text)
                if brace_match:
                    names = [n.strip() for n in brace_match.group(1).split(",")]
            elif "import * as" in text:
                # import * as X from 'Y'
                as_match = re.search(r"import\s+\*\s+as\s+(\w+)", text)
                if as_match:
                    names = [as_match.group(1)]
            else:
                # import X from 'Y'
                default_match = re.search(r"import\s+(\w+)\s+from", text)
                if default_match:
                    names = [default_match.group(1)]
            
            return ImportInfo(
                module_name=module,
                imported_names=names,
                file_path=parse_result.file_path,
                line=node.start_point[0],
                is_relative=module.startswith("."),
            )
        
        return None
    
    def _parse_go_import(self, node: ASTNode, text: str, parse_result: ParseResult) -> Optional[ImportInfo]:
        """Parse Go import statement."""
        import re
        
        # import "X"
        # import alias "X"
        match = re.search(r'import\s+(?:\w+\s+)?["\']([^"\']+)["\']', text)
        if match:
            module = match.group(1)
            return ImportInfo(
                module_name=module,
                imported_names=[module.split("/")[-1]],
                file_path=parse_result.file_path,
                line=node.start_point[0],
            )
        
        return None
    
    def _resolve_module(self, module_name: str, from_file: str) -> Optional[str]:
        """Resolve a module name to a file path."""
        # Handle relative imports
        if module_name.startswith("."):
            from_dir = Path(from_file).parent
            parts = module_name.split(".")
            
            # Count leading dots
            up_levels = 0
            for part in parts:
                if part == "":
                    up_levels += 1
                else:
                    break
            
            # Navigate up
            target_dir = from_dir
            for _ in range(up_levels - 1):
                target_dir = target_dir.parent
            
            # Get the module path
            module_parts = [p for p in parts if p]
            if module_parts:
                target_path = target_dir / "/".join(module_parts)
            else:
                target_path = target_dir
            
            # Check for file or package
            for ext in [".py", ".ts", ".js", ".tsx", ".jsx"]:
                file_path = target_path.with_suffix(ext)
                if file_path.exists():
                    return str(file_path)
            
            # Check for package directory
            if target_path.is_dir():
                return str(target_path)
            
            return None
        
        # Absolute import - search in workspace
        module_path = module_name.replace(".", "/").replace("/", "/")
        
        # Check common locations
        search_paths = [
            self.workspace_root / "src" / module_path,
            self.workspace_root / "lib" / module_path,
            self.workspace_root / module_path,
        ]
        
        for search_path in search_paths:
            for ext in [".py", ".ts", ".js", ".tsx", ".jsx"]:
                file_path = search_path.with_suffix(ext)
                if file_path.exists():
                    return str(file_path)
            
            if search_path.is_dir():
                return str(search_path)
        
        return None


class ReferenceFinder:
    """Find references to symbols across files."""
    
    def __init__(self):
        self._parser_pool = get_parser_pool()
        self._query_engine = get_query_engine()
    
    def find_references(
        self,
        symbol_name: str,
        files: list[str | Path],
        symbol_table: Optional[SymbolTable] = None,
    ) -> list[Reference]:
        """Find all references to a symbol in the given files."""
        references = []
        
        for file_path in files:
            file_refs = self._find_in_file(symbol_name, str(file_path))
            references.extend(file_refs)
        
        return references
    
    def _find_in_file(self, symbol_name: str, file_path: str) -> list[Reference]:
        """Find references to a symbol in a single file."""
        result = self._parser_pool.parse_file(file_path)
        if not result.success or not result.root_node:
            return []
        
        references = []
        source_lines = result.source.split("\n")
        
        # Find all identifier nodes matching the symbol name
        self._find_identifiers(
            result.root_node,
            symbol_name,
            file_path,
            source_lines,
            references,
        )
        
        return references
    
    def _find_identifiers(
        self,
        node: ASTNode,
        symbol_name: str,
        file_path: str,
        source_lines: list[str],
        references: list[Reference],
    ):
        """Recursively find identifier nodes matching the symbol name."""
        # Check if this node is an identifier matching our symbol
        if node.type in ("identifier", "type_identifier", "property_identifier"):
            if node.text == symbol_name:
                # Determine if this is a definition or reference
                kind = self._determine_reference_kind(node)
                
                references.append(Reference(
                    symbol_name=symbol_name,
                    file_path=file_path,
                    line=node.start_point[0],
                    column=node.start_point[1],
                    kind=kind,
                    context=source_lines[node.start_point[0]] if node.start_point[0] < len(source_lines) else None,
                ))
        
        # Recurse into children
        for child in node.children:
            self._find_identifiers(child, symbol_name, file_path, source_lines, references)
    
    def _determine_reference_kind(self, node: ASTNode) -> str:
        """Determine if this is a definition, reference, or call."""
        parent = node.parent
        
        if parent:
            # Check for function/class definition
            if parent.type in ("function_definition", "class_definition", "function_declaration", "class_declaration"):
                return "definition"
            
            # Check for variable assignment
            if parent.type in ("assignment", "variable_declarator", "let_declaration"):
                # Check if this is the left side (definition) or right side (reference)
                if node.field_name in ("left", "name"):
                    return "definition"
            
            # Check for function call
            if parent.type in ("call", "call_expression"):
                return "call"
        
        return "reference"


@dataclass
class CodeMetrics:
    """Code metrics for a file or function."""
    
    file_path: str
    lines_of_code: int = 0
    blank_lines: int = 0
    comment_lines: int = 0
    function_count: int = 0
    class_count: int = 0
    import_count: int = 0
    cyclomatic_complexity: int = 1
    max_nesting_depth: int = 0
    average_function_length: float = 0.0
    
    def to_dict(self) -> dict:
        return {
            "file_path": self.file_path,
            "lines_of_code": self.lines_of_code,
            "blank_lines": self.blank_lines,
            "comment_lines": self.comment_lines,
            "function_count": self.function_count,
            "class_count": self.class_count,
            "import_count": self.import_count,
            "cyclomatic_complexity": self.cyclomatic_complexity,
            "max_nesting_depth": self.max_nesting_depth,
            "average_function_length": self.average_function_length,
        }


class MetricsCalculator:
    """Calculate code metrics."""
    
    def __init__(self):
        self._parser_pool = get_parser_pool()
        self._query_engine = get_query_engine()
    
    def calculate(self, parse_result: ParseResult) -> CodeMetrics:
        """Calculate metrics for a parsed file."""
        if not parse_result.success:
            return CodeMetrics(file_path=parse_result.file_path)
        
        metrics = CodeMetrics(file_path=parse_result.file_path)
        
        # Count lines
        lines = parse_result.source.split("\n")
        metrics.lines_of_code = len(lines)
        
        for line in lines:
            stripped = line.strip()
            if not stripped:
                metrics.blank_lines += 1
            elif stripped.startswith("#") or stripped.startswith("//") or stripped.startswith("/*"):
                metrics.comment_lines += 1
        
        # Count symbols
        functions = self._query_engine.query_functions(parse_result)
        classes = self._query_engine.query_classes(parse_result)
        imports = self._query_engine.query_imports(parse_result)
        
        metrics.function_count = len(functions.get("function", [])) + len(functions.get("method", []))
        metrics.class_count = len(classes.get("class", [])) + len(classes.get("struct", []))
        metrics.import_count = len(imports.all_nodes())
        
        # Calculate complexity
        if parse_result.root_node:
            metrics.cyclomatic_complexity = self._calculate_complexity(parse_result.root_node)
            metrics.max_nesting_depth = self._calculate_nesting_depth(parse_result.root_node)
        
        return metrics
    
    def _calculate_complexity(self, node: ASTNode) -> int:
        """Calculate cyclomatic complexity."""
        complexity = 1
        
        # Decision points that increase complexity
        decision_types = {
            "if_statement", "elif_clause", "else_clause",
            "for_statement", "while_statement", "do_statement",
            "switch_statement", "case_statement",
            "try_statement", "except_clause", "catch_clause",
            "conditional_expression", "ternary_expression",
            "and_expression", "or_expression",  # Python: and, or
            "boolean_operator",  # JS: &&, ||
        }
        
        if node.type in decision_types:
            complexity += 1
        
        # Recurse into children
        for child in node.children:
            complexity += self._calculate_complexity(child)
        
        return complexity
    
    def _calculate_nesting_depth(self, node: ASTNode, current_depth: int = 0) -> int:
        """Calculate maximum nesting depth."""
        max_depth = current_depth
        
        # Types that increase nesting
        nesting_types = {
            "if_statement", "for_statement", "while_statement",
            "function_definition", "function_declaration",
            "class_definition", "class_declaration",
            "try_statement", "with_statement",
            "block", "compound_statement",
        }
        
        if node.type in nesting_types:
            current_depth += 1
            max_depth = current_depth
        
        for child in node.children:
            child_depth = self._calculate_nesting_depth(child, current_depth)
            max_depth = max(max_depth, child_depth)
        
        return max_depth