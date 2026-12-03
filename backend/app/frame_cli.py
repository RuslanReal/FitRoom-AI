"""Inspect and edit frame knowledge offline: python -m app.frame_cli --help."""
import argparse
import json
from collections import Counter

from .frames import DEFAULT_OVERLAY, FrameSystem


def value(text):
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def main():
    parser = argparse.ArgumentParser(description="Фреймы каталога FitRoom AI")
    parser.add_argument("--overlay", default=DEFAULT_OVERLAY, help="путь к SQLite overlay")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("stats", help="число прототипов и экземпляров")
    commands.add_parser("list", help="все фреймы")
    find = commands.add_parser("find", help="поиск по фрагменту ID/названия и значениям слотов")
    find.add_argument("text", nargs="?", default="")
    find.add_argument("--where", nargs=2, action="append", default=[], metavar=("SLOT","VALUE"))
    find.add_argument("--own", action="store_true", help="искать только в собственных слотах")
    show = commands.add_parser("show", help="цепочка родителей и источники слотов")
    show.add_argument("id")
    show.add_argument("slot", nargs="?", help="показать только этот слот")
    edit = commands.add_parser("set", help="переопределить экспертное свойство")
    reset = commands.add_parser("reset", help="удалить экспертное переопределение")
    for cmd in (edit, reset):
        cmd.add_argument("id")
        cmd.add_argument("slot", choices=["styling_note","accent_candidate"])
    edit.add_argument("value", help="текст или JSON-значение")
    args = parser.parse_args()
    try:
        kb = FrameSystem(args.overlay)
        if args.command == "stats":
            counts = Counter(f.kind for f in kb.search())
            print(f"frames={sum(counts.values())} prototypes={counts['prototype']} instances={counts['instance']}")
        elif args.command in ("list","find"):
            frames = kb.search() if args.command == "list" else kb.search(
                args.text, where={k:value(v) for k,v in args.where}, own_only=args.own)
            for frame in frames:
                print(f"{frame.id}\t{frame.kind}\t{frame.name}")
        else:
            if args.command == "set":
                kb.set_slot(args.id,args.slot,value(args.value))
            elif args.command == "reset":
                kb.reset_slot(args.id,args.slot)
            frame = kb.frame(args.id)
            print(f"{frame.id}: {frame.name}")
            for parent in kb.parents(frame.id):
                print(f"  {frame.relation} {parent.id}")
                frame = parent
            slots = {args.slot:kb.slot(args.id,args.slot)} if args.slot else kb.effective(args.id)
            for key, slot in slots.items():
                if slot is None:
                    print(f"{key}: <отсутствует>")
                else:
                    scope = "собственный" if slot.source == args.id else "наследуемый"
                    print(f"{key}: {json.dumps(slot.value,ensure_ascii=False)} [{scope}; {slot.source}; {slot.layer}]")
    except (ValueError, RuntimeError, OSError) as exc:
        parser.exit(1, f"Ошибка: {exc}\n")


if __name__ == "__main__":
    main()
