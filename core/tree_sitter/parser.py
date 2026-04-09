"""Tree-sitter parser pool and AST utilities.

Manages parser instances for different languages and provides
efficient parsing capabilities.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional
import structlog

logger = structlog.get_logger()

# Tree-sitter imports - will be lazy loaded
_tree_sitter = None
_languages: dict[str, Any] = {}


def _get_tree_sitter():
    """Lazy load tree-sitter module."""
    global _tree_sitter
    if _tree_sitter is None:
        try:
            import tree_sitter
            _tree_sitter = tree_sitter
        except ImportError:
            raise ImportError(
                "tree-sitter not installed. "
                "Install with: pip install tree-sitter"
            )
    return _tree_sitter


def _get_language(lang_name: str) -> Any:
    """Lazy load a tree-sitter language grammar."""
    if lang_name in _languages:
        return _languages[lang_name]
    
    ts = _get_tree_sitter()
    
    # Map language names to their packages
    lang_packages = {
        "python": "tree_sitter_python",
        "javascript": "tree_sitter_javascript", 
        "typescript": "tree_sitter_typescript",
        "go": "tree_sitter_go",
        "rust": "tree_sitter_rust",
        "java": "tree_sitter_java",
        "c": "tree_sitter_c",
        "cpp": "tree_sitter_cpp",
        "json": "tree_sitter_json",
        "yaml": "tree_sitter_yaml",
        "html": "tree_sitter_html",
        "css": "tree_sitter_css",
        "bash": "tree_sitter_bash",
        "markdown": "tree_sitter_markdown",
    }
    
    package_name = lang_packages.get(lang_name)
    if not package_name:
        raise ValueError(f"Unsupported language: {lang_name}")
    
    try:
        # Import the language module
        import importlib
        lang_module = importlib.import_module(package_name)
        
        # Get the language object
        if lang_name == "typescript":
            # TypeScript has both typescript and tsx
            lang = ts.Language(lang_module.language_typescript())
        else:
            lang = ts.Language(getattr(lang_module, f"language_{lang_name}")())
        
        _languages[lang_name] = lang
        return lang
    except ImportError as e:
        logger.warning(f"Language grammar not installed: {package_name}")
        raise ImportError(
            f"Language grammar '{package_name}' not installed. "
            f"Install with: pip install {package_name.replace('_', '-')}"
        ) from e


@dataclass
class ASTNode:
    """Represents a node in the AST."""
    
    type: str
    text: str
    start_byte: int
    end_byte: int
    start_point: tuple[int, int]  # (row, column)
    end_point: tuple[int, int]
    children: list[ASTNode] = field(default_factory=list)
    parent: Optional[ASTNode] = None
    field_name: Optional[str] = None  # Name in parent's field
    
    def to_dict(self) -> dict:
        """Convert to dictionary for serialization."""
        return {
            "type": self.type,
            "text": self.text[:100] + "..." if len(self.text) > 100 else self.text,
            "start_byte": self.start_byte,
            "end_byte": self.end_byte,
            "start_point": self.start_point,
            "end_point": self.end_point,
            "children": [c.to_dict() for c in self.children],
        }
    
    def find_all(self, node_type: str) -> list[ASTNode]:
        """Find all descendants of a given type."""
        results = []
        for child in self.children:
            if child.type == node_type:
                results.append(child)
            results.extend(child.find_all(node_type))
        return results
    
    def find_first(self, node_type: str) -> Optional[ASTNode]:
        """Find first descendant of a given type."""
        for child in self.children:
            if child.type == node_type:
                return child
            result = child.find_first(node_type)
            if result:
                return result
        return None
    
    def get_text_range(self, source: str) -> str:
        """Get the original source text for this node."""
        return source[self.start_byte:self.end_byte]


@dataclass
class ParseResult:
    """Result of parsing a source file."""
    
    file_path: str
    language: str
    root_node: Optional[ASTNode]
    source: str
    error: Optional[str] = None
    parse_time_ms: float = 0
    cache_key: Optional[str] = None
    
    @property
    def success(self) -> bool:
        return self.root_node is not None and self.error is None


class ParserPool:
    """Manages parser instances for different languages.
    
    Parsers are expensive to create, so we pool them for reuse.
    Each parser is configured with its language grammar.
    """
    
    def __init__(self):
        self._parsers: dict[str, Any] = {}
        self._cache: dict[str, ParseResult] = {}
        self._cache_enabled = True
        self._max_cache_size = 1000
    
    def get_parser(self, language: str) -> Any:
        """Get or create a parser for the given language."""
        if language in self._parsers:
            return self._parsers[language]
        
        ts = _get_tree_sitter()
        lang = _get_language(language)
        
        parser = ts.Parser(lang)
        self._parsers[language] = parser
        return parser
    
    def parse_file(self, file_path: str | Path) -> ParseResult:
        """Parse a source file."""
        file_path = Path(file_path)
        
        if not file_path.exists():
            return ParseResult(
                file_path=str(file_path),
                language="unknown",
                root_node=None,
                source="",
                error=f"File not found: {file_path}",
            )
        
        # Detect language from extension
        from .languages import get_language_config
        lang_config = get_language_config(file_path.suffix)
        if not lang_config:
            return ParseResult(
                file_path=str(file_path),
                language="unknown",
                root_node=None,
                source="",
                error=f"Unsupported file type: {file_path.suffix}",
            )
        
        # Read source
        try:
            source = file_path.read_text(encoding="utf-8")
        except Exception as e:
            return ParseResult(
                file_path=str(file_path),
                language=lang_config.name,
                root_node=None,
                source="",
                error=f"Failed to read file: {e}",
            )
        
        return self.parse_source(str(file_path), source, lang_config.name)
    
    def parse_source(
        self, 
        file_path: str, 
        source: str, 
        language: str,
    ) -> ParseResult:
        """Parse source code string."""
        import time
        
        # Check cache
        cache_key = self._make_cache_key(file_path, source, language)
        if self._cache_enabled and cache_key in self._cache:
            return self._cache[cache_key]
        
        start_time = time.perf_counter()
        
        try:
            parser = self.get_parser(language)
            tree = parser.parse(source.encode("utf-8"))
            
            # Convert to our ASTNode format
            root = self._convert_node(tree.root_node, source)
            
            parse_time = (time.perf_counter() - start_time) * 1000
            
            result = ParseResult(
                file_path=file_path,
                language=language,
                root_node=root,
                source=source,
                parse_time_ms=parse_time,
                cache_key=cache_key,
            )
            
            # Cache result
            if self._cache_enabled:
                self._cache[cache_key] = result
                self._prune_cache()
            
            return result
            
        except Exception as e:
            return ParseResult(
                file_path=file_path,
                language=language,
                root_node=None,
                source=source,
                error=f"Parse error: {e}",
            )
    
    def _convert_node(self, ts_node: Any, source: str) -> ASTNode:
        """Convert tree-sitter node to our ASTNode format."""
        text = source[ts_node.start_byte:ts_node.end_byte]
        
        children = []
        for i in range(ts_node.child_count):
            child = ts_node.child(i)
            field_name = ts_node.field_name_for_child(i)
            converted = self._convert_node(child, source)
            converted.field_name = field_name
            children.append(converted)
        
        return ASTNode(
            type=ts_node.type,
            text=text,
            start_byte=ts_node.start_byte,
            end_byte=ts_node.end_byte,
            start_point=(ts_node.start_point.row, ts_node.start_point.column),
            end_point=(ts_node.end_point.row, ts_node.end_point.column),
            children=children,
        )
    
    def _make_cache_key(self, file_path: str, source: str, language: str) -> str:
        """Create a cache key for a parse result."""
        content_hash = hashlib.md5(source.encode()).hexdigest()[:16]
        return f"{file_path}:{language}:{content_hash}"
    
    def _prune_cache(self):
        """Remove old entries if cache is too large."""
        if len(self._cache) > self._max_cache_size:
            # Remove oldest half
            keys = list(self._cache.keys())
            for key in keys[:len(keys) // 2]:
                del self._cache[key]
    
    def clear_cache(self):
        """Clear the parse cache."""
        self._cache.clear()
    
    def invalidate(self, file_path: str):
        """Invalidate cached results for a file."""
        keys_to_remove = [
            k for k in self._cache 
            if k.startswith(file_path)
        ]
        for key in keys_to_remove:
            del self._cache[key]


# Global parser pool instance
_parser_pool: Optional[ParserPool] = None


def get_parser_pool() -> ParserPool:
    """Get the global parser pool instance."""
    global _parser_pool
    if _parser_pool is None:
        _parser_pool = ParserPool()
    return _parser_pool