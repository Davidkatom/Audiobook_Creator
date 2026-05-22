from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from audiobook_creator.elevenlabs_api import API_BASE_URL, load_env_file


V2_VOICES_PATH = "/v2/voices"
SHARED_VOICES_PATH = "/v1/shared-voices"
DEFAULT_OUTPUT = Path("english_voices.json")
ENGLISH_LANGUAGE_VALUES = {"en", "eng", "english"}
ENGLISH_LABEL_VALUES = {
    "american",
    "australian",
    "british",
    "canadian",
    "english",
    "irish",
    "new zealand",
    "scottish",
    "south african",
    "uk",
    "united kingdom",
    "united states",
    "us",
    "usa",
    "welsh",
}


class VoiceExportError(RuntimeError):
    """Raised when voices cannot be fetched or exported."""


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        load_env_file(args.env_file)
        api_key = os.environ.get(args.api_key_env)
        if not api_key:
            raise VoiceExportError(
                f"Missing ElevenLabs API key. Set {args.api_key_env} or add it to {args.env_file}."
            )
        if args.source == "shared" and args.voice_type:
            raise VoiceExportError("--voice-type can only be used with --source v2.")

        if args.source == "shared":
            voices = fetch_all_shared_voices(
                api_key=api_key,
                base_url=args.base_url,
                page_size=args.page_size,
                language=args.language,
            )
            source_path = SHARED_VOICES_PATH
            source_label = "shared"
        else:
            voices = fetch_all_v2_voices(
                api_key=api_key,
                base_url=args.base_url,
                page_size=args.page_size,
                voice_type=args.voice_type,
            )
            source_path = V2_VOICES_PATH
            source_label = "v2"

        english_voices = [
            voice
            for voice in voices
            if is_english_voice(voice) or (args.include_unlabeled and not voice_language_hints(voice))
        ]
        export_document = build_export_document(
            english_voices,
            total_available=len(voices),
            source_url=f"{args.base_url.rstrip('/')}{source_path}",
            source=source_label,
            include_raw=args.include_raw,
            include_unlabeled=args.include_unlabeled,
        )

        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(export_document, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(
            f"Wrote {len(export_document['voices'])} English voice(s) "
            f"out of {len(voices)} available voice(s) to {args.output}"
        )
        return 0
    except (OSError, ValueError, VoiceExportError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Export all available English ElevenLabs voices to a JSON file."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"Output JSON path. Default: {DEFAULT_OUTPUT}",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=Path(".env"),
        help="Optional env file containing ELEVENLABS_API_KEY. Default: .env",
    )
    parser.add_argument(
        "--api-key-env",
        default="ELEVENLABS_API_KEY",
        help="Environment variable containing the ElevenLabs API key.",
    )
    parser.add_argument(
        "--base-url",
        default=API_BASE_URL,
        help=f"ElevenLabs API base URL. Default: {API_BASE_URL}",
    )
    parser.add_argument(
        "--source",
        choices=["v2", "account", "shared"],
        default="v2",
        help=(
            "Voice source. 'v2' exports voices from /v2/voices; 'account' is an "
            "alias for v2; 'shared' uses the legacy /v1/shared-voices Voice Library. "
            "Default: v2"
        ),
    )
    parser.add_argument(
        "--language",
        default="en",
        help="Language filter for shared Voice Library export. Default: en",
    )
    parser.add_argument(
        "--page-size",
        type=int,
        default=100,
        help="Voices per API page. ElevenLabs allows up to 100. Default: 100",
    )
    parser.add_argument(
        "--voice-type",
        choices=[
            "personal",
            "community",
            "default",
            "workspace",
            "non-default",
            "non-community",
            "saved",
        ],
        help="Optional ElevenLabs voice_type filter for --source v2.",
    )
    parser.add_argument(
        "--include-unlabeled",
        action="store_true",
        help=(
            "Also include voices with no language or accent metadata. Useful because "
            "many ElevenLabs voices can speak English even when not explicitly tagged."
        ),
    )
    parser.add_argument(
        "--include-raw",
        action="store_true",
        help="Include the full raw ElevenLabs voice object for each exported voice.",
    )
    return parser


def fetch_all_voices(
    *,
    api_key: str,
    base_url: str = API_BASE_URL,
    page_size: int = 100,
    voice_type: str | None = None,
) -> list[dict[str, Any]]:
    return fetch_all_v2_voices(
        api_key=api_key,
        base_url=base_url,
        page_size=page_size,
        voice_type=voice_type,
    )


def fetch_all_account_voices(
    *,
    api_key: str,
    base_url: str = API_BASE_URL,
    page_size: int = 100,
    voice_type: str | None = None,
) -> list[dict[str, Any]]:
    return fetch_all_v2_voices(
        api_key=api_key,
        base_url=base_url,
        page_size=page_size,
        voice_type=voice_type,
    )


def fetch_all_v2_voices(
    *,
    api_key: str,
    base_url: str = API_BASE_URL,
    page_size: int = 100,
    voice_type: str | None = None,
) -> list[dict[str, Any]]:
    if page_size < 1 or page_size > 100:
        raise ValueError("page_size must be between 1 and 100.")

    voices: list[dict[str, Any]] = []
    next_page_token: str | None = None

    while True:
        params: dict[str, str] = {
            "page_size": str(page_size),
            "include_total_count": "false",
        }
        if next_page_token:
            params["next_page_token"] = next_page_token
        if voice_type:
            params["voice_type"] = voice_type

        page = get_json(
            f"{base_url.rstrip('/')}{V2_VOICES_PATH}?{urllib.parse.urlencode(params)}",
            api_key=api_key,
        )
        page_voices = page.get("voices", [])
        if not isinstance(page_voices, list):
            raise VoiceExportError("ElevenLabs response did not contain a voices list.")

        voices.extend(voice for voice in page_voices if isinstance(voice, dict))

        if not page.get("has_more"):
            break

        token = page.get("next_page_token")
        if not isinstance(token, str) or not token:
            raise VoiceExportError("ElevenLabs response has_more=true but no next_page_token.")
        next_page_token = token

    return voices


def fetch_all_shared_voices(
    *,
    api_key: str,
    base_url: str = API_BASE_URL,
    page_size: int = 100,
    language: str = "en",
) -> list[dict[str, Any]]:
    if page_size < 1 or page_size > 100:
        raise ValueError("page_size must be between 1 and 100.")

    voices: list[dict[str, Any]] = []
    page_number = 0

    while True:
        params = {
            "page_size": str(page_size),
            "page": str(page_number),
        }
        if language:
            params["language"] = language

        page = get_json(
            f"{base_url.rstrip('/')}{SHARED_VOICES_PATH}?{urllib.parse.urlencode(params)}",
            api_key=api_key,
        )
        page_voices = page.get("voices", [])
        if not isinstance(page_voices, list):
            raise VoiceExportError("ElevenLabs response did not contain a voices list.")

        voices.extend(voice for voice in page_voices if isinstance(voice, dict))

        if not page.get("has_more"):
            break

        page_number += 1

    return dedupe_voices(voices)


def dedupe_voices(voices: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    deduped: list[dict[str, Any]] = []
    for voice in voices:
        voice_id = voice.get("voice_id")
        if not isinstance(voice_id, str) or not voice_id:
            deduped.append(voice)
            continue
        if voice_id in seen:
            continue
        seen.add(voice_id)
        deduped.append(voice)
    return deduped


def get_json(url: str, *, api_key: str) -> dict[str, Any]:
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "xi-api-key": api_key,
        },
        method="GET",
    )

    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            data = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        error_body = exc.read().decode("utf-8", errors="replace").strip()
        raise VoiceExportError(
            f"ElevenLabs API returned HTTP {exc.code}: {error_body or exc.reason}"
        ) from exc
    except urllib.error.URLError as exc:
        raise VoiceExportError(f"Could not reach ElevenLabs API: {exc.reason}") from exc

    parsed = json.loads(data)
    if not isinstance(parsed, dict):
        raise VoiceExportError("ElevenLabs response was not a JSON object.")
    return parsed


