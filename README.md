# Audiobook Creator

Create a narrated audio file from a chapter text file where each line starts with a character tag:

```text
[Narrator] The hallway held its breath.
[Alice] [softly] Did you hear that?
[Bob] I heard something.
```

The app sends character/text pairs to ElevenLabs Text to Dialogue and writes the returned audio to disk.

## Setup

1. Activate the virtual environment:

   ```powershell
   .\.venv\Scripts\Activate.ps1
   ```

2. Add your API keys:

   ```powershell
   Copy-Item .env.example .env
   ```

   Then edit `.env` and set:

   ```text
   ELEVENLABS_API_KEY=your_api_key_here
   OPENAI_API_KEY=your_openai_api_key_here
   ```

3. Create `chapter_voices.json`. Use the included file as a starting point:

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

   The `name` values must exactly match the names in your chapter file. The `voice` field is for humans; the app sends the `id` to ElevenLabs.

## Usage

Run the local web app:

```powershell
python -m audiobook_creator.web
```

On Windows, you can also double-click:

```text
run_audiobook_creator.cmd
```

Then open:

```text
http://127.0.0.1:8765
```

The web app supports multiple books, chapters, a built-in editor, per-book character voice assignments, voice export, chapter validation, pre-generation cost estimates, background MP3 generation, per-chapter audio history, project export, backups, and audio playback. Project data and generated audio are stored under `web_data/`.

The Voice Library panel searches the public English ElevenLabs Voice Library live with pagination. The source dropdown can switch to ElevenLabs `/v2/voices` for voices already available in your account. If the live API cannot be reached, the app falls back to the local `english_voices.json` catalog.

Cost estimates use ElevenLabs API pricing for Text to Speech: `$0.10` per 1K characters for Multilingual v2/v3 and `$0.05` per 1K characters for Flash/Turbo. Public Voice Library custom rates are applied when the selected voice exposes a `rate` multiplier.

Audio generation uses the ElevenLabs v3 model with the `Expressive` delivery profile by default.

The built-in AI flow can process raw chapter text into speaker-tagged TTS text and update the book cast. The `Process Text` button automatically calls the OpenAI Responses API with `OPENAI_API_KEY` and applies the structured JSON output. The AI pass preserves paragraph blocks and may add restrained ElevenLabs v3 performance tags such as `[softly]`, `[tense]`, or `[sigh]` when the chapter text supports them.

List the characters found in a chapter:

```powershell
python -m audiobook_creator characters sample_chapter.txt
```

Validate the chapter and show the planned ElevenLabs requests without generating audio:

```powershell
python -m audiobook_creator narrate sample_chapter.txt --dry-run
```

Generate audio:

```powershell
python -m audiobook_creator narrate sample_chapter.txt --output output\chapter.mp3
```

If the output file already exists, add `--overwrite`.

Export all available English ElevenLabs voices to a JSON file:

```powershell
python scripts\export_english_voices.py --output english_voices.json
```

This reads `ELEVENLABS_API_KEY` from `.env`, fetches every page from ElevenLabs `/v2/voices`, filters English voices, and writes voice IDs, names, descriptions, labels, preview URLs, usage metadata, and verified languages.

To use the older shared Voice Library endpoint instead:

```powershell
python scripts\export_english_voices.py --source shared --output english_shared_voices.json
```

Some ElevenLabs voices can speak English even when they do not include explicit language metadata. To include those unlabeled voices too:

```powershell
python scripts\export_english_voices.py --output english_voices.json --include-unlabeled
```

## Chapter Format

Each spoken block starts with `[character]` followed by the text:

```text
[Narrator] This is narration.
[Alice] This is Alice speaking.
```

Blank lines are ignored. A non-empty line without a character tag continues the previous character's text:

```text
[Narrator] This sentence starts here
and continues here.
```

ElevenLabs delivery tags can still be used inside the text:

```text
[Alice] [whispering] We should leave.
```

## Notes

- The default output format is `mp3_44100_128`.
- The default model is `eleven_v3`.
- Longer chapters are split into chunks before sending to ElevenLabs. The default chunk size is 1,800 characters to stay below ElevenLabs' 2,000 character guidance for reliable Text to Dialogue requests.
- Text to Dialogue supports up to 10 unique voices per request. The app chunks requests when needed.
- Voice IDs come from your ElevenLabs voice library.
