"""Visualization utilities for code analysis.

Provides Mermaid diagram generation and other visualization outputs.
"""

from __future__ import annotations

from typing import Optional
from dataclasses import dataclass

from .symbols import Symbol, SymbolTable, SymbolKind
from .analysis import CodeMetrics, Reference


@dataclass
class GraphNode:
    """A node in a graph."""
    id: str
    label: str
    kind: str
    file_path: Optional[str] = None


@dataclass
class GraphEdge:
    """An edge in a graph."""
    source: str
    target: str
    label: Optional[str] = None


class MermaidGenerator:
    """Generate Mermaid diagram code."""
    
    @staticmethod
    def ast_tree(
        root_node: dict,
        max_depth: int = 10,
        max_children: int = 20,
    ) -> str:
        """Generate a Mermaid flowchart from an AST.
        
        Args:
            root_node: AST node dict with 'type', 'text', 'children'
            max_depth: Maximum depth to traverse
            max_children: Maximum children per node to show
            
        Returns:
            Mermaid flowchart code
        """
        lines = ["graph TD"]
        
        def render_node(node: dict, node_id: str, depth: int) -> None:
            if depth > max_depth:
                return
            
            # Truncate text for display
            text = node.get("text", "")
            if len(text) > 30:
                text = text[:27] + "..."
            
            # Escape special characters
            text = text.replace('"', "'").replace("\n", "\\n")
            
            # Add node
            node_type = node.get("type", "unknown")
            lines.append(f'    {node_id}["{node_type}<br/><small>{text}</small>"]')
            
            # Add children
            children = node.get("children", [])[:max_children]
            for i, child in enumerate(children):
                child_id = f"{node_id}_{i}"
                render_node(child, child_id, depth + 1)
                lines.append(f"    {node_id} --> {child_id}")
        
        render_node(root_node, "root", 0)
        return "\n".join(lines)
    
    @staticmethod
    def call_graph(
        functions: list[Symbol],
        calls: dict[str, list[str]],
    ) -> str:
        """Generate a Mermaid flowchart for a call graph.
        
        Args:
            functions: List of function symbols
            calls: Dict mapping function names to their callees
            
        Returns:
            Mermaid flowchart code
        """
        lines = ["graph TD"]
        
        # Add nodes
        for func in functions:
            node_id = func.name.replace(".", "_")
            lines.append(f'    {node_id}["{func.name}()"]')
        
        # Add edges
        for caller, callees in calls.items():
            caller_id = caller.replace(".", "_")
            for callee in callees:
                callee_id = callee.replace(".", "_")
                lines.append(f"    {caller_id} --> {callee_id}")
        
        return "\n".join(lines)
    
    @staticmethod
    def dependency_graph(
        files: list[str],
        dependencies: dict[str, list[str]],
    ) -> str:
        """Generate a Mermaid flowchart for a dependency graph.
        
        Args:
            files: List of file paths
            dependencies: Dict mapping files to their dependencies
            
        Returns:
            Mermaid flowchart code
        """
        lines = ["graph TD"]
        
        # Create node IDs
        def file_to_id(file_path: str) -> str:
            import os
            name = os.path.basename(file_path)
            return name.replace(".", "_").replace("-", "_")
        
        # Add nodes
        for file_path in files:
            import os
            node_id = file_to_id(file_path)
            name = os.path.basename(file_path)
            lines.append(f'    {node_id}["{name}"]')
        
        # Add edges
        for file_path, deps in dependencies.items():
            source_id = file_to_id(file_path)
            for dep in deps:
                target_id = file_to_id(dep)
                lines.append(f"    {source_id} --> {target_id}")
        
        return "\n".join(lines)
    
    @staticmethod
    def class_diagram(
        classes: list[Symbol],
        methods: dict[str, list[Symbol]],
        inheritance: Optional[dict[str, str]] = None,
    ) -> str:
        """Generate a Mermaid class diagram.
        
        Args:
            classes: List of class symbols
            methods: Dict mapping class names to their methods
            inheritance: Dict mapping class names to parent class names
            
        Returns:
            Mermaid class diagram code
        """
        lines = ["classDiagram"]
        
        # Add classes
        for cls in classes:
            class_name = cls.name
            
            # Get methods for this class
            class_methods = methods.get(class_name, [])
            method_strs = [f"    +{m.name}()" for m in class_methods]
            
            if method_strs:
                lines.append(f"    class {class_name} {{")
                lines.extend(method_strs)
                lines.append("    }")
            else:
                lines.append(f"    class {class_name}")
        
        # Add inheritance
        if inheritance:
            for child, parent in inheritance.items():
                lines.append(f"    {parent} <|-- {child}")
        
        return "\n".join(lines)
    
    @staticmethod
    def file_structure(
        file_path: str,
        symbols: list[Symbol],
    ) -> str:
        """Generate a Mermaid flowchart showing file structure.
        
        Args:
            file_path: Path to the file
            symbols: List of symbols in the file
            
        Returns:
            Mermaid flowchart code
        """
        import os
        
        lines = ["graph TD"]
        
        # Root node
        file_name = os.path.basename(file_path)
        lines.append(f'    root["📄 {file_name}"]')
        
        # Group by kind
        classes = [s for s in symbols if s.kind in (SymbolKind.CLASS, SymbolKind.STRUCT)]
        functions = [s for s in symbols if s.kind == SymbolKind.FUNCTION]
        imports = [s for s in symbols if s.kind == SymbolKind.IMPORT]
        
        # Add imports
        if imports:
            lines.append('    imports["📦 Imports"]')
            lines.append("    root --> imports")
            for i, imp in enumerate(imports):
                lines.append(f'    imp_{i}["{imp.name}"]')
                lines.append(f"    imports --> imp_{i}")
        
        # Add classes
        if classes:
            lines.append('    classes["🏗️ Classes"]')
            lines.append("    root --> classes")
            for i, cls in enumerate(classes):
                cls_id = f"cls_{i}"
                lines.append(f'    {cls_id}["class {cls.name}"]')
                lines.append(f"    classes --> {cls_id}")
                
                # Add methods
                methods = [s for s in symbols if s.kind == SymbolKind.METHOD and s.parent == cls.name]
                for j, method in enumerate(methods):
                    lines.append(f'    {cls_id}_{j}["{method.name}()"]')
                    lines.append(f"    {cls_id} --> {cls_id}_{j}")
        
        # Add functions
        if functions:
            lines.append('    functions["⚡ Functions"]')
            lines.append("    root --> functions")
            for i, func in enumerate(functions):
                lines.append(f'    func_{i}["{func.name}()"]')
                lines.append(f"    functions --> func_{i}")
        
        return "\n".join(lines)


