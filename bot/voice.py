# Voice notes, both ways. Standard library only, everything runs on your machine.
#
# Going out: pick the voice (the system one, or Piper if you installed it), clean the text so it sounds like speech,
# and keep the chosen voice in STATE/voice.json so it survives restarts. The system voice is `say` on macOS, the
# Windows speech engine through PowerShell, and espeak-ng on Linux when it is installed. Without any of them
# synthesize() fails and the bot answers in text.
# Coming in: whisper.cpp gives every token a probability. Words it was unsure about are listed next to the
# transcript, and names you keep in .agent/vocabulary.txt are passed to whisper as a hint.
import hashlib, json, os, re, shutil, subprocess, sys, urllib.request

# A voice is "say[:Name][/speed]" or "piper:<model>[/speed]". A bare name counts as a system voice ("say").
# Speed is a factor: 1.15 is a bit slower, 0.9 a bit faster.
SPEC = re.compile(r"^(?:(say|piper):)?([A-Za-z0-9][A-Za-z0-9 ._()-]{0,60})?(?:/([0-9]\.[0-9]{1,2}|[0-9]))?$")
DOUBT_BELOW = 0.45  # a token with a lower probability makes its word doubtful
MAX_DOUBTFUL = 8
SAY_WPM = 175  # `say` and espeak default speaking rate, words per minute
# Windows: values travel in environment variables, never inside the script text
WIN_SPEAK = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
             "if ($env:TTS_NAME) { $s.SelectVoice($env:TTS_NAME) }; $s.Rate = [int]$env:TTS_RATE; "
             "$s.SetOutputToWaveFile($env:TTS_OUT); $s.Speak([IO.File]::ReadAllText($env:TTS_TEXT)); $s.Dispose()")
WIN_VOICES = ("Add-Type -AssemblyName System.Speech; (New-Object System.Speech.Synthesis.SpeechSynthesizer)"
              ".GetInstalledVoices() | ForEach-Object { $_.VoiceInfo.Name + '|' + $_.VoiceInfo.Culture.Name }")
POWERSHELL = ["powershell", "-NoProfile", "-NonInteractive", "-Command"]


def espeak():
    return shutil.which("espeak-ng") or shutil.which("espeak") or "espeak-ng"


def parse(spec):
    # -> (engine, name, speed) or None when the text is not a valid voice
    spec = (spec or "").strip()
    m = SPEC.match(spec)
    if not m or not spec:
        return None
    engine, name, speed = m.group(1), (m.group(2) or "").strip(), m.group(3)
    engine = engine or "say"
    if engine == "piper" and not name:
        return None
    speed = float(speed) if speed else 1.0
    if not 0.5 <= speed <= 2.0:
        return None
    return engine, name, speed


def load(state, default=""):
    try:
        spec = json.load(open(state + "/voice.json")).get("voice", "")
    except (OSError, ValueError, AttributeError):
        spec = ""
    return spec if parse(spec) else default


def save(state, spec):
    os.makedirs(state, exist_ok=True)
    with open(state + "/voice.json", "w") as f:
        json.dump({"voice": spec.strip()}, f)


def say_voices(run=None):
    run = run or subprocess.run
    # (name, language) of the system voices, empty when there is no system voice
    cmd = {"darwin": ["say", "-v", "?"], "win32": POWERSHELL + [WIN_VOICES]}.get(sys.platform) or [espeak(), "--voices"]
    try:
        out = run(cmd, capture_output=True, text=True, timeout=15).stdout or ""
    except (OSError, subprocess.SubprocessError):
        return []
    names = []
    for line in out.splitlines():
        if sys.platform == "darwin":
            m = re.match(r"^(.+?)\s{2,}([a-z]{2}_[A-Z]{2})\b", line)
            hit = m and (m.group(1).strip(), m.group(2))
        elif sys.platform == "win32":
            name, _, lang = line.strip().partition("|")
            hit = name and lang and (name, lang.replace("-", "_"))
        else:  # espeak: "Pty Language Age/Gender VoiceName File": the language works as the voice
            cols = line.split()
            hit = len(cols) > 3 and cols[0].isdigit() and (cols[1], cols[1])
        if hit:
            names.append(hit)
    return names


