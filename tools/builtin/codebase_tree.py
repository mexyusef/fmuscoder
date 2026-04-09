"""Codebase tree generator tool for FmusCoder.

Generates a text file representation of the codebase as a tree with files,
classes, functions, methods, and variables.
"""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import Field

from fmuscoder.tools.base import Tool, ToolContext, ToolParameters, ToolResult


SKIP_DIRS = {
    ".git",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".venv",
    "venv",
    "env",
    ".env",
    "dist",
    "build",
    ".next",
    ".nuxt",
    "coverage",
    ".nyc_output",
    "vendor",
    "target",
    "bin",
    "obj",
    ".idea",
    ".vscode",
    ".DS_Store",
    "Thumbs.db",
    ".svn",
    ".hg",
    "build",
    "out",
    ".cache",
}

SKIP_EXTENSIONS = {
    ".exe",
    ".dll",
    ".so",
    ".dylib",
    ".o",
    ".obj",
    ".a",
    ".lib",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".bmp",
    ".ico",
    ".svg",
    ".pdf",
    ".zip",
    ".tar",
    ".gz",
    ".rar",
    ".7z",
    ".mp3",
    ".mp4",
    ".wav",
    ".avi",
    ".mov",
    ".woff",
    ".woff2",
    ".ttf",
    ".eot",
    ".min.css",
    ".min.js",
    ".pyc",
    ".pyo",
    ".pyd",
}

CODE_EXTENSIONS = {
    ".js",
    ".ts",
    ".jsx",
    ".tsx",
    ".py",
    ".java",
    ".go",
    ".rs",
    ".c",
    ".cpp",
    ".h",
    ".hpp",
    ".cs",
    ".rb",
    ".php",
    ".swift",
    ".kt",
    ".scala",
    ".vue",
    ".svelte",
    ".mjs",
    ".cjs",
}

LANG_MAP = {
    "js": "javascript",
    "jsx": "javascript",
    "ts": "typescript",
    "tsx": "typescript",
    "py": "python",
    "rb": "ruby",
    "java": "java",
    "go": "go",
    "rs": "rust",
    "c": "c",
    "cpp": "cpp",
    "h": "c",
    "hpp": "cpp",
    "cs": "csharp",
    "php": "php",
    "swift": "swift",
    "kt": "kotlin",
    "scala": "scala",
    "vue": "vue",
    "svelte": "svelte",
    "mjs": "javascript",
    "cjs": "javascript",
}


def should_skip_dir(dirname: str) -> bool:
    return dirname in SKIP_DIRS or dirname.startswith(".")


def should_skip_file(filename: str) -> bool:
    ext = Path(filename).suffix.lower()
    return ext in SKIP_EXTENSIONS


def get_code_language(filename: str) -> str | None:
    ext = Path(filename).suffix.lower()[1:]
    return LANG_MAP.get(ext)


def extract_symbols(file_path: str) -> list[dict]:
    symbols = []
    lang = get_code_language(file_path)

    if not lang:
        return symbols

    try:
        from fmuscoder.core.tree_sitter import get_parser_pool

        pool = get_parser_pool()
        parser = pool.get_parser(lang)

        if not parser:
            return symbols

        code = Path(file_path).read_text(encoding="utf-8")
        tree = parser.parse(code)
        root = tree.root_node

        kind_map = {
            "class_declaration": "class",
            "class_definition": "class",
            "interface_declaration": "interface",
            "interface_definition": "interface",
            "struct_declaration": "struct",
            "struct_definition": "struct",
            "function_declaration": "function",
            "function_definition": "function",
            "method_definition": "method",
            "variable_declarator": "variable",
            "const_declarator": "variable",
            "local_variable_declaration": "variable",
        }

        def visit(node):
            kind = kind_map.get(node.type)
            if kind:
                name_node = node.child_by_field_name("name")
                if name_node:
                    symbols.append(
                        {
                            "name": name_node.text,
                            "kind": kind,
                            "line": node.start_point.row + 1,
                        }
                    )
            if node.children:
                for child in node.children:
                    visit(child)

        visit(root)
    except Exception:
        pass

    return symbols