def build_export_document(
    voices: list[dict[str, Any]],
    *,
    total_available: int,
    source_url: str = f"{API_BASE_URL}{V2_VOICES_PATH}",
    source: str = "v2",
    include_raw: bool = False,
    include_unlabeled: bool = False,
) -> dict[str, Any]:
    exported_voices = [summarize_voice(voice, include_raw=include_raw) for voice in voices]
    exported_voices.sort(key=lambda voice: (voice.get("name") or "").lower())

    return {
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "source": source,
        "source_url": source_url,
        "language_filter": "english",
        "include_unlabeled": include_unlabeled,
        "total_available_voices": total_available,
        "count": len(exported_voices),
        "voices": exported_voices,
    }


def summarize_voice(voice: dict[str, Any], *, include_raw: bool = False) -> dict[str, Any]:
    labels = collect_labels(voice)
    summary: dict[str, Any] = {
        "voice_id": voice.get("voice_id"),
        "name": voice.get("name"),
        "category": voice.get("category"),
        "description": voice.get("description"),
        "preview_url": voice.get("preview_url"),
        "labels": labels,
        "language": voice.get("language"),
        "accent": voice.get("accent"),
        "gender": voice.get("gender"),
        "age": voice.get("age"),
        "use_case": voice.get("use_case"),
        "descriptive": voice.get("descriptive"),
        "verified_languages": voice.get("verified_languages") or [],
        "high_quality_base_model_ids": voice.get("high_quality_base_model_ids") or [],
        "available_for_tiers": voice.get("available_for_tiers") or [],
        "public_owner_id": voice.get("public_owner_id"),
        "cloned_by_count": voice.get("cloned_by_count"),
        "usage_character_count_1y": voice.get("usage_character_count_1y"),
        "usage_character_count_7d": voice.get("usage_character_count_7d"),
        "free_users_allowed": voice.get("free_users_allowed"),
        "live_moderation_enabled": voice.get("live_moderation_enabled"),
        "rate": voice.get("rate"),
        "created_at_unix": voice.get("created_at_unix"),
        "english_match": english_match_reasons(voice),
    }
    if include_raw:
        summary["raw"] = voice
    return summary


