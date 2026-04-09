"""Tree-sitter based code analysis foundation.

Provides parsing, AST manipulation, and symbol extraction
for multiple programming languages.
"""

from .parser import ParserPool, ParseResult, get_parser_pool
from .languages import LanguageConfig, get_language_config, SUPPORTED_LANGUAGES
from .symbols import Symbol, SymbolTable, SymbolExtractor, SymbolKind
from .queries import QueryEngine, QueryResult, get_query_engine
from .analysis import ImportResolver, ImportInfo, ReferenceFinder, Reference, MetricsCalculator, CodeMetrics
from .visualization import MermaidGenerator, generate_ascii_tree, generate_metrics_table

__all__ = [
    "ParserPool",
    "ParseResult", 
    "get_parser_pool",
    "LanguageConfig",
    "get_language_config",
    "SUPPORTED_LANGUAGES",
    "Symbol",
    "SymbolTable",
    "SymbolExtractor",
    "SymbolKind",
    "QueryEngine",
    "QueryResult",
    "get_query_engine",
    "ImportResolver",
    "ImportInfo",
    "ReferenceFinder",
    "Reference",
    "MetricsCalculator",
    "CodeMetrics",
    "MermaidGenerator",
    "generate_ascii_tree",
    "generate_metrics_table",
]
