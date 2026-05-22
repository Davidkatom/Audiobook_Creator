# Audiobook Creator

Audiobook Creator is a local web app for turning book chapters into narrated audiobook audio.

You paste chapter text into the editor, use AI to turn it into speaker-tagged text, assign ElevenLabs voices to the characters, and generate an audio file for each chapter.

The app currently requires:

- an **OpenAI API key** for processing raw chapter text into speaker-tagged audiobook text
- an **ElevenLabs API key** for voice search and audio generation

Project data stays on your machine under `web_data/`. API keys are stored in `.env`, which is ignored by Git.

## Features

- Local web app for managing audiobook projects
- Multiple books and chapters
- Built-in chapter editor
- AI text processing with OpenAI
- Character detection and voice assignment
- Character merge tools for duplicate names
- ElevenLabs voice library search
- Per-chapter audio generation history
- Cost estimate before generation
- Book ZIP export
- Optional command-line tools for tagged chapter files

## Install

Clone the repository:

```powershell
git clone https://github.com/Davidkatom/Audiobook_Creator.git
cd Audiobook_Creator
```

Create and activate a Python environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Install requirements:

```powershell
pip install -r requirements.txt
```

Create your local environment file:

```powershell
Copy-Item .env.example .env
```

Edit `.env` and add your API keys:

```text
ELEVENLABS_API_KEY=your_elevenlabs_api_key_here
OPENAI_API_KEY=your_openai_api_key_here
OPENAI_MODEL=gpt-5.5
```

## Run

Start the web app:

```powershell
python -m audiobook_creator.web
```

Then open:

```text
http://127.0.0.1:8765
```

On Windows, you can also double-click:

```text
run_audiobook_creator.cmd
```

That launcher runs the server in a visible terminal window.

## Basic Use

1. Open the app in your browser.
2. Create a book.
3. Open the automatically created chapter.
4. Paste your raw chapter text into the `Input` view.
5. Click `Process Text`.
6. Review the formatted text and character list.
7. Assign or fix voices if needed.
8. Validate the chapter.
9. Click `Generate Audio`.

The AI step rewrites the chapter into this format:

```text
[Narrator] The hallway was silent.

[Alice] Did you hear that?

[Bob] I heard something outside.
```

Each paragraph or dialogue block should start with one speaker tag. The app uses those tags to decide which ElevenLabs voice speaks each block.

## API Keys

### OpenAI

OpenAI is used when you click `Process Text`. It detects characters, preserves chapter structure, assigns voices where possible, and returns formatted speaker-tagged text.

### ElevenLabs

ElevenLabs is used for voice search and audio generation. The default audio model is `eleven_v3`, with the `Expressive` delivery profile.

## Command Line

You can also generate audio from an already-tagged text file:

```powershell
python -m audiobook_creator narrate sample_chapter.txt --output output\chapter.mp3
```

Preview the planned generation without calling ElevenLabs:

```powershell
python -m audiobook_creator narrate sample_chapter.txt --dry-run
```

List characters found in a tagged chapter:

```powershell
python -m audiobook_creator characters sample_chapter.txt
```

## Voice Files

The CLI uses `chapter_voices.json` by default:

```json
[
  {
    "name": "Narrator",
    "voice": "George - Warm, Captivating Storyteller",
    "id": "JBFqnCBsd6RMkjVDRZzb"
  }
]
```

The `name` must match the speaker tag in the chapter text. The `id` is the ElevenLabs voice ID.

## Export Voices

To refresh the local English voice catalog:

```powershell
python scripts\export_english_voices.py --output english_voices.json
```

This uses your ElevenLabs API key from `.env`.

## Data and Privacy

- `.env` is ignored and should not be committed.
- Generated projects and audio are stored in `web_data/`.
- `web_data/` is ignored by Git.
- Book exports do not include API keys.

## Test

Run the test suite:

```powershell
python -m unittest discover -v
```
## Disclaimer
All code is AI-generated