def generate_ascii_tree(
    symbols: list[Symbol],
    indent: str = "  ",
) -> str:
    """Generate an ASCII tree representation of symbols.
    
    Args:
        symbols: List of symbols
        indent: Indentation string
        
    Returns:
        ASCII tree string
    """
    lines = []
    
    kind_icons = {
        SymbolKind.FUNCTION: "ƒ",
        SymbolKind.CLASS: "◆",
        SymbolKind.METHOD: "⋅",
        SymbolKind.VARIABLE: "v",
        SymbolKind.IMPORT: "↑",
    }
    
    for symbol in symbols:
        icon = kind_icons.get(symbol.kind, "•")
        lines.append(f"{icon} {symbol.name}")
    
    return "\n".join(lines)


def generate_metrics_table(metrics_list: list[CodeMetrics]) -> str:
    """Generate a Markdown table of metrics.
    
    Args:
        metrics_list: List of CodeMetrics
        
    Returns:
        Markdown table string
    """
    import os
    
    lines = [
        "| File | Lines | Functions | Classes | Complexity |",
        "|------|-------|-----------|---------|------------|",
    ]
    
    for metrics in metrics_list:
        name = os.path.basename(metrics.file_path)
        lines.append(
            f"| {name} | {metrics.lines_of_code} | {metrics.function_count} | "
            f"{metrics.class_count} | {metrics.cyclomatic_complexity} |"
        )
    
    return "\n".join(lines)