def generate_tree(
    root_path: str, dir_path: str, prefix: str = "", is_last: bool = True
) -> list[str]:
    lines = []

    try:
        items = sorted(os.listdir(dir_path))
    except PermissionError:
        return lines

    dirs = []
    files = []

    for item in items:
        full_path = os.path.join(dir_path, item)
        try:
            stat = os.stat(full_path)
        except (OSError, PermissionError):
            continue

        if os.path.isdir(full_path):
            if not should_skip_dir(item):
                dirs.append(item)
        elif os.path.isfile(full_path):
            if not should_skip_file(item):
                files.append({"path": full_path, "name": item})

    for i, dir_name in enumerate(dirs):
        is_last_dir = i == len(dirs) - 1 and len(files) == 0
        connector = "└── " if is_last_dir else "├── "

        lines.append(prefix + connector + dir_name + "/")

        new_prefix = prefix + ("    " if is_last_dir else "│   ")
        sub_dir_path = os.path.join(dir_path, dir_name)

        lines.extend(generate_tree(root_path, sub_dir_path, new_prefix, is_last_dir))

    for i, file_info in enumerate(files):
        is_last_file = i == len(files) - 1
        connector = "└── " if is_last_file else "├── "

        lines.append(prefix + connector + file_info["name"])

        sym_prefix = prefix + ("    " if is_last_file else "│   ")

        ext = Path(file_info["name"]).suffix.lower()
        if ext in CODE_EXTENSIONS:
            try:
                stat = os.stat(file_info["path"])
                if stat.st_size < 100000:
                    symbols = extract_symbols(file_info["path"])

                    classes = [s for s in symbols if s["kind"] == "class"]
                    functions = [s for s in symbols if s["kind"] == "function"]
                    methods = [s for s in symbols if s["kind"] == "method"]
                    interfaces = [s for s in symbols if s["kind"] == "interface"]
                    structs = [s for s in symbols if s["kind"] == "struct"]
                    variables = [s for s in symbols if s["kind"] == "variable"]

                    for c in classes:
                        lines.append(f"{sym_prefix}    class {c['name']} ({c['line']})")
                    for i_obj in interfaces:
                        lines.append(f"{sym_prefix}    interface {i_obj['name']} ({i_obj['line']})")
                    for s in structs:
                        lines.append(f"{sym_prefix}    struct {s['name']} ({s['line']})")
                    for f in functions:
                        lines.append(f"{sym_prefix}    function {f['name']} ({f['line']})")
                    for m in methods:
                        lines.append(f"{sym_prefix}      method {m['name']} ({m['line']})")
                    for v in variables[:3]:
                        lines.append(f"{sym_prefix}    variable {v['name']} ({v['line']})")
            except Exception:
                pass

    return lines


class CodebaseTreeParameters(ToolParameters):
    """Parameters for codebase tree tool."""

    path: str | None = Field(None, description="Path to the codebase (default: current directory)")
    output: str | None = Field(None, description="Output file path (default: codebase_tree.txt)")
    max_depth: int | None = Field(None, description="Maximum depth to traverse (default: 10)")


class CodebaseTreeTool(Tool):
    """Generate a text file representing the codebase as a tree."""

    tool_id = "codebase_tree"
    description = (
        "Generate a text file representing the codebase as a tree with files, classes, "
        "functions, methods, and variables. Skips .git, node_modules, __pycache__, etc."
    )
    parameters = CodebaseTreeParameters

    async def execute(self, params: CodebaseTreeParameters, ctx: ToolContext) -> ToolResult:
        try:
            target_path = params.path or ctx.working_dir

            if not os.path.isabs(target_path):
                target_path = os.path.join(ctx.working_dir, target_path)

            if not os.path.exists(target_path):
                return ToolResult(
                    output=f"Error: Path does not exist: {target_path}", success=False
                )

            stat = os.stat(target_path)
            root_path = target_path
            root_name = os.path.basename(target_path)

            if stat.st_mode & 0o170000 == 0o100000:
                root_path = os.path.dirname(target_path)
                root_name = os.path.basename(target_path)

            output_file = params.output or "codebase_tree.txt"
            if not os.path.isabs(output_file):
                output_file = os.path.join(ctx.working_dir, output_file)

            lines = [
                f"Codebase Tree: {root_name}",
                f"Generated: {os.popen('date').read().strip()}",
                f"Root: {root_path}",
                "",
                root_name + "/",
            ]

            tree_lines = generate_tree(root_path, root_path)
            lines.extend(tree_lines)

            os.makedirs(os.path.dirname(output_file) or ".", exist_ok=True)
            with open(output_file, "w", encoding="utf-8") as f:
                f.write("\n".join(lines))

            return ToolResult(
                output=f"✅ Generated codebase tree: {output_file}\n📁 {len(lines)} lines written"
            )
        except Exception as e:
            return ToolResult(output=f"Error: {e}", success=False)
