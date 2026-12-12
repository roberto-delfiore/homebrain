# Voice notes

Everything here runs on your computer. The audio of your voice notes is not sent to a speech service, and the voice that answers is generated locally too.

## What you send

You send a voice note. The bot converts it with ffmpeg, runs whisper.cpp, and hands Claude the text with the prefix `[voice transcript]`. That prefix tells Claude to expect small mistakes.

Whisper gives every token a probability. When a word was under 0.45, the bot adds a line to the transcript:

```
[voice transcript] call Dana about the invoice on Tuesday
[whisper was unsure about: Dana, invoice. If one of these is a name, a date or a figure that matters for what you do, ask to confirm it before acting.]
```

The chat prompt tells Claude to ask one short question if a doubtful word matters ("Did you say Dena or Dana?") and to carry on if it does not. At most 8 words are listed. If the JSON from whisper cannot be read, you still get the plain transcript.

### Spelling hints

Whisper spells names the way it has heard them most often. Write the names that matter to you in `.agent/vocabulary.txt` of your vault, one per line, and they go into whisper's prompt. Lines that start with `#` are ignored and the list is cut at 400 characters.

## What comes back

A short answer to a voice note comes back as a voice note. Short means about 120 words or less after links, code and file names are taken out, with no attachment and no draft button. Anything longer, or with a file, a photo or a draft, stays text, because nobody wants to listen to a table.

Claude can also decide for itself: a reply that ends with a `VOICE:` line is spoken, whatever you sent. Set `VOICE_REPLY=off` in `.env` if you want voice only when Claude asks for it.

Before anything is read aloud the text is cleaned: links, markdown marks, code blocks, file paths and emoji are removed, so the voice does not read out "asterisk asterisk".

## Choosing the voice

The installer sets up Piper, a small offline engine with natural voices, and one voice for your language (see [install.md](install.md)). If that fails, the system voice is used: `say` on macOS, the Windows speech engine, `espeak-ng` on Linux.

Send `/voice` to see the current voice and the voices for your language: the curated Piper voices (installed, or downloadable on first use) and the system voices. Send `/voice <voice>` to change it, or ask in the chat ("let me hear a male voice") and Claude answers with samples and a `VOICE_SET:` line.

A voice is written like this:

| You write | Meaning |
|---|---|
| `Samantha` | the system voice with that name |
| `Samantha/1.15` | the same voice, 15% slower (`/0.9` is a bit faster) |
| `piper:it_IT-serena-medium` | a Piper model in `PIPER_MODELS` |
| `piper:it_IT-serena-medium/1.15` | the same, slower |

The choice is kept in `.agent/telegram/voice.json`, so it survives restarts. `TTS_VOICE` in `.env` is only the first choice, used until you pick one. A name that does not exist is refused with a message and the old voice stays.

### Curated voices and gender

`bot/voice.py` keeps a small table (`PIPER_VOICES`) of Piper voices checked in `rhasspy/piper-voices`, with gender, quality and md5:

| Language | Voice | Gender | Quality |
|---|---|---|---|
| it | `it_IT-serena-medium` (default, speed 1.15) | female | medium |
| it | `it_IT-paola-medium` | female | medium |
| it | `it_IT-riccardo-x_low` | male | x_low |
| en | `en_US-lessac-medium` (default, speed 1.05) | female | medium |
| en | `en_US-hfc_female-medium` | female | medium |
| en | `en_US-ryan-medium` | male | medium |
| en | `en_US-hfc_male-medium` | male | medium |

In the first meeting the name comes first (the assistant suggests a mix of female, male and neutral names), then the voices: female voices for a female name, male voices for a male name, both for a neutral one. The gender comes from the table, and for system voices from a short list of known names, never guessed. Italian has no medium-quality male Piper voice: riccardo is x_low (clear, flatter), so a male system voice (Luca on macOS) is offered next to it.

The assistant downloads a voice only when you want to hear it, with `python bot/voice.py fetch <model> <folder>` (only voices in the table, checked against the md5), and plays a sample with a line `VOICE_SAMPLE: <voice> | <sentence>`.

Other Piper voices work too: put the `.onnx` and `.onnx.json` from the Piper voices page into `PIPER_MODELS` and send `/voice piper:<model>`. A medium model takes a few seconds for a short note, a high one much longer.

macOS also has better system voices than the default ones. In System Settings, Accessibility, Spoken Content, open System voice, Manage Voices, and download an enhanced or premium voice. It shows up in `/voice` afterwards.

## Limits

- Text to speech uses the system voice (`say` on macOS, the speech engine on Windows, `espeak-ng` on Linux) or Piper. Without any of them replies stay text.
- A voice name can only contain letters, digits, spaces, dots, dashes, underscores and brackets. It is checked every time it is used, so a hand-edited `voice.json` cannot run anything.
- Doubtful words come from whisper's own probabilities. They find most mistakes, not all of them: a clear but wrong word is not flagged.
