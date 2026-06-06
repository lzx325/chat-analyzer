
{
set -euo pipefail
if true; then
    uv run image_to_text.py \
    work_dir/WeChat_Export/Abby_group_May2026/images \
    --language en \
    --output-dir work_dir/WeChat_Export/Abby_group_May2026/images_text

    uv run image_to_text.py \
    work_dir/WeChat_Export/Abby_group_May2026/emojis \
    --language en \
    --output-dir work_dir/WeChat_Export/Abby_group_May2026/emojis_text
fi

if false; then
    uv run assemble_chat_messages.py \
    work_dir/WeChat_Export/Marcus_group \
    --output work_dir/WeChat_Export/Marcus_group/assembled_texts/Marcus_group_assembled.txt

fi
exit 0;
}