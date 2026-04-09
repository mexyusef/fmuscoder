"""Language configurations for tree-sitter.

Defines language-specific settings, file extensions, and query patterns.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class LanguageConfig:
    """Configuration for a programming language."""
    
    name: str
    extensions: list[str]
    display_name: str
    comment_styles: list[str] = field(default_factory=list)
    string_delimiters: list[str] = field(default_factory=list)
    # Tree-sitter query patterns
    function_query: Optional[str] = None
    class_query: Optional[str] = None
    import_query: Optional[str] = None
    variable_query: Optional[str] = None
    call_query: Optional[str] = None
    
    def matches_extension(self, ext: str) -> bool:
        """Check if this language matches a file extension."""
        return ext.lower() in [e.lower() for e in self.extensions]


# Language configurations with tree-sitter queries
LANGUAGE_CONFIGS: dict[str, LanguageConfig] = {
    "python": LanguageConfig(
        name="python",
        extensions=[".py", ".pyi", ".pyw"],
        display_name="Python",
        comment_styles=["#"],
        string_delimiters=['"', "'", '"""', "'''"],
        function_query="""
            (function_definition
                name: (identifier) @name
                parameters: (parameters) @params
                return_type: (type)? @return_type
            ) @function
        """,
        class_query="""
            (class_definition
                name: (identifier) @name
                body: (block) @body
            ) @class
        """,
        import_query="""
            (import_statement
                name: (dotted_name) @module
            ) @import
            (import_from_statement
                module_name: (dotted_name) @module
                name: (dotted_name) @name
            ) @import_from
        """,
        variable_query="""
            (assignment
                left: (identifier) @name
            ) @assignment
        """,
        call_query="""
            (call
                function: (identifier) @name
            ) @call
            (call
                function: (attribute
                    attribute: (identifier) @name
                )
            ) @method_call
        """,
    ),
    
    "javascript": LanguageConfig(
        name="javascript",
        extensions=[".js", ".jsx", ".mjs", ".cjs"],
        display_name="JavaScript",
        comment_styles=["//", "/* */"],
        string_delimiters=['"', "'", "`"],
        function_query="""
            (function_declaration
                name: (identifier) @name
                parameters: (formal_parameters) @params
            ) @function
            (variable_declarator
                name: (identifier) @name
                value: (arrow_function)
            ) @arrow_function
            (method_definition
                name: (property_identifier) @name
            ) @method
        """,
        class_query="""
            (class_declaration
                name: (identifier) @name
            ) @class
        """,
        import_query="""
            (import_statement
                source: (string) @source
            ) @import
            (export_statement
                source: (string) @source
            ) @export
        """,
        variable_query="""
            (variable_declarator
                name: (identifier) @name
            ) @variable
        """,
        call_query="""
            (call_expression
                function: (identifier) @name
            ) @call
        """,
    ),
    
    "typescript": LanguageConfig(
        name="typescript",
        extensions=[".ts", ".tsx", ".mts", ".cts"],
        display_name="TypeScript",
        comment_styles=["//", "/* */"],
        string_delimiters=['"', "'", "`"],
        function_query="""
            (function_declaration
                name: (identifier) @name
                parameters: (formal_parameters) @params
                return_type: (type_annotation)? @return_type
            ) @function
            (variable_declarator
                name: (identifier) @name
                value: (arrow_function)
            ) @arrow_function
            (method_definition
                name: (property_identifier) @name
            ) @method
        """,
        class_query="""
            (class_declaration
                name: (type_identifier) @name
            ) @class
            (interface_declaration
                name: (type_identifier) @name
            ) @interface
        """,
        import_query="""
            (import_statement
                source: (string) @source
            ) @import
            (export_statement
                source: (string) @source
            ) @export
        """,
        variable_query="""
            (variable_declarator
                name: (identifier) @name
            ) @variable
        """,
        call_query="""
            (call_expression
                function: (identifier) @name
            ) @call
        """,
    ),
    
    "go": LanguageConfig(
        name="go",
        extensions=[".go"],
        display_name="Go",
        comment_styles=["//", "/* */"],
        string_delimiters=['"', "'", "`"],
        function_query="""
            (function_declaration
                name: (field_identifier) @name
                parameters: (parameter_list) @params
                result: (type_identifier)? @return_type
            ) @function
            (method_declaration
                name: (field_identifier) @name
            ) @method
        """,
        class_query="""
            (type_declaration
                (type_spec
                    name: (type_identifier) @name
                    type: (struct_type)
                )
            ) @struct
            (type_declaration
                (type_spec
                    name: (type_identifier) @name
                    type: (interface_type)
                )
            ) @interface
        """,
        import_query="""
            (import_declaration
                (import_spec
                    path: (interpreted_string_literal) @path
                )
            ) @import
        """,
        variable_query="""
            (var_declaration
                (var_spec
                    name: (identifier) @name
                )
            ) @variable
        """,
        call_query="""
            (call_expression
                function: (identifier) @name
            ) @call
        """,
    ),
    
    "rust": LanguageConfig(
        name="rust",
        extensions=[".rs"],
        display_name="Rust",
        comment_styles=["//", "/* */", "///", "//!"],
        string_delimiters=['"', "'"],
        function_query="""
            (function_item
                name: (identifier) @name
                parameters: (parameters) @params
                return_type: (type_identifier)? @return_type
            ) @function
        """,
        class_query="""
            (struct_item
                name: (type_identifier) @name
            ) @struct
            (enum_item
                name: (type_identifier) @name
            ) @enum
            (trait_item
                name: (type_identifier) @name
            ) @trait
        """,
        import_query="""
            (use_declaration
                argument: (scoped_identifier) @path
            ) @use
        """,
        variable_query="""
            (let_declaration
                name: (identifier) @name
            ) @let
        """,
        call_query="""
            (call_expression
                function: (identifier) @name
            ) @call
        """,
    ),
    
    "java": LanguageConfig(
        name="java",
        extensions=[".java"],
        display_name="Java",
        comment_styles=["//", "/* */", "/** */"],
        string_delimiters=['"'],
        function_query="""
            (method_declaration
                name: (identifier) @name
                parameters: (formal_parameters) @params
                type: (type_identifier)? @return_type
            ) @method
        """,
        class_query="""
            (class_declaration
                name: (identifier) @name
            ) @class
            (interface_declaration
                name: (identifier) @name
            ) @interface
        """,
        import_query="""
            (import_declaration
                (scoped_identifier) @path
            ) @import
        """,
        variable_query="""
            (variable_declarator
                name: (identifier) @name
            ) @variable
        """,
        call_query="""
            (method_invocation
                name: (identifier) @name
            ) @call
        """,
    ),
    
    "c": LanguageConfig(
        name="c",
        extensions=[".c", ".h"],
        display_name="C",
        comment_styles=["//", "/* */"],
        string_delimiters=['"', "'"],
        function_query="""
            (function_definition
                declarator: (function_declarator
                    declarator: (identifier) @name
                    parameters: (parameter_list) @params
                )
            ) @function
        """,
        class_query="""
            (struct_specifier
                name: (type_identifier) @name
            ) @struct
        """,
        import_query="""
            (preproc_include
                path: (string_literal) @path
            ) @include
        """,
        variable_query="""
            (declaration
                declarator: (identifier) @name
            ) @variable
        """,
        call_query="""
            (call_expression
                function: (identifier) @name
            ) @call
        """,
    ),
    
    "cpp": LanguageConfig(
        name="cpp",
        extensions=[".cpp", ".cc", ".cxx", ".hpp", ".hh", ".hxx"],
        display_name="C++",
        comment_styles=["//", "/* */"],
        string_delimiters=['"', "'"],
        function_query="""
            (function_definition
                declarator: (function_declarator
                    declarator: (identifier) @name
                )
            ) @function
        """,
        class_query="""
            (class_specifier
                name: (type_identifier) @name
            ) @class
        """,
        import_query="""
            (preproc_include
                path: (string_literal) @path
            ) @include
        """,
        variable_query="""
            (declaration
                declarator: (identifier) @name
            ) @variable
        """,
        call_query="""
            (call_expression
                function: (identifier) @name
            ) @call
        """,
    ),
    
    "json": LanguageConfig(
        name="json",
        extensions=[".json", ".jsonc"],
        display_name="JSON",
        comment_styles=[],
        string_delimiters=['"'],
    ),
    
    "yaml": LanguageConfig(
        name="yaml",
        extensions=[".yaml", ".yml"],
        display_name="YAML",
        comment_styles=["#"],
        string_delimiters=['"', "'"],
    ),
    
    "html": LanguageConfig(
        name="html",
        extensions=[".html", ".htm"],
        display_name="HTML",
        comment_styles=["<!-- -->"],
        string_delimiters=['"', "'"],
    ),
    
    "css": LanguageConfig(
        name="css",
        extensions=[".css", ".scss", ".sass", ".less"],
        display_name="CSS",
        comment_styles=["/* */"],
        string_delimiters=['"', "'"],
    ),
    
    "bash": LanguageConfig(
        name="bash",
        extensions=[".sh", ".bash", ".zsh"],
        display_name="Bash",
        comment_styles=["#"],
        string_delimiters=['"', "'", "`"],
        function_query="""
            (function_definition
                name: (word) @name
            ) @function
        """,
    ),
    
    "markdown": LanguageConfig(
        name="markdown",
        extensions=[".md", ".markdown"],
        display_name="Markdown",
        comment_styles=["<!-- -->"],
        string_delimiters=[],
    ),
}

# Extension to language mapping
_EXTENSION_MAP: dict[str, str] = {}
for lang_name, config in LANGUAGE_CONFIGS.items():
    for ext in config.extensions:
        _EXTENSION_MAP[ext.lower()] = lang_name


def get_language_config(extension: str) -> Optional[LanguageConfig]:
    """Get language configuration for a file extension."""
    lang_name = _EXTENSION_MAP.get(extension.lower())
    if lang_name:
        return LANGUAGE_CONFIGS[lang_name]
    return None


def get_language_by_name(name: str) -> Optional[LanguageConfig]:
    """Get language configuration by name."""
    return LANGUAGE_CONFIGS.get(name.lower())


def detect_language(file_path: str) -> Optional[str]:
    """Detect language from file path."""
    from pathlib import Path
    ext = Path(file_path).suffix
    config = get_language_config(ext)
    return config.name if config else None


# List of supported languages
SUPPORTED_LANGUAGES = list(LANGUAGE_CONFIGS.keys())