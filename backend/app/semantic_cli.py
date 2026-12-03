"""Offline knowledge graph explorer."""
import argparse
import json
from dataclasses import asdict
from pathlib import Path

from .frames import DEFAULT_OVERLAY, FrameSystem
from .semantic_network import RELATIONS, SemanticNetwork


def main():
    parser = argparse.ArgumentParser(description="Семантическая сеть FitRoom AI")
    parser.add_argument("--overlay", default=DEFAULT_OVERLAY)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("stats")
    nodes = commands.add_parser("nodes")
    nodes.add_argument("text", nargs="?", default="")
    nodes.add_argument("--kind")
    show = commands.add_parser("show")
    show.add_argument("id")
    neighbors = commands.add_parser("neighbors")
    neighbors.add_argument("id")
    path = commands.add_parser("path")
    path.add_argument("start")
    path.add_argument("end")
    common = commands.add_parser("common")
    common.add_argument("left")
    common.add_argument("right")
    explain = commands.add_parser("explain")
    explain.add_argument("edge_id")
    search = commands.add_parser("search")
    search.add_argument("--where", nargs=2, action="append", required=True, metavar=("RELATION","TARGET"))
    search.add_argument("--mode", choices=["and","or"], default="and")
    export = commands.add_parser("export")
    export.add_argument("format", choices=["dot","json"])
    export.add_argument("output", type=Path, help="новый файл")
    export.add_argument("--root")
    for cmd in (show, neighbors, path, export):
        cmd.add_argument("--direction", choices=["out","in","both"], default="both" if cmd is show else "out")
        cmd.add_argument("--relation", choices=sorted(RELATIONS), action="append", default=[])
    for cmd in (neighbors, path, export):
        cmd.add_argument("--depth", type=int, default=None if cmd is path else 1)
    args = parser.parse_args()
    try:
        graph = SemanticNetwork.from_frames(FrameSystem(args.overlay))
        if args.command == "stats":
            result = graph.stats()
        elif args.command == "nodes":
            result = graph.nodes(args.text, args.kind)
        elif args.command == "show":
            result = {"node": graph.node(args.id), "edges": [
                dict(id=e.id, **asdict(e)) for e in graph.links(args.id, args.direction, args.relation)]}
        elif args.command == "neighbors":
            result = graph.neighbors(args.id, args.depth, args.direction, args.relation)
        elif args.command == "path":
            steps = graph.path(args.start, args.end, args.depth, args.direction, args.relation)
            result = None if steps is None else [{"from": a, "edge": e.id, "to": b} for a,e,b in steps]
        elif args.command == "common":
            result = graph.common(args.left, args.right)
        elif args.command == "explain":
            result = graph.explain(args.edge_id)
        elif args.command == "search":
            result = graph.products(args.where, args.mode)
        else:
            selection = dict(root=args.root, depth=args.depth, direction=args.direction, relations=args.relation)
            output = graph.dot(**selection) if args.format == "dot" else json.dumps(
                graph.export(**selection), ensure_ascii=False, indent=2)
            with args.output.open("x", encoding="utf8") as stream:
                stream.write(output)
            print(args.output)
            return
        print(json.dumps(result, default=asdict, ensure_ascii=False, indent=2))
    except (ValueError, RuntimeError, OSError) as exc:
        parser.exit(1, f"Ошибка: {exc}\n")


if __name__ == "__main__":
    main()
