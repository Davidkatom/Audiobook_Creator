from __future__ import annotations

from pathlib import Path
import argparse
import os
import sys

from . import __version__
from .elevenlabs_api import (
    DEFAULT_MAX_CHARS_PER_REQUEST,
    DEFAULT_MODEL_ID,
    DEFAULT_OUTPUT_FORMAT,
    DEFAULT_VOICE_CONFIG_PATH,
    ElevenLabsDialogueClient,
    build_dialogue_inputs,
    chunk_dialogue_inputs,
    load_env_file,
    load_voice_map,
    render_chunks_to_file,
)
from .parser import ChapterParseError, characters_in_order, parse_chapter


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        return args.func(args)
    except (ChapterParseError, ValueError, RuntimeError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="audiobook-creator",
        description="Narrate a character-tagged book chapter with ElevenLabs voices.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(required=True)

    narrate = subparsers.add_parser(
        "narrate",
        help="Generate an audio file from a chapter text file.",
    )
    narrate.add_argument("chapter", type=Path, help="Input chapter text file.")
    narrate.add_argument(
        "--voices",
        type=Path,
        default=Path(DEFAULT_VOICE_CONFIG_PATH),
        help=(
            "JSON file mapping character names to ElevenLabs voices. "
            f"Default: {DEFAULT_VOICE_CONFIG_PATH}"
        ),
    )
    narrate.add_argument(
        "--output",
        type=Path,
        help="Output audio path. Defaults to the chapter filename with .mp3 extension.",
    )
    narrate.add_argument(
        "--env-file",
        type=Path,
        default=Path(".env"),
        help="Optional env file containing ELEVENLABS_API_KEY. Default: .env",
    )
    narrate.add_argument(
        "--api-key-env",
        default="ELEVENLABS_API_KEY",
        help="Environment variable containing the ElevenLabs API key.",
    )
    narrate.add_argument(
        "--model-id",
        default=DEFAULT_MODEL_ID,
        help=f"ElevenLabs model ID. Default: {DEFAULT_MODEL_ID}",
    )
    narrate.add_argument(
        "--output-format",
        default=DEFAULT_OUTPUT_FORMAT,
        help=f"ElevenLabs output format. Default: {DEFAULT_OUTPUT_FORMAT}",
    )
    narrate.add_argument(
        "--language-code",
        help="Optional ISO 639-1 language code, such as en, he, or es.",
    )
    narrate.add_argument(
        "--text-normalization",
        choices=["auto", "on", "off"],
        default="auto",
        help="ElevenLabs text normalization mode. Default: auto",
    )
    narrate.add_argument(
        "--max-chars",
        type=int,
        default=DEFAULT_MAX_CHARS_PER_REQUEST,
        help=(
            "Maximum total text characters per ElevenLabs request. "
            f"Default: {DEFAULT_MAX_CHARS_PER_REQUEST}"
        ),
    )
    narrate.add_argument(
        "--seed",
        type=int,
        help="Optional generation seed. Determinism is best-effort.",
    )
    narrate.add_argument(
        "--delay",
        type=float,
        default=0.0,
        help="Optional delay in seconds between chunk requests.",
    )
    narrate.add_argument(
        "--dry-run",
        action="store_true",
        help="Parse and validate the chapter without calling ElevenLabs.",
    )
    narrate.add_argument(
        "--overwrite",
        action="store_true",
        help="Allow replacing an existing output file.",
    )
    narrate.set_defaults(func=run_narrate)

    characters = subparsers.add_parser(
        "characters",
        help="List characters found in a chapter text file.",
    )
    characters.add_argument("chapter", type=Path, help="Input chapter text file.")
    characters.set_defaults(func=run_characters)

    return parser


def run_characters(args: argparse.Namespace) -> int:
    lines = parse_chapter(args.chapter)
    for character in characters_in_order(lines):
        print(character)
    return 0


def run_narrate(args: argparse.Namespace) -> int:
    lines = parse_chapter(args.chapter)
    voice_map = load_voice_map(args.voices)
    dialogue_inputs = build_dialogue_inputs(
        lines,
        voice_map,
        max_chars_per_item=args.max_chars,
    )
    chunks = chunk_dialogue_inputs(dialogue_inputs, max_chars_per_request=args.max_chars)
    output = args.output or args.chapter.with_suffix(".mp3")

    if output.exists() and not args.overwrite and not args.dry_run:
        raise ValueError(f"{output} already exists. Pass --overwrite to replace it.")

    total_chars = sum(len(item.text) for item in dialogue_inputs)
    unique_characters = len({item.character for item in dialogue_inputs})
    unique_voices = len({item.voice_id for item in dialogue_inputs})
    print(
        f"Parsed {len(lines)} dialogue lines, {unique_characters} characters, "
        f"{unique_voices} voices, {total_chars} text chars."
    )
    print(f"Planned {len(chunks)} ElevenLabs request(s); output: {output}")

    if args.dry_run:
        for index, chunk in enumerate(chunks, start=1):
            characters = ", ".join(sorted({item.character for item in chunk.inputs}))
            print(
                f"Chunk {index}: {len(chunk.inputs)} lines, "
                f"{chunk.character_count} chars, speakers: {characters}"
            )
        return 0

    load_env_file(args.env_file)
    api_key = os.environ.get(args.api_key_env)
    if not api_key:
        raise ValueError(
            f"Missing ElevenLabs API key. Set {args.api_key_env} or add it to {args.env_file}."
        )

    client = ElevenLabsDialogueClient(api_key=api_key)
    render_chunks_to_file(
        client,
        chunks,
        output,
        model_id=args.model_id,
        output_format=args.output_format,
        language_code=args.language_code,
        text_normalization=args.text_normalization,
        seed=args.seed,
        delay_seconds=args.delay,
    )
    print(f"Audio written to {output}")
    return 0
