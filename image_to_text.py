import argparse
import base64
import io
import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI, AuthenticationError, APIConnectionError, RateLimitError, APIStatusError
from PIL import Image

SUPPORTED_FORMATS = {"JPEG", "PNG", "GIF", "WEBP"}

FORMAT_TO_MIME: dict[str, str] = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "GIF": "image/gif",
    "WEBP": "image/webp",
}

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tiff", ".tif"}

DEFAULT_PROMPT: dict[str, str] = {
    "en": (
        "Describe this image concisely. Use brief, precise language — avoid filler phrases. "
        "Cover the setting, objects, people, and any other notable visual elements. "
        "If there are people in the image, describe their appearance only — do not attempt to identify who they are. "
        "If there is any text visible in the image, incorporate it naturally into your description, quoting it exactly as it appears. "
        "If the image is text-rich, prioritize transcribing all visible text as completely as possible. "
        "Always transcribe text exactly as it appears — do not correct, paraphrase, or omit any part of it."
    ),
    "cn": (
        "请简洁地描述这张图片，使用精炼、准确的语言，避免冗余表达。"
        "涵盖场景、物体、人物及其他值得注意的视觉元素。"
        "如果图片中有人物，只需描述其外貌特征，不需要识别或猜测其身份。"
        "如果图片中有任何可见文字，请将其自然地融入描述中，并原文引用。"
        "如果图片以文字为主，请尽可能完整地转录所有可见文字。"
        "所有文字必须严格按照原文转录，不得更正、改写或遗漏任何内容。"
    ),
}


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Convert image files to text using the OpenAI Vision API."
    )
    parser.add_argument(
        "images",
        nargs="+",
        help="Image file path(s) or directory/directories to process",
    )
    parser.add_argument("--model", default="gpt-4o-mini", help="OpenAI model to use (default: gpt-4o)")
    parser.add_argument(
        "--max-dim",
        type=int,
        default=2048,
        help="Max pixel dimension before resizing (default: 2048)",
    )
    parser.add_argument(
        "--sleep",
        type=float,
        default=3,
        help="Seconds to sleep between API calls (default: 0)",
    )
    parser.add_argument(
        "--detail",
        choices=["auto", "low", "high"],
        default="auto",
        help="OpenAI image detail level (default: auto)",
    )
    parser.add_argument(
        "--language",
        choices=["en", "cn"],
        default="en",
        help="Output language: en (English) or cn (Chinese) (default: en)",
    )
    parser.add_argument(
        "--prompt",
        default=None,
        help="Custom prompt to send with each image (overrides --language default)",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Directory to write output .txt files (one per image); prints to stdout if omitted",
    )
    return parser


def collect_image_paths(inputs: list[str]) -> list[Path]:
    paths: list[Path] = []
    for inp in inputs:
        p = Path(inp)
        if p.is_dir():
            found = sorted(f for f in p.iterdir() if f.is_file() and f.suffix.lower() in IMAGE_EXTENSIONS)
            paths.extend(found)
        else:
            paths.append(p)
    return paths


def encode_image(path: Path, max_dim: int) -> tuple[str, str]:
    img = Image.open(path)
    original_format = img.format or "PNG"

    if max(img.width, img.height) > max_dim:
        img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)

    out_format = original_format if original_format in SUPPORTED_FORMATS else "PNG"

    if out_format == "JPEG" and img.mode not in ("RGB", "L"):
        img = img.convert("RGB")

    buf = io.BytesIO()
    img.save(buf, format=out_format)
    b64 = base64.standard_b64encode(buf.getvalue()).decode("utf-8")
    return FORMAT_TO_MIME[out_format], b64


def transcribe_image(client: OpenAI, path: Path, args: argparse.Namespace) -> str:
    mime, b64 = encode_image(path, args.max_dim)
    data_url = f"data:{mime};base64,{b64}"

    response = client.chat.completions.create(
        model=args.model,
        messages=[
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": args.prompt},
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": data_url,
                            "detail": args.detail,
                        },
                    },
                ],
            }
        ],
    )
    return response.choices[0].message.content


def main() -> None:
    load_dotenv()
    args = build_arg_parser().parse_args()

    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        print("Error: OPENAI_API_KEY is not set. Add it to .env or export it.", file=sys.stderr)
        sys.exit(1)

    image_paths = collect_image_paths(args.images)
    if not image_paths:
        print("Error: no image files found.", file=sys.stderr)
        sys.exit(1)

    output_dir: Path | None = None
    if args.output_dir:
        output_dir = Path(args.output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

    if output_dir is not None:
        pending = [p for p in image_paths if not (output_dir / (p.stem + ".txt")).exists()]
        skipped = len(image_paths) - len(pending)
        if skipped:
            print(f"Skipping {skipped} already-processed image(s). {len(pending)} remaining.", file=sys.stderr)
        image_paths = pending

    if not image_paths:
        print("All images already processed.", file=sys.stderr)
        sys.exit(0)

    client = OpenAI(api_key=api_key)
    if args.prompt is None:
        args.prompt = DEFAULT_PROMPT[args.language]
    errors_occurred = False

    for i, image_path in enumerate(image_paths):
        out_file = output_dir / (image_path.stem + ".txt") if output_dir is not None else None
        print(f"[{i + 1}/{len(image_paths)}] Processing: {image_path}", file=sys.stderr)

        try:
            text = transcribe_image(client, image_path, args)
        except FileNotFoundError:
            print(f"Error: file not found: {image_path}", file=sys.stderr)
            errors_occurred = True
            continue
        except AuthenticationError:
            print("Error: invalid OPENAI_API_KEY.", file=sys.stderr)
            sys.exit(1)
        except RateLimitError as e:
            print(f"Rate limit hit, sleeping 30s then retrying: {e}", file=sys.stderr)
            time.sleep(30)
            try:
                text = transcribe_image(client, image_path, args)
            except Exception as e2:
                print(f"Error processing {image_path} after retry: {e2}", file=sys.stderr)
                errors_occurred = True
                continue
        except APIConnectionError as e:
            print(f"Error: connection failed: {e}", file=sys.stderr)
            errors_occurred = True
            continue
        except APIStatusError as e:
            print(f"Error: API error {e.status_code}: {e.message}", file=sys.stderr)
            errors_occurred = True
            continue
        except Exception as e:
            print(f"Error processing {image_path}: {e}", file=sys.stderr)
            errors_occurred = True
            continue

        if out_file is not None:
            out_file.write_text(text, encoding="utf-8")
            print(f"  -> {out_file}", file=sys.stderr)
        else:
            if i > 0:
                print("---")
            print(text)

        if args.sleep > 0 and i < len(image_paths) - 1:
            print(f"Sleeping {args.sleep}s...", file=sys.stderr)
            time.sleep(args.sleep)

    sys.exit(1 if errors_occurred else 0)


if __name__ == "__main__":
    main()
