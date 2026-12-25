# /// script
# requires-python = ">=3.11,<3.15"
# dependencies = ["tree-sitter==0.27.0", "tree-sitter-c-sharp==0.25.0"]
# ///
"""Syntax-only C# worker. Input and output are JSON arrays, never project paths."""
import json
import re
import sys

from tree_sitter import Language, Parser
import tree_sitter_c_sharp

parser = Parser(Language(tree_sitter_c_sharp.language()))
VERBS = {"Get", "Post", "Put", "Patch", "Delete"}


def source(node):
    return node.text.decode("utf8") if node else ""


def attributes(node):
    for group in node.named_children:
        if group.type == "attribute_list":
            for attr in group.named_children:
                if attr.type == "attribute":
                    name = source(attr.child_by_field_name("name")).split(".")[-1].removesuffix("Attribute")
                    args = next((c for c in attr.named_children if c.type == "attribute_argument_list"), None)
                    yield name, args, attr


def literal(args):
    if not args:
        return ""
    first = next((a for a in args.named_children if a.type != "comment"), None)
    if first is None:
        return ""
    value = source(first)
    return value[1:-1] if re.fullmatch(r'"[^"\\\n]*"', value) else None


def parse(text):
    root = parser.parse(text.encode()).root_node
    if root.has_error:
        raise ValueError("C# 語法不完整")
    items = []
    stack = [root]
    while stack:
        node = stack.pop()
        # Directives around top-level statements are siblings in the C# grammar.
        children = []
        depth = 0
        for part in node.named_children:
            if part.type == "preproc_endif" and depth:
                depth -= 1
                continue
            if not depth:
                children.append(part)
            if part.type == "preproc_if" and not source(part).rstrip().endswith("#endif"):
                depth += 1
        stack.extend(reversed(children))

        def add(role, value, pos=node):
            row, column = pos.start_point
            items.append([role, value, row + 1, column + 1])

        kind = node.type
        if kind.startswith("preproc_if"):
            add("dynamic", "conditional")
            if children:
                del stack[-len(children):]
            continue
        if kind == "using_directive":
            target = source(node.named_children[-1]).replace("global::", "")
            add("import", target)
        if kind in ("class_declaration", "record_declaration", "struct_declaration",
                    "interface_declaration", "method_declaration", "property_declaration"):
            name = source(node.child_by_field_name("name"))
            add("symbol", name)
            if name.endswith(("DTO", "Dto")) and kind not in ("method_declaration", "property_declaration"):
                add("dto", name)
        if kind == "invocation_expression":
            fn = node.child_by_field_name("function")
            if not fn or fn.type != "member_access_expression":
                continue
            method = source(fn.child_by_field_name("name"))
            receiver = source(fn.child_by_field_name("expression"))
            if method == "MapGroup":
                add("dynamic", "MapGroup")
            if method.startswith("Map") and method[3:] in VERBS:
                path = literal(node.child_by_field_name("arguments"))
                if receiver == "app" and path and path.startswith("/"):
                    add("api", method[3:].upper() + " " + path)
                else:
                    add("dynamic", method)
        if kind == "method_declaration":
            parent = node.parent
            while parent and parent.type != "class_declaration":
                parent = parent.parent
            prefixes = [literal(a) for n, a, _ in attributes(parent) if n == "Route"] if parent else []
            attrs = list(attributes(node))
            routes = [(n[4:], literal(a), p) for n, a, p in attrs if n.startswith("Http") and n[4:] in VERBS]
            if len(routes) > 1 or any(n == "Route" for n, _, _ in attrs):
                add("dynamic", "multiple routes")
                continue
            for verb, path, pos in routes:
                base = prefixes[0] if prefixes else ""
                if (len(prefixes) > 1 or path is None or base is None or "[" in base + path
                        or path.startswith("~/") or (not path and not base)):
                    add("dynamic", verb, pos)
                else:
                    full = path if path.startswith("/") else "/" + "/".join(
                        v for v in (base.strip("/"), path) if v)
                    add("api", verb.upper() + " " + full, pos)
    return items


if __name__ == "__main__":
    json.dump([parse(text) for text in json.load(sys.stdin.buffer)], sys.stdout)