def is_english_voice(voice: dict[str, Any]) -> bool:
    return bool(english_match_reasons(voice))


def english_match_reasons(voice: dict[str, Any]) -> list[str]:
    reasons: list[str] = []

    language_value = normalize(voice.get("language"))
    locale_value = normalize(voice.get("locale"))
    accent_value = normalize(voice.get("accent"))
    if language_value in ENGLISH_LANGUAGE_VALUES:
        reasons.append(f"language={voice.get('language')}")
    if locale_value == "en" or locale_value.startswith(("en-", "en_")):
        reasons.append(f"locale={voice.get('locale')}")
    if accent_value in ENGLISH_LABEL_VALUES:
        reasons.append(f"accent={voice.get('accent')}")

    for index, language in enumerate(voice.get("verified_languages") or []):
        if not isinstance(language, dict):
            continue
        language_value = normalize(language.get("language"))
        locale_value = normalize(language.get("locale"))
        accent_value = normalize(language.get("accent"))

        if language_value in ENGLISH_LANGUAGE_VALUES:
            reasons.append(f"verified_languages[{index}].language={language.get('language')}")
        if locale_value == "en" or locale_value.startswith(("en-", "en_")):
            reasons.append(f"verified_languages[{index}].locale={language.get('locale')}")
        if accent_value in ENGLISH_LABEL_VALUES:
            reasons.append(f"verified_languages[{index}].accent={language.get('accent')}")

    for label_source, labels in collect_label_sources(voice):
        for key, value in labels.items():
            normalized_key = normalize(key)
            normalized_value = normalize(value)
            if normalized_key == "language" and normalized_value in ENGLISH_LANGUAGE_VALUES:
                reasons.append(f"{label_source}.{key}={value}")
            if normalized_key == "accent" and normalized_value in ENGLISH_LABEL_VALUES:
                reasons.append(f"{label_source}.{key}={value}")

    return sorted(set(reasons))


def voice_language_hints(voice: dict[str, Any]) -> list[str]:
    hints: list[str] = []
    hints.extend(
        str(voice.get(key))
        for key in ("language", "locale", "accent")
        if voice.get(key)
    )
    for language in voice.get("verified_languages") or []:
        if isinstance(language, dict):
            hints.extend(
                str(language.get(key))
                for key in ("language", "locale", "accent")
                if language.get(key)
            )
    for _, labels in collect_label_sources(voice):
        for key in ("language", "accent"):
            if labels.get(key):
                hints.append(str(labels[key]))
    return hints


def collect_labels(voice: dict[str, Any]) -> dict[str, Any]:
    labels: dict[str, Any] = {}
    for _, source_labels in collect_label_sources(voice):
        labels.update(source_labels)
    return labels


def collect_label_sources(voice: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    sources: list[tuple[str, dict[str, Any]]] = []
    direct_labels = voice.get("labels")
    if isinstance(direct_labels, dict):
        sources.append(("labels", direct_labels))

    sharing = voice.get("sharing")
    if isinstance(sharing, dict) and isinstance(sharing.get("labels"), dict):
        sources.append(("sharing.labels", sharing["labels"]))

    return sources


def normalize(value: object) -> str:
    return " ".join(str(value or "").casefold().replace("_", "-").split()).strip()


if __name__ == "__main__":
    raise SystemExit(main())