def check(spec, run=None, piper_models=""):
    # Returns "" if the voice can be used, otherwise a sentence saying what is wrong
    parsed = parse(spec)
    if not parsed:
        return "That is not a voice I understand. Use a name from /voice, for example Samantha, or piper:<model>."
    engine, name, _ = parsed
    if engine == "say" and name and name not in [n for n, _ in say_voices(run)]:
        return f"There is no system voice called {name}. Send /voice to see the list."
    if engine == "piper" and not os.path.isfile(os.path.join(os.path.expanduser(piper_models), name + ".onnx")):
        return f"I did not find the Piper model {name} in {piper_models}."
    return ""


def speakable(text):
    # Make written text sound right when read aloud: no links, code, markdown marks, emoji or file paths
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\((?:https?://)[^)]*\)", r"\1", text)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"(?<!\w)(?:~|\.{0,2})/[\w./-]+", " ", text)
    text = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", text, flags=re.M)
    text = re.sub(r"^#+\s*", "", text, flags=re.M)
    text = re.sub(r"[*_#>|~^]+", " ", text)
    text = re.sub("[\U0001F000-\U0001FFFF☀-➿️‍]", "", text)
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def is_short(text, limit=120):
    return len(text.split()) <= limit


def synthesize(text, spec, wav, tmp, piper_bin="piper", piper_models="", run=None):
    run = run or subprocess.run
    # Writes an audio file and returns its path: `wav` (an .aiff for `say`), or the same name ending in .wav
    parsed = parse(spec) or ("say", "", 1.0)
    engine, name, speed = parsed
    if engine == "piper":
        model = os.path.join(os.path.expanduser(piper_models), name + ".onnx")
        extra = ["--length-scale", str(speed), "--sentence-silence", "0.4"] if speed != 1.0 else []
        run([piper_bin, "-m", model, "-f", wav] + extra, input=text, text=True, check=True, capture_output=True,
            timeout=600)
        return wav
    txt = os.path.join(tmp, "t.txt")
    with open(txt, "w", encoding="utf-8") as f:
        f.write(text)
    if sys.platform == "win32":
        out = os.path.splitext(wav)[0] + ".wav"
        rate = str(max(-10, min(10, round((1 - speed) * 10))))
        env = dict(os.environ, TTS_NAME=name, TTS_RATE=rate, TTS_OUT=out, TTS_TEXT=txt)
        run(POWERSHELL + [WIN_SPEAK], env=env, check=True, capture_output=True, timeout=600)
        return out
    if sys.platform == "darwin":
        out, cmd = wav, ["say", "-f", txt, "-o", wav] + (["-v", name] if name else [])
        rate_flag = "-r"
    else:
        out = os.path.splitext(wav)[0] + ".wav"
        cmd, rate_flag = [espeak(), "-f", txt, "-w", out] + (["-v", name] if name else []), "-s"
    if speed != 1.0:
        cmd += [rate_flag, str(max(80, int(SAY_WPM / speed)))]
    run(cmd, check=True, timeout=600)
    return out


# ---- coming in ----

def vocabulary(vault):
    # One word or name per line in .agent/vocabulary.txt, handed to whisper as a hint for spelling
    try:
        lines = [l.strip() for l in open(vault + "/.agent/vocabulary.txt") if l.strip() and not l.startswith("#")]
    except OSError:
        return ""
    return ", ".join(lines)[:400]


def whisper_prompt(vault):
    words = vocabulary(vault)
    base = "A short voice message, transcribe it as plain text."
    return base + (f" Names and words that may come up: {words}." if words else "")


def doubtful_words(data, below=DOUBT_BELOW):
    # `data` is whisper-cli's --output-json-full. Joins tokens into words and returns the words where any token
    # had a probability under `below`. Figures count like any other word.
    words, cur, bad = [], "", False
    segments = data.get("transcription", []) if isinstance(data, dict) else []
    for seg in segments:
        for tok in seg.get("tokens", []):
            t = tok.get("text", "")
            if t.startswith("[_"):  # whisper's special tokens
                continue
            if (t[:1].isspace() or not t) and cur:  # a leading space starts a new word
                words.append((cur, bad))
                cur, bad = "", False
            if not t.strip():
                continue
            cur += t.strip()
            bad = bad or float(tok.get("p", 1.0)) < below
    if cur:
        words.append((cur, bad))
    out = []
    for w, b in words:
        w = w.strip(".,;:!?\"'()")
        if b and w and w not in out:
            out.append(w)
    return out[:MAX_DOUBTFUL]


def transcript(text, doubtful):
    text = " ".join(text.split())
    if not text:
        return "[empty or unintelligible voice message]"
    out = f"[voice transcript] {text}"
    if doubtful:
        out += ("\n[whisper was unsure about: " + ", ".join(doubtful) + ". If one of these is a name, a date or a "
                "figure that matters for what you do, ask to confirm it before acting.]")
    return out


def run_whisper(wav, whisper_bin, model, lang, prompt, tmp, run=None):
    run = run or subprocess.run
    # -> (text, doubtful words). The JSON is optional: without it you still get the text.
    base = os.path.join(tmp, "out")
    res = run([whisper_bin, "-m", model, "-f", wav, "-l", lang, "-nt", "-np", "-ojf", "-of", base,
               "--prompt", prompt], capture_output=True, text=True, check=True, timeout=600)
    try:
        data = json.load(open(base + ".json"))
    except (OSError, ValueError):
        return " ".join(res.stdout.split()), []
    text = " ".join(seg.get("text", "").strip() for seg in data.get("transcription", []))
    return " ".join(text.split()) or " ".join(res.stdout.split()), doubtful_words(data)


# ---- Piper voices ----
# A few hand-picked Piper voices per language, checked in rhasspy/piper-voices (voices.json, December 2026):
# (model, gender, quality, md5 of the .onnx). The gender comes from this table, never from the voice's name.
# Italian has no medium male voice: riccardo is x_low (clear but flatter), so a male system voice is offered too.
PIPER_VOICES = {
    "it": [("it_IT-serena-medium", "female", "medium", "f8c82f1139dfa382686bd7564a633400"),
           ("it_IT-paola-medium", "female", "medium", "a30ce2075673dad72e1b80847ba47543"),
           ("it_IT-riccardo-x_low", "male", "x_low", "2c564b67f6bfaf3ad02d28ab528929b8")],
    "en": [("en_US-lessac-medium", "female", "medium", "2fc642b535197b6305c7c8f92dc8b24f"),
           ("en_US-hfc_female-medium", "female", "medium", "b05125d42b399788c6365fb46a6f7a09"),
           ("en_US-ryan-medium", "male", "medium", "6431a4a167687c60044d9768a47befa3"),
           ("en_US-hfc_male-medium", "male", "medium", "cd2fda1933f0653d3ddc85e5f30ebdd2")],
}
DEFAULT_SPEED = {"it": "1.15", "en": "1.05"}  # 1.15 is what the Italian voice sounds best at, on the owner's Mac
PIPER_HF = "https://huggingface.co/rhasspy/piper-voices/resolve/main/"
# Known system voices (macOS, Windows): first word of the name -> gender. Anything else has no known gender.
SYSTEM_GENDER = {
    "female": ("Alice", "Federica", "Paola", "Emma", "Samantha", "Karen", "Moira", "Tessa", "Victoria", "Allison",
               "Ava", "Susan", "Zoe", "Flo", "Grandma", "Sandy", "Shelley", "Kate", "Serena", "Fiona", "Elsa",
               "Zira", "Hazel"),
    "male": ("Luca", "Alex", "Daniel", "Fred", "Tom", "Aaron", "Evan", "Nathan", "Oliver", "Arthur", "Eddy",
             "Grandpa", "Reed", "Rocko", "Ralph", "Cosimo", "David", "Mark", "George"),
}


def piper_voices(lang, gender=""):
    """The curated Piper voices for a language, as dicts. gender "female" or "male" keeps only those; "" or
    "neutral" keeps all of them (a neutral name can have either voice)."""
    out = []
    for model, g, quality, md5 in PIPER_VOICES.get((lang or "")[:2].lower(), []):
        if gender in ("", "neutral", g):
            out.append({"model": model, "gender": g, "quality": quality, "md5": md5})
    return out


def system_gender(name):
    first = re.split(r"[ (]", name.replace("Microsoft ", ""), maxsplit=1)[0]
    return next((g for g, names in SYSTEM_GENDER.items() if first in names), "")


def default_voice(lang):
    """TTS_VOICE for a fresh install: the first curated Piper voice of the language, at its speed."""
    voices = piper_voices(lang)
    return f"piper:{voices[0]['model']}/{DEFAULT_SPEED.get(lang[:2], '1.0')}" if voices else ""


def model_url(model):
    # it_IT-serena-medium -> it/it_IT/serena/medium/it_IT-serena-medium.onnx
    locale, _, rest = model.partition("-")
    speaker, _, quality = rest.rpartition("-")
    return f"{PIPER_HF}{locale[:2]}/{locale}/{speaker}/{quality}/{model}.onnx"


def _get(url, timeout=600):
    req = urllib.request.Request(url, headers={"User-Agent": "homebrain"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except OSError as e:
        # A python without its certificates (python.org builds on macOS before "Install Certificates"): curl
        # uses the system's ones. The md5 check after the download stays the same.
        if "CERTIFICATE" not in str(e) or not shutil.which("curl"):
            raise
        res = subprocess.run(["curl", "-fsSL", "--max-time", str(timeout), url], capture_output=True)
        if res.returncode:
            raise OSError(res.stderr.decode(errors="replace").strip() or "curl failed")
        return res.stdout


def fetch_model(model, folder, get=None):
    """Downloads a curated Piper voice (.onnx and .onnx.json) into folder and checks the .onnx against the md5
    in the table. Returns "" when the voice is there, otherwise a sentence saying what went wrong."""
    get = get or _get
    known = {v["model"]: v["md5"] for lang in PIPER_VOICES for v in piper_voices(lang)}
    if model not in known:
        return f"{model} is not one of the voices I know how to download: " + ", ".join(known) + "."
    folder = os.path.expanduser(folder)
    onnx = os.path.join(folder, model + ".onnx")
    if os.path.isfile(onnx) and os.path.isfile(onnx + ".json"):
        return ""
    os.makedirs(folder, exist_ok=True)
    try:
        data = get(model_url(model))
        if hashlib.md5(data).hexdigest() != known[model]:
            return f"the download of {model} did not match its checksum, so I did not keep it."
        config = get(model_url(model) + ".json", timeout=60)
    except OSError as e:
        return f"could not download {model}: {e}"
    for path, blob in ((onnx + ".json", config), (onnx, data)):
        with open(path + ".part", "wb") as f:
            f.write(blob)
        os.replace(path + ".part", path)
    return ""


if __name__ == "__main__":  # python voice.py fetch <model> <folder>: used by the assistant to get a voice to try
    if len(sys.argv) == 4 and sys.argv[1] == "fetch":
        problem = fetch_model(sys.argv[2], sys.argv[3])
        print(problem or f"ok: {sys.argv[2]} is in {sys.argv[3]}")
        sys.exit(1 if problem else 0)
    sys.exit("usage: voice.py fetch <model> <folder>")
