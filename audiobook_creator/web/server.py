from __future__ import annotations

from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
import argparse
import io
import json
import mimetypes
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
import zipfile

from audiobook_creator.elevenlabs_api import (
    API_BASE_URL,
    DEFAULT_MAX_CHARS_PER_REQUEST,
    DEFAULT_MODEL_ID,
    ElevenLabsError,
    load_env_file,
)
from audiobook_creator.web.ai_runtime import (
    DEFAULT_OPENAI_MODEL,
    DEFAULT_OPENAI_TIMEOUT_SECONDS,
    AiRuntimeError,
    process_chapter_with_ai,
)
from audiobook_creator.web.jobs import GenerationManager
from audiobook_creator.web.store import (
    DEFAULT_DATA_DIR,
    NotFoundError,
    ProjectStore,
    safe_segment,
    sorted_chapters,
)


PROJECT_ROOT = Path(__file__).resolve().parents[2]
STATIC_DIR = Path(__file__).resolve().parent / "static"
DEFAULT_PORT = 8765


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the Audiobook Creator local web app.")
    parser.add_argument("--host", default="127.0.0.1", help="Host to bind. Default: 127.0.0.1")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"Port. Default: {DEFAULT_PORT}")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help=f"Project data directory. Default: {DEFAULT_DATA_DIR}",
    )
    args = parser.parse_args(argv)

    store = ProjectStore(args.data_dir)
    jobs = GenerationManager(store, project_root=PROJECT_ROOT)
    handler = make_handler(store, jobs)
    server = ThreadingHTTPServer((args.host, args.port), handler)
    safe_print(f"Audiobook Creator web app running at http://{args.host}:{args.port}")
    safe_print(f"Project data: {store.root.resolve()}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        safe_print("\nStopping Audiobook Creator web app.")
    finally:
        server.server_close()
    return 0


def make_handler(store: ProjectStore, jobs: GenerationManager) -> type[SimpleHTTPRequestHandler]:
    class AudiobookCreatorHandler(SimpleHTTPRequestHandler):
        server_version = "AudiobookCreatorWeb/0.1"

        def do_GET(self) -> None:
            self.dispatch("GET")

        def do_POST(self) -> None:
            self.dispatch("POST")

        def do_PATCH(self) -> None:
            self.dispatch("PATCH")

        def do_DELETE(self) -> None:
            self.dispatch("DELETE")

        def do_OPTIONS(self) -> None:
            self.send_response(HTTPStatus.NO_CONTENT)
            self.send_default_headers()
            self.end_headers()

        def dispatch(self, method: str) -> None:
            parsed = urllib.parse.urlparse(self.path)
            segments = path_segments(parsed.path)
            try:
                if segments and segments[0] == "api":
                    self.handle_api(method, segments[1:], parsed)
                    return
                if segments and segments[0] == "media":
                    self.serve_media(segments[1:])
                    return
                self.serve_static(parsed.path)
            except NotFoundError as exc:
                self.send_json({"error": str(exc)}, status=HTTPStatus.NOT_FOUND)
            except AiRuntimeError as exc:
                self.send_json({"error": str(exc)}, status=HTTPStatus.BAD_GATEWAY)
            except ValueError as exc:
                self.send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            except Exception as exc:
                self.send_json({"error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

        def handle_api(
            self,
            method: str,
            segments: list[str],
            parsed: urllib.parse.ParseResult,
        ) -> None:
            if method == "GET" and segments == ["books"]:
                self.send_json({"books": store.list_books()})
                return

            if method == "GET" and segments == ["settings"]:
                self.send_json({"settings": load_app_settings(store)})
                return

            if method == "POST" and segments == ["settings"]:
                self.send_json({"settings": save_app_settings(self.read_json_body(), store)})
                return

            if method == "POST" and segments == ["settings", "check"]:
                body = self.read_json_body()
                self.send_json({"check": check_api_connection(str(body.get("provider") or ""))})
                return

            if method == "GET" and segments == ["backup"]:
                archive_name, data = create_projects_backup_zip(store)
                self.send_bytes(
                    data,
                    content_type="application/zip",
                    filename=archive_name,
                )
                return

            if method == "POST" and segments == ["books"]:
                body = self.read_json_body()
                book = store.create_book(str(body.get("title") or "Untitled Book"))
                self.send_json({"book": book}, status=HTTPStatus.CREATED)
                return

            if method == "GET" and segments == ["voices"]:
                query = urllib.parse.parse_qs(parsed.query)
                search = first_query_value(query, "q")
                limit = int(first_query_value(query, "limit") or "80")
                page_token = first_query_value(query, "page_token")
                source = first_query_value(query, "source") or "library"
                self.send_json(
                    load_voice_catalog_response(
                        search=search,
                        limit=limit,
                        page_token=page_token,
                        source=source,
                    )
                )
                return

            if method == "GET" and segments == ["default-chapter-voices"]:
                self.send_json({"characters": load_chapter_voice_entries(PROJECT_ROOT / "chapter_voices.json")})
                return

            if method == "GET" and len(segments) == 2 and segments[0] == "jobs":
                _, generation = store.find_generation_by_id(segments[1])
                self.send_json({"job": generation})
                return

            if len(segments) >= 2 and segments[0] == "books":
                self.handle_book_api(method, segments[1:])
                return

            raise NotFoundError("API route was not found.")

        def handle_book_api(self, method: str, segments: list[str]) -> None:
            book_id = segments[0]

            if method == "GET" and len(segments) == 1:
                self.send_json({"book": store.get_book(book_id)})
                return

            if method == "PATCH" and len(segments) == 1:
                self.send_json({"book": store.update_book(book_id, self.read_json_body())})
                return

            if method == "DELETE" and len(segments) == 1:
                store.delete_book(book_id)
                self.send_json({"ok": True})
                return

            if method == "GET" and segments[1:] == ["export"]:
                archive_name, data = create_book_export_zip(store, book_id)
                self.send_bytes(
                    data,
                    content_type="application/zip",
                    filename=archive_name,
                )
                return

            if method == "POST" and segments[1:] == ["chapters"]:
                body = self.read_json_body()
                chapter = store.create_chapter(
                    book_id,
                    str(body.get("title") or ""),
                    str(body.get("text") or ""),
                )
                self.send_json({"chapter": chapter, "book": store.get_book(book_id)}, status=HTTPStatus.CREATED)
                return

            if method == "POST" and segments[1:] == ["characters"]:
                character = store.upsert_character(book_id, self.read_json_body())
                self.send_json({"character": character, "book": store.get_book(book_id)})
                return

            if method == "POST" and segments[1:] == ["characters", "merge"]:
                body = self.read_json_body()
                book = store.merge_characters(
                    book_id,
                    source_name=str(body.get("source") or ""),
                    target_name=str(body.get("target") or ""),
                )
                self.send_json({"book": book})
                return

            if method == "POST" and segments[1:] == ["characters", "delete"]:
                body = self.read_json_body()
                book = store.delete_character(book_id, str(body.get("name") or ""))
                self.send_json({"book": book})
                return

            if method == "POST" and segments[1:] == ["import-default-voices"]:
                entries = load_chapter_voice_entries(PROJECT_ROOT / "chapter_voices.json")
                imported = store.import_characters(book_id, entries)
                self.send_json({"characters": imported, "book": store.get_book(book_id)})
                return

            if len(segments) >= 3 and segments[1] == "chapters":
                chapter_id = segments[2]
                suffix = segments[3:]

                if method == "PATCH" and not suffix:
                    chapter = store.update_chapter(book_id, chapter_id, self.read_json_body())
                    self.send_json({"chapter": chapter, "book": store.get_book(book_id)})
                    return

                if method == "DELETE" and not suffix:
                    store.delete_chapter(book_id, chapter_id)
                    self.send_json({"ok": True, "book": store.get_book(book_id)})
                    return

                if method == "POST" and suffix == ["analyze"]:
                    body = self.read_json_body()
                    max_chars = int(body.get("max_chars") or DEFAULT_MAX_CHARS_PER_REQUEST)
                    model_id = str(body.get("model_id") or DEFAULT_MODEL_ID)
                    self.send_json({"analysis": jobs.analyze(book_id, chapter_id, max_chars=max_chars, model_id=model_id)})
                    return

                if method == "POST" and suffix == ["ai-process"]:
                    result = process_chapter_with_ai(
                        store,
                        book_id=book_id,
                        chapter_id=chapter_id,
                        voice_catalog=load_voice_catalog(limit=300),
                    )
                    self.send_json(result)
                    return

                if method == "POST" and suffix == ["generate"]:
                    body = self.read_json_body()
                    job = jobs.start_generation(
                        book_id,
                        chapter_id,
                        model_id=str(body.get("model_id") or DEFAULT_MODEL_ID),
                        language_code=clean_optional_string(body.get("language_code")),
                        delivery_profile=str(body.get("delivery_profile") or "expressive"),
                        max_chars=int(body.get("max_chars") or DEFAULT_MAX_CHARS_PER_REQUEST),
                        seed=clean_optional_int(body.get("seed")),
                        delay_seconds=float(body.get("delay_seconds") or 0),
                    )
                    self.send_json({"job": job}, status=HTTPStatus.ACCEPTED)
                    return

            raise NotFoundError("Book API route was not found.")

        def read_json_body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length") or "0")
            if length <= 0:
                return {}
            raw_body = self.rfile.read(length).decode("utf-8")
            data = json.loads(raw_body)
            if not isinstance(data, dict):
                raise ValueError("JSON request body must be an object.")
            return data

        def send_json(self, payload: dict[str, Any], *, status: HTTPStatus = HTTPStatus.OK) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_default_headers(content_type="application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def send_bytes(
            self,
            data: bytes,
            *,
            content_type: str,
            filename: str | None = None,
            status: HTTPStatus = HTTPStatus.OK,
        ) -> None:
            self.send_response(status)
            self.send_default_headers(content_type=content_type)
            if filename:
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def send_default_headers(self, *, content_type: str | None = None) -> None:
            if content_type:
                self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")

        def serve_static(self, request_path: str) -> None:
            relative = request_path.strip("/") or "index.html"
            if relative.endswith("/"):
                relative += "index.html"
            path = safe_child_path(STATIC_DIR, relative)
            if not path.exists() or path.is_dir():
                path = STATIC_DIR / "index.html"
            self.serve_file(path)

        def serve_media(self, segments: list[str]) -> None:
            if not segments:
                raise NotFoundError("Media file was not found.")
            relative = "/".join(segments)
            path = safe_child_path(store.root, relative)
            if not path.exists() or path.is_dir():
                raise NotFoundError("Media file was not found.")
            self.serve_file(path)

        def serve_file(self, path: Path) -> None:
            data = path.read_bytes()
            content_type = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
            self.send_response(HTTPStatus.OK)
            self.send_default_headers(content_type=content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format: str, *args: object) -> None:
            safe_print(f"{self.address_string()} - {format % args}")

    return AudiobookCreatorHandler


def load_voice_catalog(*, search: str | None = None, limit: int = 80) -> list[dict[str, Any]]:
    return load_local_voice_catalog_response(search=search, limit=limit)["voices"]


def load_voice_catalog_response(
    *,
    search: str | None = None,
    limit: int = 80,
    page_token: str | None = None,
    source: str = "library",
) -> dict[str, Any]:
    try:
        if source == "v2":
            return load_live_voice_catalog_response(search=search, limit=limit, page_token=page_token)
        return load_shared_voice_catalog_response(search=search, limit=limit, page_token=page_token)
    except ElevenLabsError as exc:
        fallback = load_local_voice_catalog_response(search=search, limit=limit)
        fallback["catalog"]["live_error"] = str(exc)
        fallback["catalog"]["source"] = f"{fallback['catalog']['source']} fallback"
        return fallback


def load_shared_voice_catalog_response(
    *,
    search: str | None = None,
    limit: int = 80,
    page_token: str | None = None,
) -> dict[str, Any]:
    limit = max(1, min(limit, 100))
    load_env_file(PROJECT_ROOT / ".env")
    api_key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    if not api_key:
        raise ElevenLabsError("Missing ELEVENLABS_API_KEY.")

    try:
        page_number = max(0, int(page_token or "0"))
    except ValueError:
        page_number = 0

    params: dict[str, str] = {
        "page_size": str(limit),
        "page": str(page_number),
        "language": "en",
    }
    if search:
        params["search"] = search

    url = f"{API_BASE_URL}/v1/shared-voices?{urllib.parse.urlencode(params)}"
    data = get_elevenlabs_json(url, api_key=api_key)
    voices = normalize_voice_entries(data)
    total_count = data.get("total_count")
    has_more = bool(data.get("has_more"))
    return {
        "voices": voices,
        "catalog": {
            "path": "live ElevenLabs API",
            "source": "voice library",
            "source_url": f"{API_BASE_URL}/v1/shared-voices",
            "count": total_count if isinstance(total_count, int) else "",
            "total_available_voices": total_count if isinstance(total_count, int) else "",
            "matched_count": total_count if isinstance(total_count, int) else "",
            "result_count": len(voices),
            "has_more": has_more,
            "next_page_token": str(page_number + 1) if has_more else "",
            "page": page_number,
            "page_size": limit,
            "search": search or "",
        },
    }


def load_live_voice_catalog_response(
    *,
    search: str | None = None,
    limit: int = 80,
    page_token: str | None = None,
) -> dict[str, Any]:
    limit = max(1, min(limit, 100))
    load_env_file(PROJECT_ROOT / ".env")
    api_key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    if not api_key:
        raise ElevenLabsError("Missing ELEVENLABS_API_KEY.")

    params: dict[str, str] = {
        "page_size": str(limit),
        "include_total_count": "true",
    }
    if search:
        params["search"] = search
    if page_token:
        params["next_page_token"] = page_token

    url = f"{API_BASE_URL}/v2/voices?{urllib.parse.urlencode(params)}"
    data = get_elevenlabs_json(url, api_key=api_key)
    voices = normalize_voice_entries(data)
    total_count = data.get("total_count")
    if not isinstance(total_count, int):
        total_count = len(voices)

    return {
        "voices": voices,
        "catalog": {
            "path": "live ElevenLabs API",
            "source": "v2 live",
            "source_url": f"{API_BASE_URL}/v2/voices",
            "count": total_count,
            "total_available_voices": total_count,
            "matched_count": total_count,
            "result_count": len(voices),
            "has_more": bool(data.get("has_more")),
            "next_page_token": data.get("next_page_token") or "",
            "page_size": limit,
            "search": search or "",
        },
    }


def get_elevenlabs_json(url: str, *, api_key: str) -> dict[str, Any]:
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "xi-api-key": api_key},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        error_body = exc.read().decode("utf-8", errors="replace").strip()
        raise ElevenLabsError(
            f"ElevenLabs API returned HTTP {exc.code}: {error_body or exc.reason}"
        ) from exc
    except urllib.error.URLError as exc:
        raise ElevenLabsError(f"Could not reach ElevenLabs API: {exc.reason}") from exc
    except ValueError as exc:
        raise ElevenLabsError("ElevenLabs response was not valid JSON.") from exc

    if not isinstance(data, dict):
        raise ElevenLabsError("ElevenLabs response was not a JSON object.")
    return data


def load_local_voice_catalog_response(*, search: str | None = None, limit: int = 80) -> dict[str, Any]:
    limit = max(1, min(limit, 300))
    catalog_path = PROJECT_ROOT / "english_voices.json"
    if not catalog_path.exists():
        catalog_path = PROJECT_ROOT / "chapter_voices.json"

    data = json.loads(catalog_path.read_text(encoding="utf-8"))
    entries = normalize_voice_entries(data)
    catalog = build_voice_catalog_metadata(data, catalog_path, len(entries))
    if search:
        terms = search.casefold().split()
        entries = [
            entry
            for entry in entries
            if all(term in " ".join(str(value or "").casefold() for value in entry.values()) for term in terms)
        ]
    voices = entries[:limit]
    catalog["matched_count"] = len(entries)
    catalog["result_count"] = len(voices)
    return {"voices": voices, "catalog": catalog}


def build_voice_catalog_metadata(data: Any, path: Path, entry_count: int) -> dict[str, Any]:
    if not isinstance(data, dict):
        return {
            "path": path.name,
            "source": "chapter_voices",
            "source_url": "",
            "count": entry_count,
            "total_available_voices": entry_count,
            "generated_at": "",
        }

    return {
        "path": path.name,
        "source": data.get("source") or "custom",
        "source_url": data.get("source_url") or "",
        "count": data.get("count") if isinstance(data.get("count"), int) else entry_count,
        "total_available_voices": data.get("total_available_voices") or entry_count,
        "generated_at": data.get("generated_at") or "",
        "include_unlabeled": bool(data.get("include_unlabeled")),
    }


def load_chapter_voice_entries(path: Path) -> list[dict[str, Any]]:
    return [
        {
            "name": entry["name"],
            "voice": entry["voice"],
            "id": entry["id"],
        }
        for entry in load_voice_entries(path)
        if entry.get("name") and entry.get("id")
    ]


def load_voice_entries(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return normalize_voice_entries(data)


def load_app_settings(store: ProjectStore | None = None) -> dict[str, Any]:
    env_values = read_env_values(PROJECT_ROOT / ".env")
    elevenlabs_key = env_values.get("ELEVENLABS_API_KEY") or os.environ.get("ELEVENLABS_API_KEY", "")
    openai_key = env_values.get("OPENAI_API_KEY") or os.environ.get("OPENAI_API_KEY", "")
    settings = {
        "elevenlabs_api_key_configured": bool(str(elevenlabs_key).strip()),
        "openai_api_key_configured": bool(str(openai_key).strip()),
        "openai_model": env_values.get("OPENAI_MODEL") or os.environ.get("OPENAI_MODEL", DEFAULT_OPENAI_MODEL),
        "openai_reasoning_effort": env_values.get("OPENAI_REASONING_EFFORT") or os.environ.get("OPENAI_REASONING_EFFORT", ""),
        "openai_timeout_seconds": env_values.get("OPENAI_TIMEOUT_SECONDS")
        or os.environ.get("OPENAI_TIMEOUT_SECONDS", str(DEFAULT_OPENAI_TIMEOUT_SECONDS)),
        "project_root": str(PROJECT_ROOT),
    }
    if store is not None:
        settings["data_dir"] = str(store.root.resolve())
    return settings


def save_app_settings(payload: dict[str, Any], store: ProjectStore | None = None) -> dict[str, Any]:
    updates: dict[str, str] = {}
    key_fields = {
        "elevenlabs_api_key": "ELEVENLABS_API_KEY",
        "openai_api_key": "OPENAI_API_KEY",
    }
    for field, env_key in key_fields.items():
        value = str(payload.get(field) or "").strip()
        if value:
            updates[env_key] = value

    model = str(payload.get("openai_model") or "").strip()
    if model:
        updates["OPENAI_MODEL"] = model

    reasoning = str(payload.get("openai_reasoning_effort") or "").strip()
    if reasoning:
        if reasoning not in {"low", "medium", "high", "xhigh"}:
            raise ValueError("OpenAI reasoning effort must be low, medium, high, or xhigh.")
        updates["OPENAI_REASONING_EFFORT"] = reasoning
    elif "openai_reasoning_effort" in payload:
        updates["OPENAI_REASONING_EFFORT"] = ""

    timeout = str(payload.get("openai_timeout_seconds") or "").strip()
    if timeout:
        timeout_int = int(timeout)
        if timeout_int < 30:
            raise ValueError("OpenAI timeout must be at least 30 seconds.")
        updates["OPENAI_TIMEOUT_SECONDS"] = str(timeout_int)

    write_env_updates(PROJECT_ROOT / ".env", updates)
    for key, value in updates.items():
        if value:
            os.environ[key] = value
        else:
            os.environ.pop(key, None)
    return load_app_settings(store)


def check_api_connection(provider: str) -> dict[str, Any]:
    provider = provider.strip().lower()
    if provider == "openai":
        return check_openai_connection()
    if provider in {"elevenlabs", "eleven_labs", "eleven"}:
        return check_elevenlabs_connection()
    raise ValueError("Provider must be openai or elevenlabs.")


def check_openai_connection() -> dict[str, Any]:
    api_key = configured_secret("OPENAI_API_KEY")
    if not api_key:
        return {"provider": "openai", "ok": False, "message": "OpenAI API key is missing."}

    request = urllib.request.Request(
        "https://api.openai.com/v1/models",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json",
        },
        method="GET",
    )
    return run_connection_check("openai", request, "OpenAI connection is working.")


def check_elevenlabs_connection() -> dict[str, Any]:
    api_key = configured_secret("ELEVENLABS_API_KEY")
    if not api_key:
        return {"provider": "elevenlabs", "ok": False, "message": "ElevenLabs API key is missing."}

    request = urllib.request.Request(
        f"{API_BASE_URL}/v1/models",
        headers={
            "xi-api-key": api_key,
            "Accept": "application/json",
        },
        method="GET",
    )
    return run_connection_check("elevenlabs", request, "ElevenLabs connection is working.")


def run_connection_check(provider: str, request: urllib.request.Request, success_message: str) -> dict[str, Any]:
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            response.read(2048)
        return {"provider": provider, "ok": True, "message": success_message}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace").strip()
        if provider == "elevenlabs" and is_elevenlabs_scoped_key_permission_error(body):
            return {
                "provider": provider,
                "ok": True,
                "warning": True,
                "message": (
                    "ElevenLabs key is valid, but this scoped key cannot read account metadata. "
                    "Audio generation can still work if Text to Speech permissions are enabled."
                ),
            }
        return {
            "provider": provider,
            "ok": False,
            "message": f"{provider_display_name(provider)} returned HTTP {exc.code}: {body or exc.reason}",
        }
    except urllib.error.URLError as exc:
        return {
            "provider": provider,
            "ok": False,
            "message": f"Could not reach {provider_display_name(provider)}: {exc.reason}",
        }


def provider_display_name(provider: str) -> str:
    return "OpenAI" if provider == "openai" else "ElevenLabs"


def is_elevenlabs_scoped_key_permission_error(body: str) -> bool:
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return False
    detail = data.get("detail") if isinstance(data, dict) else None
    if not isinstance(detail, dict):
        return False
    return detail.get("status") == "missing_permissions"


def configured_secret(name: str) -> str:
    env_values = read_env_values(PROJECT_ROOT / ".env")
    return str(env_values.get(name) or os.environ.get(name, "")).strip()


def create_book_export_zip(store: ProjectStore, book_id: str) -> tuple[str, bytes]:
    book = store.get_book(book_id)
    archive_root = safe_archive_name(book.get("title") or book_id)
    archive_name = f"{archive_root}-export.zip"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("book.json", json.dumps(book, ensure_ascii=False, indent=2) + "\n")
        archive.writestr(
            "chapter_voices.json",
            json.dumps(book_characters_export(book), ensure_ascii=False, indent=2) + "\n",
        )
        archive.writestr("README.txt", build_book_export_readme(book))

        chapter_lookup = {chapter.get("id"): chapter for chapter in book.get("chapters", [])}
        for index, chapter in enumerate(sorted_chapters(book), start=1):
            chapter_name = numbered_file_name(index, chapter.get("title") or "Chapter", ".txt")
            archive.writestr(f"scripts/{chapter_name}", str(chapter.get("text") or ""))

        for generation in book.get("generations", []):
            if generation.get("status") != "completed" or not generation.get("audio_path"):
                continue
            audio_path = safe_child_path(store.root, str(generation.get("audio_path") or ""))
            if not audio_path.exists() or audio_path.is_dir():
                continue
            chapter = chapter_lookup.get(generation.get("chapter_id")) or {}
            chapter_index = chapter_order_index(book, str(generation.get("chapter_id") or ""))
            stem = numbered_file_name(chapter_index, chapter.get("title") or "Chapter", "")
            archive.write(audio_path, f"audio/{stem}-{safe_archive_name(generation.get('id') or 'audio')}.mp3")

    return archive_name, buffer.getvalue()


def create_projects_backup_zip(store: ProjectStore) -> tuple[str, bytes]:
    archive_name = f"audiobook-creator-backup-{safe_archive_name(utc_date_stamp())}.zip"
    buffer = io.BytesIO()
    root = store.root.resolve()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "README.txt",
            "Audiobook Creator local project backup.\n"
            "This archive contains project JSON and generated audio only. API keys are not included.\n",
        )
        if root.exists():
            for path in sorted(root.rglob("*")):
                if not path.is_file() or path.suffix == ".tmp":
                    continue
                archive.write(path, f"web_data/{path.relative_to(root).as_posix()}")
    return archive_name, buffer.getvalue()


def build_book_export_readme(book: dict[str, Any]) -> str:
    return (
        f"Audiobook Creator export\n"
        f"Title: {book.get('title') or 'Untitled Book'}\n"
        f"Chapters: {len(book.get('chapters', []))}\n"
        f"Characters: {len(book.get('characters', []))}\n\n"
        "Contents:\n"
        "- book.json: full local project data\n"
        "- chapter_voices.json: character-to-voice assignments\n"
        "- scripts/: formatted chapter scripts\n"
        "- audio/: completed generated audio files\n"
    )


def book_characters_export(book: dict[str, Any]) -> list[dict[str, str]]:
    return [
        {
            "name": str(character.get("name") or ""),
            "voice": str(character.get("voice") or ""),
            "id": str(character.get("id") or ""),
        }
        for character in book.get("characters", [])
    ]


def chapter_order_index(book: dict[str, Any], chapter_id: str) -> int:
    for index, chapter in enumerate(sorted_chapters(book), start=1):
        if chapter.get("id") == chapter_id:
            return index
    return 0


def numbered_file_name(index: int, title: str, suffix: str) -> str:
    prefix = f"{max(index, 0):02d}" if index else "00"
    return f"{prefix}-{safe_archive_name(title)}{suffix}"


def safe_archive_name(value: object) -> str:
    cleaned = safe_segment(str(value or "").strip())[:80].strip("._-")
    return cleaned or "book"


def utc_date_stamp() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")


def read_env_values(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def write_env_updates(path: Path, updates: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    remaining = dict(updates)
    output: list[str] = []
    for raw_line in lines:
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#") or "=" not in raw_line:
            output.append(raw_line)
            continue
        key = raw_line.split("=", 1)[0].strip()
        if key in remaining:
            value = remaining.pop(key)
            if value:
                output.append(f"{key}={format_env_value(value)}")
            continue
        output.append(raw_line)

    for key, value in remaining.items():
        if value:
            output.append(f"{key}={format_env_value(value)}")

    path.write_text("\n".join(output).rstrip() + "\n", encoding="utf-8")


def format_env_value(value: str) -> str:
    if any(character.isspace() for character in value) or "#" in value:
        return json.dumps(value)
    return value


def normalize_voice_entries(data: Any) -> list[dict[str, Any]]:
    raw_entries = data.get("voices", data) if isinstance(data, dict) else data
    if not isinstance(raw_entries, list):
        return []

    entries: list[dict[str, Any]] = []
    for raw in raw_entries:
        if not isinstance(raw, dict):
            continue
        labels = raw.get("labels") if isinstance(raw.get("labels"), dict) else {}
        sharing = raw.get("sharing") if isinstance(raw.get("sharing"), dict) else {}
        sharing_labels = (
            sharing.get("labels")
            if isinstance(sharing.get("labels"), dict)
            else {}
        )
        merged_labels = {**sharing_labels, **labels}
        voice_id = str(raw.get("id") or raw.get("voice_id") or "").strip()
        name = str(
            raw.get("name")
            or raw.get("voice")
            or raw.get("voice name")
            or sharing.get("name")
            or ""
        ).strip()
        voice_name = str(
            raw.get("voice")
            or raw.get("voice name")
            or raw.get("name")
            or sharing.get("name")
            or ""
        ).strip()
        if not voice_id:
            continue
        entries.append(
            {
                "name": name,
                "voice": voice_name,
                "id": voice_id,
                "description": raw.get("description") or sharing.get("description") or "",
                "preview_url": raw.get("preview_url") or "",
                "labels": merged_labels,
                "accent": raw.get("accent") or merged_labels.get("accent", ""),
                "gender": raw.get("gender") or merged_labels.get("gender", ""),
                "age": raw.get("age") or merged_labels.get("age", ""),
                "category": raw.get("category") or sharing.get("category") or "",
                "rate": raw.get("rate"),
                "fiat_rate": raw.get("fiat_rate"),
                "free_users_allowed": raw.get("free_users_allowed"),
                "is_legacy": bool(raw.get("is_legacy")),
            }
        )
    entries.sort(key=lambda item: str(item.get("voice") or item.get("name") or "").casefold())
    return entries


def path_segments(path: str) -> list[str]:
    return [urllib.parse.unquote(segment) for segment in path.strip("/").split("/") if segment]


def first_query_value(query: dict[str, list[str]], name: str) -> str | None:
    values = query.get(name)
    return values[0] if values else None


def clean_optional_string(value: object) -> str | None:
    text = str(value or "").strip()
    return text or None


def clean_optional_int(value: object) -> int | None:
    if value in (None, ""):
        return None
    return int(value)


def safe_child_path(root: Path, relative: str) -> Path:
    root_resolved = root.resolve()
    path = (root_resolved / relative).resolve()
    if root_resolved != path and root_resolved not in path.parents:
        raise ValueError("Invalid path.")
    return path


def safe_print(message: str) -> None:
    if sys.stdout is None:
        return
    try:
        print(message)
    except OSError:
        return


if __name__ == "__main__":
    raise SystemExit(main())
