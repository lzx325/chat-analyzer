import argparse
import json
import sys
from pathlib import Path


def find_json(texts_dir: Path) -> Path:
    matches = list(texts_dir.glob("*.json"))
    if not matches:
        print(f"Error: no JSON file found in {texts_dir}", file=sys.stderr)
        sys.exit(1)
    if len(matches) > 1:
        print(f"Error: multiple JSON files found in {texts_dir}: {[m.name for m in matches]}", file=sys.stderr)
        sys.exit(1)
    return matches[0]


def load_messages(json_path: Path) -> list[dict]:
    with open(json_path, encoding="utf-8") as f:
        data = json.load(f)
    return data["messages"]


def resolve_content(msg: dict, images_text_dir: Path, emojis_text_dir: Path) -> str:
    msg_type = msg.get("type", "")
    content = msg.get("content", "")

    if msg_type in ("文本消息", "引用消息", "系统消息", "其他消息"):
        return content

    if msg_type == "图片消息":
        stem = Path(content).stem  # e.g. "4_5c163cae7d4d5bf2b033c2558769440e"
        md5 = stem.split("_", 1)[1] if "_" in stem else stem
        txt_file = images_text_dir / (stem + ".txt")
        if txt_file.exists():
            description = txt_file.read_text(encoding="utf-8").strip()
            return f"[图片消息 MD5:{md5} {description}]"
        return f"[图片消息 MD5:{md5} — no description]"

    if msg_type == "动画表情":
        md5 = msg.get("emojiMd5", "")
        txt_file = emojis_text_dir / (md5 + ".txt")
        if txt_file.exists():
            description = txt_file.read_text(encoding="utf-8").strip()
            return f"[动画表情 MD5:{md5} {description}]"
        return f"[动画表情 MD5:{md5} — no description]"

    if msg_type == "视频消息":
        stem = Path(content).stem
        if stem and not stem.startswith("["):
            return f"[视频消息 MD5:{stem}]"
        return "[视频消息]"

    if msg_type == "名片消息":
        return "[名片消息]"

    return f"[{msg_type}]" if msg_type else "[未知消息]"


def format_message(msg: dict, content: str) -> str:
    header = (
        f"[{msg.get('formattedTime', '')}] "
        f"{msg.get('senderDisplayName', '')} "
        f"(@{msg.get('senderUsername', '')}) "
        f"[avatar:{msg.get('senderAvatarKey', '')}]"
    )
    return f"{header}\n{content}\n"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Assemble WeChat chat messages into a plain text file."
    )
    parser.add_argument("input_dir", help="WeChat export directory, e.g. work_dir/WeChat_Export")
    parser.add_argument("--output", default=None, help="Output file path (default: <input_dir>/assembled_texts/<chat_name>_assembled.txt)")
    args = parser.parse_args()

    input_dir = Path(args.input_dir)
    texts_dir = input_dir / "texts"
    images_text_dir = input_dir / "images_text"
    emojis_text_dir = input_dir / "emojis_text"

    json_path = find_json(texts_dir)
    messages = load_messages(json_path)

    if args.output:
        output_path = Path(args.output)
    else:
        assembled_dir = input_dir / "assembled_texts"
        assembled_dir.mkdir(parents=True, exist_ok=True)
        output_path = assembled_dir / (json_path.stem + "_assembled.txt")

    output_path.parent.mkdir(parents=True, exist_ok=True)

    with open(output_path, "w", encoding="utf-8") as out:
        for msg in messages:
            content = resolve_content(msg, images_text_dir, emojis_text_dir)
            out.write(format_message(msg, content))
            out.write("\n")

    print(f"Written {len(messages)} messages to {output_path}", file=sys.stderr)


if __name__ == "__main__":
    main()
