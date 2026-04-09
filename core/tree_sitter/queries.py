"""Tree-sitter query engine.

Provides high-level query capabilities for AST analysis.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional
import structlog

from .parser import ASTNode, ParseResult, get_parser_pool
from .languages import get_language_by_name

logger = structlog.get_logger()


@dataclass
class QueryResult:
    """Result of a tree-sitter query."""
    
    pattern: str
    captures: dict[str, list[ASTNode]]
    file_path: str
    
    def get(self, name: str) -> list[ASTNode]:
        """Get captures by name."""
        return self.captures.get(name, [])
    
    def first(self, name: str) -> Optional[ASTNode]:
        """Get first capture by name."""
        captures = self.captures.get(name, [])
        return captures[0] if captures else None
    
    def all_nodes(self) -> list[ASTNode]:
        """Get all captured nodes."""
        result = []
        for nodes in self.captures.values():
            result.extend(nodes)
        return result


class QueryEngine:
    """Execute tree-sitter queries on parsed code."""
    
    def __init__(self):
        self._parser_pool = get_parser_pool()
        self._query_cache: dict[str, Any] = {}
    
    def query(
        self,
        parse_result: ParseResult,
        query_string: str,
    ) -> QueryResult:
        """Execute a tree-sitter query on a parse result.
        
        Args:
            parse_result: Parsed source code
            query_string: Tree-sitter query pattern
            
        Returns:
            QueryResult with captured nodes
        """
        if not parse_result.success:
            return QueryResult(
                pattern=query_string,
                captures={},
                file_path=parse_result.file_path,
            )
        
        try:
            # Get the tree-sitter language
            ts = self._get_tree_sitter()
            lang = self._get_language(parse_result.language)
            
            # Compile query
            query = lang.query(query_string)
            
            # Parse again to get raw tree-sitter nodes
            parser = self._parser_pool.get_parser(parse_result.language)
            tree = parser.parse(parse_result.source.encode("utf-8"))
            
            # Execute query
            captures = query.captures(tree.root_node)
            
            # Convert captures to our format
            result_captures: dict[str, list[ASTNode]] = {}
            for node, capture_name in captures:
                if capture_name not in result_captures:
                    result_captures[capture_name] = []
                
                # Convert to our ASTNode
                ast_node = self._convert_node(node, parse_result.source)
                result_captures[capture_name].append(ast_node)
            
            return QueryResult(
                pattern=query_string,
                captures=result_captures,
                file_path=parse_result.file_path,
            )
            
        except Exception as e:
            logger.error(f"Query error: {e}")
            return QueryResult(
                pattern=query_string,
                captures={},
                file_path=parse_result.file_path,
            )
    
    def query_functions(self, parse_result: ParseResult) -> QueryResult:
        """Query for function definitions."""
        lang_config = get_language_by_name(parse_result.language)
        if not lang_config or not lang_config.function_query:
            return QueryResult(
                pattern="",
                captures={},
                file_path=parse_result.file_path,
            )
        
        return self.query(parse_result, lang_config.function_query)
    
    def query_classes(self, parse_result: ParseResult) -> QueryResult:
        """Query for class/struct definitions."""
        lang_config = get_language_by_name(parse_result.language)
        if not lang_config or not lang_config.class_query:
            return QueryResult(
                pattern="",
                captures={},
                file_path=parse_result.file_path,
            )
        
        return self.query(parse_result, lang_config.class_query)
    
    def query_imports(self, parse_result: ParseResult) -> QueryResult:
        """Query for import statements."""
        lang_config = get_language_by_name(parse_result.language)
        if not lang_config or not lang_config.import_query:
            return QueryResult(
                pattern="",
                captures={},
                file_path=parse_result.file_path,
            )
        
        return self.query(parse_result, lang_config.import_query)
    
    def query_variables(self, parse_result: ParseResult) -> QueryResult:
        """Query for variable declarations."""
        lang_config = get_language_by_name(parse_result.language)
        if not lang_config or not lang_config.variable_query:
            return QueryResult(
                pattern="",
                captures={},
                file_path=parse_result.file_path,
            )
        
        return self.query(parse_result, lang_config.variable_query)
    
    def query_calls(self, parse_result: ParseResult) -> QueryResult:
        """Query for function calls."""
        lang_config = get_language_by_name(parse_result.language)
        if not lang_config or not lang_config.call_query:
            return QueryResult(
                pattern="",
                captures={},
                file_path=parse_result.file_path,
            )
        
        return self.query(parse_result, lang_config.call_query)
    
    def find_symbol_at_position(
        self,
        parse_result: ParseResult,
        line: int,
        column: int,
    ) -> Optional[ASTNode]:
        """Find the AST node at a specific position.
        
        Args:
            parse_result: Parsed source code
            line: 0-based line number
            column: 0-based column number
            
        Returns:
            ASTNode at position, or None
        """
        if not parse_result.success or not parse_result.root_node:
            return None
        
        return self._find_at_position(
            parse_result.root_node,
            line,
            column,
        )
    
    def _find_at_position(
        self,
        node: ASTNode,
        line: int,
        column: int,
    ) -> Optional[ASTNode]:
        """Recursively find node at position."""
        # Check if position is within this node
        start_line, start_col = node.start_point
        end_line, end_col = node.end_point
        
        if line < start_line or line > end_line:
            return None
        
        if line == start_line and column < start_col:
            return None
        
        if line == end_line and column > end_col:
            return None
        
        # Check children
        for child in node.children:
            result = self._find_at_position(child, line, column)
            if result:
                return result
        
        # Position is in this node but no child contains it
        return node
    
    def _convert_node(self, ts_node: Any, source: str) -> ASTNode:
        """Convert tree-sitter node to our ASTNode format."""
        text = source[ts_node.start_byte:ts_node.end_byte]
        
        children = []
        for i in range(ts_node.child_count):
            child = ts_node.child(i)
            children.append(self._convert_node(child, source))
        
        return ASTNode(
            type=ts_node.type,
            text=text,
            start_byte=ts_node.start_byte,
            end_byte=ts_node.end_byte,
            start_point=(ts_node.start_point.row, ts_node.start_point.column),
            end_point=(ts_node.end_point.row, ts_node.end_point.column),
            children=children,
        )
    
    def _get_tree_sitter(self):
        """Get tree-sitter module."""
        import tree_sitter
        return tree_sitter
    
    def _get_language(self, lang_name: str) -> Any:
        """Get tree-sitter language."""
        from .parser import _get_language
        return _get_language(lang_name)


# Global query engine instance
_query_engine: Optional[QueryEngine] = None


def get_query_engine() -> QueryEngine:
    """Get the global query engine instance."""
    global _query_engine
    if _query_engine is None:
        _query_engine = QueryEngine()
    return _query_engine