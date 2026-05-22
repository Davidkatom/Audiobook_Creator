# Audiobook Creator

Audiobook Creator is a local web app and command-line toolkit for turning book chapters into narrated audio with character-specific ElevenLabs voices. It is designed for long-form fiction and audiobook production: paste raw chapter text, let the built-in AI pass identify speakers and format the chapter, review the cast, assign voices, validate cost and missing data, then generate chapter audio.

The app runs locally on your machine. Project files and generated audio stay in `web_data/`, and API keys are stored in `.env`, which is ignored by Git.

## Contents

- [What It Does](#what-it-does)
- [Core Features](#core-features)
- [Requirements](#requirements)
- [Quick Start](#quick-start)
- [Using the Web App](#using-the-web-app)
- [Input Text Format](#input-text-format)
- [Voice Assignment Files](#voice-assignment-files)
- [API Configuration](#api-configuration)
- [Audio Generation and Cost Estimates](#audio-generation-and-cost-estimates)
- [Exports and Backups](#exports-and-backups)
- [Command-Line Usage](#command-line-usage)
- [Voice Catalog Export](#voice-catalog-export)
- [Project Data Layout](#project-data-layout)
- [Testing](#testing)
- [Troubleshooting](#troubleshooting)
- [Security Notes](#security-notes)

## What It Does

Audiobook Creator supports two production paths:

1. Raw chapter workflow
   - Paste an unformatted chapter into the chapter editor.
   - Click `Process Text`.
   - The OpenAI-powered processing pass identifies characters, preserves readable paragraph structure, assigns or reuses voices, and rewrites the chapter into speaker-tagged text.
   - Review the cast and fix any incorrect character splits or voice choices.
   - Generate audio with ElevenLabs.

2. Already-tagged workflow
   - Write or import text where each spoken block starts with `[Character]`.
   - Assign ElevenLabs voice IDs to each character.
   - Validate and generate audio directly.

The generated audio uses ElevenLabs Text to Dialogue so one chapter can contain many speakers while keeping each speaker mapped to a stable voice.

## Core Features

- Local browser-based studio at `http://127.0.0.1:8765`
- Multi-book project management
- Automatic chapter creation when opening a new book
- Built-in chapter text editor
- AI chapter processing through the OpenAI Responses API
- Speaker-tagged output that preserves paragraph blocks instead of tagging every sentence
- Per-book character cast
- Character add, delete, rename, and merge tools
- Merge support rewrites existing tags, for example `[John Smith]` into `[John]`
- Characters present in the current chapter are prioritized visually
- Voice Library panel with live ElevenLabs search and pagination
- Support for ElevenLabs `/v2/voices` and shared Voice Library search
- Local fallback voice catalog from `english_voices.json`
- Per-character voice metadata, including public voice rate multipliers when available
- Validation before generation
- Pre-generation cost estimate
- Per-chapter generation history
- Audio playback and download from the chapter screen
- Book-level ZIP export
- Full local project backup
- Settings page for API keys and OpenAI runtime options
- Windows `.cmd` launcher for non-background local running
- CLI tools for tagged text validation and audio generation

## Requirements

- Windows PowerShell or another shell that can run Python
- Python 3.11 or newer recommended
- An ElevenLabs API key with Text to Speech or Text to Dialogue permissions
- An OpenAI API key if you want to use `Process Text`

Runtime dependencies are intentionally minimal. The application currently uses Python's standard library for the web server and API calls.

## Quick Start

From the project root:

```powershell
cd C:\BookProject
```

Create or activate the Python environment:

```powershell
.\.venv\Scripts\Activate.ps1
```

Create your local environment file:

```powershell
Copy-Item .env.example .env
```

Open `.env` and add your keys:

```text
ELEVENLABS_API_KEY=your_elevenlabs_api_key_here
OPENAI_API_KEY=your_openai_api_key_here
OPENAI_MODEL=gpt-5.5
```

Run the web app:

```powershell
python -m audiobook_creator.web
```

Then open:

```text
http://127.0.0.1:8765
```

On Windows, you can also run the foreground launcher:

```text
run_audiobook_creator.cmd
```

The launcher starts the server in the terminal window and keeps it visible. Close it with `Ctrl+C` or by closing the terminal.

## Using the Web App

### 1. Create or open a book

The main dashboard shows all local books. Create a new book, rename it, delete it, or export it from the book card. When you open a new book, the app creates a first chapter automatically so you can start writing immediately.

### 2. Add chapter text

In the chapter screen, use the `Input` view to paste raw book text. This text does not need speaker tags yet.

Click `Process Text` to run the AI processing step. The app sends the chapter text, existing book cast, and a compact voice catalog to OpenAI. The response updates:

- the chapter text
- the book's character list
- new voice assignments where possible
- warnings from the AI pass

### 3. Review text and cast

Switch to `Review` to inspect the formatted text. Every paragraph or dialogue block should start with a speaker tag:

```text
[Narrator] The room had gone quiet.

[Alice] I heard something outside.

[Narrator] Marcus turned toward the window.
```

Consecutive narration can stay in one tagged paragraph. The parser also accepts continuation lines inside the same block, so the text can remain readable.

### 4. Fix characters

Use the character tools when the AI splits one character into multiple names. For example, if the cast contains both `Marcus` and `Marcus Hale`, merge one into the other. The merge operation also rewrites chapter tags in the text.

You can also manually add or remove characters. When you assign a voice manually, the assignment is saved to the book immediately.

### 5. Assign voices

Use the Voice Library panel under the character list. Search for an ElevenLabs voice, preview metadata, and assign it to a character.

The library can read from:

- the shared ElevenLabs Voice Library
- ElevenLabs `/v2/voices`
- local `english_voices.json` fallback data

### 6. Validate and generate

Use validation before generating to catch:

- missing voice IDs
- invalid tagged text
- chunking problems
- estimated cost
- character count
- number of planned ElevenLabs requests

When everything is ready, click `Generate Audio`. The default delivery profile is `Expressive`.

Generations are stored per chapter. Opening Chapter 2 only shows Chapter 2 generations.

## Input Text Format

After processing, chapters should use this format:

```text
[Narrator] This is narration.

[Alice] This is Alice speaking.

[Bob] [quietly] This line includes an ElevenLabs delivery cue.
```

Rules:

- Each paragraph or dialogue block begins with exactly one speaker tag.
- Use `[Narrator]` for narration, scene description, exposition, and unattributed text.
- Use `[Character Name]` for direct dialogue or clearly attributed speech.
- Blank lines separate blocks.
- Non-empty lines without a tag continue the previous speaker block.

Example with continuation lines:

```text
[Narrator] This paragraph starts with a tag.
It can continue on another line without repeating the tag.

[Alice] This starts a new speaker block.
```

The parser reads that as two spoken blocks: one narrator block and one Alice block.

## Voice Assignment Files

The web app stores each book's cast inside its project JSON. The CLI can also use a standalone `chapter_voices.json` file.

Preferred array format:

```json
[
  {
    "name": "Narrator",
    "voice": "George - Warm, Captivating Storyteller",
    "id": "JBFqnCBsd6RMkjVDRZzb"
  },
  {
    "name": "Marcus",
    "voice": "Marcus - authoritative and deep",
    "id": "9FU4l7JpTtyAWCwRwLe8"
  }
]
```

Fields:

- `name`: character name used in `[name]` tags
- `voice`: human-readable voice label shown in the app
- `id`: ElevenLabs voice ID sent to the API

The CLI also supports these compact object formats:

```json
{
  "Narrator": "JBFqnCBsd6RMkjVDRZzb",
  "Marcus": "9FU4l7JpTtyAWCwRwLe8"
}
```

```json
{
  "characters": {
    "Narrator": {
      "voice_id": "JBFqnCBsd6RMkjVDRZzb"
    }
  }
}
```

## API Configuration

API keys can be configured in the web app under `Settings`, or by editing `.env`.

Supported environment values:

```text
ELEVENLABS_API_KEY=your_elevenlabs_api_key_here
OPENAI_API_KEY=your_openai_api_key_here
OPENAI_MODEL=gpt-5.5
OPENAI_REASONING_EFFORT=
OPENAI_TIMEOUT_SECONDS=900
```

### ElevenLabs

Used for:

- voice library search
- account voices from `/v2/voices`
- Text to Dialogue audio generation

The app sends generated dialogue to:

```text
https://api.elevenlabs.io/v1/text-to-dialogue
```

Default audio settings:

- model: `eleven_v3`
- output format: `mp3_44100_128`
- text normalization: `auto`
- max chunk size: `1800` text characters
- delivery profile: `Expressive`

### OpenAI

Used only when you click `Process Text`.

The AI pass uses the OpenAI Responses API and asks for structured JSON containing:

- `characters`
- `tagged_script`
- `warnings`

The prompt is built from:

- current book title
- current chapter title
- current book cast
- available voice catalog
- raw chapter text

The processing step is designed to preserve paragraph structure and avoid a flat line-per-sentence result.

## Audio Generation and Cost Estimates

The app estimates cost before generating audio. Estimates are based on the selected ElevenLabs model and text character count:

| Model family | Estimated price |
| --- | ---: |
| `eleven_v3` | `$0.10` per 1K characters |
| `eleven_multilingual_v2` | `$0.10` per 1K characters |
| `eleven_flash_v2` / `eleven_flash_v2_5` | `$0.05` per 1K characters |
| `eleven_turbo_v2` / `eleven_turbo_v2_5` | `$0.05` per 1K characters |

Public Voice Library voices may expose custom rate multipliers. When available, Audiobook Creator applies those multipliers to the estimate per speaker.

Estimates are not billing guarantees. Final provider billing can differ because of plan rules, custom voice rates, retries, regenerations, or provider-side pricing changes.

## Exports and Backups

### Book export

Book export is available on the book itself from the main dashboard. It creates a ZIP containing:

```text
book.json
chapter_voices.json
README.txt
scripts/
audio/
```

Use this when you want to move or archive one audiobook project.

### Full backup

The Settings page includes a full local project backup. It exports local project JSON and generated audio from `web_data/`.

API keys are not included in exports or backups.

## Command-Line Usage

The CLI works with already-tagged chapter files.

List the characters found in a chapter:

```powershell
python -m audiobook_creator characters sample_chapter.txt
```

Validate a chapter and preview planned ElevenLabs requests:

```powershell
python -m audiobook_creator narrate sample_chapter.txt --dry-run
```

Generate audio:

```powershell
python -m audiobook_creator narrate sample_chapter.txt --output output\chapter.mp3
```

Overwrite an existing output file:

```powershell
python -m audiobook_creator narrate sample_chapter.txt --output output\chapter.mp3 --overwrite
```

Use a custom voice file:

```powershell
python -m audiobook_creator narrate chapter.txt --voices my_chapter_voices.json
```

Useful generation options:

```powershell
python -m audiobook_creator narrate chapter.txt `
  --model-id eleven_v3 `
  --output-format mp3_44100_128 `
  --language-code en `
  --max-chars 1800 `
  --text-normalization auto
```

Run the web server with custom options:

```powershell
python -m audiobook_creator.web --host 127.0.0.1 --port 8765 --data-dir web_data
```

## Voice Catalog Export

Export English voices from ElevenLabs `/v2/voices`:

```powershell
python scripts\export_english_voices.py --output english_voices.json
```

Export from the shared Voice Library endpoint:

```powershell
python scripts\export_english_voices.py --source shared --output english_shared_voices.json
```

Include voices with no explicit language metadata:

```powershell
python scripts\export_english_voices.py --output english_voices.json --include-unlabeled
```

Include raw ElevenLabs response objects for debugging:

```powershell
python scripts\export_english_voices.py --output english_voices_raw.json --include-raw
```

Supported source values:

- `v2`: ElevenLabs `/v2/voices`
- `account`: alias for `v2`
- `shared`: ElevenLabs shared Voice Library endpoint

## Project Data Layout

Tracked source files:

```text
audiobook_creator/
  cli.py
  elevenlabs_api.py
  parser.py
  web/
scripts/
tests/
chapter_voices.json
english_voices.json
sample_chapter.txt
run_audiobook_creator.cmd
```

Local runtime data:

```text
web_data/
  books/
  audio/
```

Ignored local files:

```text
.env
.env.*
.venv/
web_data/
output/
outputs/
*.mp3
*.wav
*.m4a
*.ogg
*.flac
web_server*.log
```

This keeps secrets, generated audio, logs, and local virtual environments out of Git.

## Testing

Run the test suite:

```powershell
python -m unittest discover -v
```

Compile-check the source:

```powershell
python -m compileall audiobook_creator scripts tests
```

The current test coverage includes:

- chapter parsing
- chunking
- voice map loading
- AI response parsing and application
- character merge behavior
- cost estimates
- voice catalog export helpers
- web project store behavior

## Troubleshooting

### `Missing OPENAI_API_KEY`

Add the key in the Settings page or edit `.env`:

```text
OPENAI_API_KEY=your_openai_api_key_here
```

Then retry `Process Text`.

### `Missing ELEVENLABS_API_KEY`

Add the key in Settings or `.env`:

```text
ELEVENLABS_API_KEY=your_elevenlabs_api_key_here
```

Then retry voice search, validation, or generation.

### ElevenLabs returns `missing_permissions` for `user_read`

Some scoped ElevenLabs keys cannot read account metadata. The Settings check treats this as a warning because audio generation can still work if the key has Text to Speech permissions.

If voice search or generation still fails, create or update an ElevenLabs API key with the required voice and Text to Speech permissions.

### Voice Library only shows a limited number of voices

The live Voice Library is paginated. Use search terms, switch sources, or continue loading pages. You can also refresh the local catalog with:

```powershell
python scripts\export_english_voices.py --output english_voices.json
```

### The AI created duplicate characters

Use character merge. Choose the duplicate as the source and the preferred character as the target. The app removes the duplicate cast entry and rewrites matching tags in chapter text.

### Audio generation is more expensive than expected

Check:

- model price (`eleven_v3` and Multilingual v2 are estimated at `$0.10` per 1K characters)
- public voice custom rate multipliers
- whether you regenerated the same chapter multiple times
- whether the chapter text includes extra duplicated content

The estimate modal breaks down cost by speaker when voice metadata is available.

### Generated narration feels flat

Use the default `Expressive` delivery profile, then adjust the text itself:

- keep dialogue in natural paragraphs
- add restrained ElevenLabs cues like `[softly]`, `[tense]`, or `[whispering]`
- avoid tagging every sentence
- make sure the correct character voice is assigned

### The server says a port is already in use

Start on another port:

```powershell
python -m audiobook_creator.web --port 8766
```

### The Windows launcher cannot find Python

The launcher expects:

```text
.venv\Scripts\python.exe
```

Create the environment or run the module directly with your own Python:

```powershell
python -m audiobook_creator.web
```

## Security Notes

- Do not commit `.env`.
- Do not commit generated `web_data/` if it contains private manuscripts or audio.
- API keys are saved locally only.
- Book exports and backups intentionally exclude API keys.
- Before publishing or sharing this repository, review `chapter_voices.json`, `english_voices.json`, and `sample_chapter.txt` for any private data you do not want public.

## License

No license file is currently included. Add a license before distributing this as an open-source project.
