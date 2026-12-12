"""What install.py says, in every language it speaks. Standard library only.

One entry per message: {"en": ..., "it": ...}. English is the fallback, so a message missing in a language still
shows. To add a language, add its code to LANGUAGES and a value to the entries (missing ones fall back to English).
Values are str.format templates: {name} is filled by the caller.
"""
import locale
import os

LANGUAGES = {"en": "English", "it": "Italiano"}
NAMES = {"english": "en", "italian": "it", "italiano": "it", "inglese": "en"}  # Windows locales say Italian_Italy

TEXT = {
    # ---- language and general ----
    "lang_step": {"en": "Language / Lingua"},
    "lang_choices": {"en": "en = English, it = Italiano. Press Enter to keep {default}."},
    "lang_ask": {"en": "Language / Lingua"},
    "error": {"en": "error", "it": "errore"},
    "stopped": {"en": "stopped, nothing else was changed", "it": "interrotto, nient'altro è stato cambiato"},
    # ---- requirements ----
    "req_step": {"en": "Checking requirements", "it": "Controllo dei requisiti"},
    "req_mac_python": {"en": "/usr/bin/python3 3.9 or newer is needed. Run: xcode-select --install",
                       "it": "Serve /usr/bin/python3 3.9 o più recente. Esegui: xcode-select --install"},
    "req_no_claude": {
        "en": "Claude Code not found. Install it (https://code.claude.com/docs/en/setup), run 'claude' once to log "
              "in, then run this again.",
        "it": "Claude Code non trovato. Installalo (https://code.claude.com/docs/en/setup), esegui 'claude' una volta "
              "per accedere, poi rilancia questa installazione."},
    "req_api_key": {
        "en": "warning: ANTHROPIC_API_KEY is set in this shell. With it, claude bills the API instead of your plan.\n"
              "   The background service does not inherit it, but unset it if you run the bot by hand.",
        "it": "attenzione: ANTHROPIC_API_KEY è impostata in questo terminale. Con lei claude addebita le API invece "
              "del tuo abbonamento.\n   Il servizio in background non la eredita, ma toglila se avvii il bot a mano."},
    "req_asking": {"en": "asking claude for one word to check you are logged in (a few tokens on your plan)...",
                   "it": "chiedo a claude una parola per controllare l'accesso (pochi token del tuo abbonamento)..."},
    "req_bad_answer": {
        "en": "claude did not answer as expected. Run 'claude' once to log in, then try again. It said: {reply}",
        "it": "claude non ha risposto come previsto. Esegui 'claude' una volta per accedere, poi riprova. Ha detto: "
              "{reply}"},
    "req_git_bash": {"en": "git bash: {path}"},
    "req_git_installing": {"en": "Git for Windows not found, installing it for your user (PortableGit, no admin)",
                           "it": "Git for Windows non trovato, lo installo per il tuo utente (PortableGit, senza admin)"},
    "req_no_git_bash": {
        "en": "Git for Windows is not installed: fine, Claude Code uses PowerShell instead, and the nightly autosave of "
              "your notes is skipped.",
        "it": "Git for Windows non è installato: va bene, Claude Code usa PowerShell, e il salvataggio notturno delle "
              "note con git viene saltato."},
    "req_logged_in": {"en": "logged in", "it": "accesso fatto"},
    # ---- vault ----
    "vault_step": {"en": "Memory", "it": "Memoria"},
    "vault_what": {"en": "The assistant keeps its memory in a folder of plain notes (markdown) that it reads and updates.",
                   "it": "L'assistente tiene la sua memoria in una cartella di semplici note (markdown) che legge e aggiorna."},
    "vault_where": {"en": "Where should it live?", "it": "Dove la metto?"},
    "vault_newline": {"en": "the folder path cannot contain a line break",
                      "it": "il percorso della cartella non può contenere un a capo"},
    "vault_created": {
        "en": "created {vault} (readable only by you). Edit CLAUDE.md there to tell the assistant about you.",
        "it": "creata {vault} (leggibile solo da te). Modifica CLAUDE.md lì dentro per raccontare chi sei."},
    "vault_existing": {"en": "using the memory already in {vault}", "it": "uso la memoria che c'è già in {vault}"},
    "vault_examples": {"en": "{files}: still the English examples of an earlier version.",
                       "it": "{files}: sono ancora gli esempi in inglese di una versione precedente."},
    "vault_examples_ask": {"en": "Replace them with the starting version in your language? A .bak copy stays.",
                           "it": "Li sostituisco con la versione iniziale in italiano? Resta una copia .bak."},
    "vault_examples_done": {"en": "replaced, the old files are kept as .bak", "it": "fatto, i vecchi file restano come .bak"},
    "vault_no_claude_md": {"en": "{vault} exists but has no CLAUDE.md.", "it": "{vault} esiste ma non ha CLAUDE.md."},
    "vault_copy_ask": {"en": "Copy the starting files into it? Existing files are never overwritten.",
                       "it": "Ci copio i file di partenza? I file che esistono non vengono mai sovrascritti."},
    "vault_copy_skip": {
        "en": "ok, make sure it has CLAUDE.md, soul.md and .agent/prompts/chat.md before you start the bot.",
        "it": "ok, prima di avviare il bot controlla che abbia CLAUDE.md, soul.md e .agent/prompts/chat.md."},
    # ---- telegram ----
    "tg_step": {"en": "Telegram bot", "it": "Bot Telegram"},
    "tg_botfather": {
        "en": "In Telegram, open @BotFather, send /newbot and answer its two questions.\n"
              "   It answers with a token like 123456789:AAE... Paste it here (it will not be shown).",
        "it": "In Telegram apri @BotFather, manda /newbot e rispondi alle sue due domande.\n"
              "   Ti risponde con un token tipo 123456789:AAE... Incollalo qui (non verrà mostrato)."},
    "tg_token": {"en": "Bot token", "it": "Token del bot"},
    "tg_no_token": {"en": "no token: set TELEGRAM_BOT_TOKEN or run this in a terminal.",
                    "it": "nessun token: imposta TELEGRAM_BOT_TOKEN o lancia l'installazione da un terminale."},
    "tg_taken": {"en": "that token already belongs to {other}. Make a new bot with @BotFather.",
                 "it": "quel token appartiene già a {other}. Crea un nuovo bot con @BotFather."},
    "tg_bot": {"en": "bot: @{name}"},
    "tg_open_you": {"en": "Now open {link} on the phone and press Start.",
                    "it": "Ora apri {link} sul telefono e premi Avvia."},
    "tg_open_other": {"en": "Now {who} opens {link} on the phone and presses Start.",
                      "it": "Ora {who} apre {link} sul telefono e preme Avvia."},
    "tg_code": {"en": "Or open the bot by hand and send it this code: {code}",
                "it": "Oppure apri il bot a mano e mandagli questo codice: {code}"},
    "tg_waiting": {"en": "Waiting up to 3 minutes for the code...", "it": "Aspetto il codice per massimo 3 minuti..."},
    "tg_chat": {"en": "chat id: {chat} (the bot ignores every other chat)",
                "it": "chat id: {chat} (il bot ignora tutte le altre chat)"},
    "tg_bad_chat": {"en": "TELEGRAM_CHAT_ID must be a number, got: {value}",
                    "it": "TELEGRAM_CHAT_ID deve essere un numero, invece è: {value}"},
    # ---- voice ----
    "voice_step": {"en": "Voice messages (optional)", "it": "Messaggi vocali (facoltativo)"},
    "voice_brew": {"en": "Install local transcription (brew install whisper-cpp ffmpeg)?",
                   "it": "Installo la trascrizione locale (brew install whisper-cpp ffmpeg)?"},
    "voice_install_ask": {"en": "Install local transcription (ffmpeg and whisper.cpp, about 30 MB)?",
                          "it": "Installo la trascrizione locale (ffmpeg e whisper.cpp, circa 30 MB)?"},
    "voice_no_brew": {"en": "Homebrew is missing: install it from https://brew.sh, then run this again.",
                      "it": "Manca Homebrew: installalo da https://brew.sh, poi rilancia l'installazione."},
    "voice_ffmpeg_by_hand": {"en": "ffmpeg needs your password to install. Run: {cmd}  then run this again.",
                             "it": "per installare ffmpeg serve la tua password. Esegui: {cmd}  poi rilancia."},
    "voice_ffmpeg_manual": {"en": "install ffmpeg with your package manager, then run this again.",
                            "it": "installa ffmpeg con il gestore di pacchetti, poi rilancia."},
    "voice_whisper_manual": {
        "en": "whisper.cpp could not be installed here. Build it from https://github.com/ggml-org/whisper.cpp\n"
              "   (cmake -B build && cmake --build build --config Release) and set TOOLBIN to the folder of whisper-cli.",
        "it": "non riesco a installare whisper.cpp qui. Compilalo da https://github.com/ggml-org/whisper.cpp\n"
              "   (cmake -B build && cmake --build build --config Release) e metti in TOOLBIN la cartella di whisper-cli."},
    "voice_piper_ask": {"en": "Install Piper, a natural voice for the voice notes the assistant sends you (about 120 MB)?",
                        "it": "Installo Piper, una voce naturale per i vocali che ti manda l'assistente (circa 120 MB)?"},
    "voice_piper_found": {"en": "Piper already installed: {path}", "it": "Piper è già installato: {path}"},
    "piper_pip": {"en": "installing Piper with pip (about 60 MB)", "it": "installo Piper con pip (circa 60 MB)"},
    "piper_program": {"en": "downloading the Piper program ({name})", "it": "scarico il programma Piper ({name})"},
    "piper_unpack": {"en": "could not unpack it: {error}", "it": "non sono riuscito a estrarlo: {error}"},
    "voice_piper_model": {"en": "downloading the voice (about 60 MB)", "it": "scarico la voce (circa 60 MB)"},
    "voice_piper_ok": {"en": "natural voice ready: {voice}. You can change it later in the chat or with /voice.",
                       "it": "voce naturale pronta: {voice}. Puoi cambiarla dopo in chat o con /voice."},
    "voice_piper_failed": {"en": "Piper could not be installed, so the assistant speaks with the computer's own voice "
                                 "(more robotic). Everything else works; docs/voice.md says how to try again.",
                           "it": "Non sono riuscito a installare Piper: l'assistente parlerà con la voce del computer "
                                 "(più robotica). Il resto funziona; docs/voice.md spiega come riprovare."},
    "voice_found": {"en": "whisper-cli and ffmpeg found in {dir}", "it": "whisper-cli e ffmpeg trovati in {dir}"},
    "voice_model_ask": {"en": "Download the whisper small model (about 190 MB)?",
                        "it": "Scarico il modello whisper small (circa 190 MB)?"},
    "voice_skipped": {"en": "skipped: text, photos and files work anyway. To add voice later see docs/voice.md.",
                      "it": "saltato: testo, foto e file funzionano lo stesso. Per i vocali vedi docs/voice.md."},
    "paths_missing": {"en": "warning: {what} is missing, so the bot cannot understand voice notes. Run the "
                            "installer again and answer yes to voice messages.",
                      "it": "attenzione: manca {what}, quindi il bot non capisce i vocali. Rilancia l'installer e "
                            "rispondi sì ai messaggi vocali."},
    "paths_packaged": {"en": "warning: {what} is inside a packaged app's private folder, the bot cannot see it. Run "
                             "the installer again from a normal PowerShell or cmd window.",
                       "it": "attenzione: {what} è nella cartella privata di un'app, il bot non la vede. Rilancia "
                             "l'installer da una finestra normale di PowerShell o cmd."},
    # ---- settings and services ----
    "env_step": {"en": "Writing .env", "it": "Scrivo il file .env"},
    "env_header": {"en": "# Written by install.py. Never commit this file.",
                   "it": "# Scritto da install.py. Non metterlo mai in un repository."},
    "env_backup": {"en": "previous settings saved in {name}.bak", "it": "impostazioni precedenti salvate in {name}.bak"},
    "env_wrote": {"en": "wrote {path} (readable only by you)", "it": "scritto {path} (leggibile solo da te)"},
    "env_newline": {"en": "a setting contains a line break, which would break {name}: {value}",
                    "it": "un'impostazione contiene un a capo, che rovinerebbe {name}: {value}"},
    "private_warn": {"en": "warning: could not limit access to {path}: {why}",
                     "it": "attenzione: non riesco a limitare l'accesso a {path}: {why}"},
    "sched_step": {"en": "Scheduled tasks", "it": "Attività programmate"},
    "sched_kept": {"en": "kept your existing {path}", "it": "tengo il tuo {path} che c'è già"},
    "sched_wrote": {"en": "wrote {count} scheduled tasks to {path}", "it": "scritte {count} attività programmate in {path}"},
    "svc_step": {"en": "Background service", "it": "Servizio in background"},
    # one line per background job (automations/service.py), {name} is a profile and {minute} its minute
    "job_bot": {"en": "the bot is running and will start again at every login",
                "it": "il bot è attivo e ripartirà a ogni accesso al computer"},
    "job_night": {"en": "memory tidy-up scheduled every night at 23:00 (diary, commitments, notes)",
                  "it": "riordino della memoria ogni notte alle 23:00 (diario, impegni, note)"},
    "job_reflect": {
        "en": "reflection heartbeat every hour from 8 to 23 (skips when idle, REFLECT=off in .env stops it)",
        "it": "riflessione ogni ora dalle 8 alle 23 (salta se non c'è niente di nuovo, REFLECT=off nel .env la ferma)"},
    "job_review": {"en": "weekly self-review on Monday at 07:30 (REVIEW=off in .env stops it)",
                   "it": "revisione settimanale il lunedì alle 07:30 (REVIEW=off nel .env la ferma)"},
    "job_mailwatch": {
        "en": "mail watch every hour from 8 to 22, only when it is on (MAIL_WATCH=on in .env or /mail on)",
        "it": "controllo della posta ogni ora dalle 8 alle 22, solo se è acceso (MAIL_WATCH=on nel .env o /mail on)"},
    "job_autosave": {"en": "commits your vault every night (and pushes if it has a remote)",
                     "it": "salva le note con git ogni notte (e le invia al repository remoto, se c'è)"},
    "job_backup": {"en": "copies your vault to BACKUP_DIR at 23:45 (skipped while BACKUP_DIR is empty in .env)",
                   "it": "copia le note in BACKUP_DIR alle 23:45 (saltato finché BACKUP_DIR è vuoto nel .env)"},
    "job_heartbeat": {"en": "tells you at 19:00 about today's deadlines that are still open",
                      "it": "alle 19:00 ti ricorda le scadenze di oggi ancora aperte"},
    "job_awake": {"en": "the Mac stays awake while it is on power (caffeinate)",
                  "it": "il Mac resta sveglio finché è collegato alla corrente (caffeinate)"},
    "job_bot_profile": {"en": "the bot of {name} is running and will start again at every login",
                        "it": "il bot di {name} è attivo e ripartirà a ogni accesso al computer"},
    "job_night_profile": {"en": "memory tidy-up of {name} scheduled every night at 23:{minute:02d}",
                          "it": "riordino della memoria di {name} ogni notte alle 23:{minute:02d}"},
    "job_reflect_profile": {
        "en": "reflection heartbeat of {name} every hour at minute {minute} (REFLECT=off in .env.{name} stops it)",
        "it": "riflessione di {name} ogni ora al minuto {minute} (REFLECT=off in .env.{name} la ferma)"},
    "svc_migrated": {"en": "services renamed to homebrain: {names} (.env, logs and notes untouched)",
                     "it": "servizi rinominati in homebrain: {names} (.env, log e note intatti)"},
    "svc_migrated_removed": {"en": "removed the services with the old name: {names}",
                             "it": "rimossi i servizi con il vecchio nome: {names}"},
    "svc_none": {
        "en": "systemd user services are not available here (a container, or WSL without systemd).\n"
              "   Start the bot by hand instead (command below), or with the service manager you use.",
        "it": "qui i servizi utente di systemd non ci sono (un container, o WSL senza systemd).\n"
              "   Avvia il bot a mano (comando sotto) o con il gestore di servizi che usi."},
    "svc_not_started": {"en": "the bot did not start. Look at {log}", "it": "il bot non è partito. Guarda {log}"},
    "svc_by_hand": {"en": "Start the bot with: {cmd}  (stop it with Ctrl-C)",
                    "it": "Avvia il bot con: {cmd}  (fermalo con Ctrl-C)"},
    "test_step": {"en": "Test message", "it": "Messaggio di prova"},
    "test_check": {"en": "check Telegram: you should see a message from @{bot}",
                   "it": "guarda Telegram: dovresti vedere un messaggio da @{bot}"},
    # ---- long-lived login ----
    "login_step": {"en": "Long-lived login (optional)", "it": "Accesso di lunga durata (facoltativo)"},
    "login_what": {
        "en": "With many claude runs at once the normal login sometimes says \"Not logged in\" for a minute.\n"
              "   A token from 'claude setup-token' lasts one year and avoids that.",
        "it": "Con molte esecuzioni di claude insieme, l'accesso normale a volte dice \"Not logged in\" per un minuto.\n"
              "   Un token di 'claude setup-token' dura un anno ed evita il problema."},
    "login_ask": {"en": "Create the token now?", "it": "Creo il token adesso?"},
    "login_run": {
        "en": "'claude setup-token' starts now: log in in the browser, then copy the token it prints (sk-ant-...).",
        "it": "Ora parte 'claude setup-token': accedi nel browser, poi copia il token che stampa (sk-ant-...)."},
    "login_paste": {"en": "Paste the token (it will not be shown)", "it": "Incolla il token (non verrà mostrato)"},
    "login_bad": {"en": "that does not look like a token, skipped (run the setup again to retry)",
                  "it": "non sembra un token, salto (rilancia l'installazione per riprovare)"},
    "login_on": {"en": "token saved in .env as CLAUDE_CODE_OAUTH_TOKEN, valid until about {date}. A reminder is "
                       "scheduled a month before.",
                 "it": "token salvato nel .env come CLAUDE_CODE_OAUTH_TOKEN, valido fino al {date} circa. Un mese "
                       "prima arriva un promemoria."},
    "login_kept": {"en": "using the CLAUDE_CODE_OAUTH_TOKEN already set", "it": "uso il CLAUDE_CODE_OAUTH_TOKEN già impostato"},
    "login_skip": {"en": "skipped: the normal login is used", "it": "saltato: si usa l'accesso normale"},
    "login_reminder": {
        "en": "The long-lived Claude login (CLAUDE_CODE_OAUTH_TOKEN in .env) expires around {date}. Tell the person: "
              "run 'claude setup-token', put the new token in .env in place of the old one, then 'python3 install.py "
              "restart'.",
        "it": "L'accesso Claude di lunga durata (CLAUDE_CODE_OAUTH_TOKEN nel .env) scade verso il {date}. Dillo alla "
              "persona: eseguire 'claude setup-token', mettere il nuovo token nel .env al posto del vecchio, poi "
              "'python3 install.py restart'."},
    # ---- connectors ----
    "conn_step": {"en": "Gmail, Google Calendar, Google Drive (optional)",
                  "it": "Gmail, Google Calendar, Google Drive (facoltativo)"},
    "conn_what": {
        "en": "Connected on claude.ai, they let the assistant read mail, calendar and documents and write mail drafts:\n"
              "   a draft leaves only when you press Send in the chat.",
        "it": "Collegati su claude.ai, permettono all'assistente di leggere mail, calendario e documenti e di scrivere\n"
              "   bozze di mail: una bozza parte solo quando premi Invia nella chat."},
    "conn_ask": {"en": "Connect them now?", "it": "Li colleghi adesso?"},
    "conn_steps": {
        "en": "The claude.ai connectors page opens ({url}). For Gmail, Google Calendar and Google Drive:\n"
              "   click Connect and allow access with your Google account. Use the same Claude account as here.",
        "it": "Si apre la pagina dei connettori di claude.ai ({url}). Per Gmail, Google Calendar e Google Drive:\n"
              "   clicca Connetti e consenti l'accesso con il tuo account Google. Usa lo stesso account Claude di qui."},
    "conn_found": {"en": "connected: {names}", "it": "collegati: {names}"},
    "conn_none": {"en": "claude does not list them yet: they may take a minute. The bot uses them once they appear.",
                  "it": "claude non li elenca ancora: può servire un minuto. Il bot li usa appena compaiono."},
    "conn_off": {"en": "Gmail, Calendar and Drive off (HOMEBRAIN_CONNECTORS=0). To add them later: {url}",
                 "it": "Gmail, Calendar e Drive spenti (HOMEBRAIN_CONNECTORS=0). Per collegarli dopo: {url}"},
    "conn_skip": {"en": "skipped: add them later from {url}", "it": "saltato: puoi collegarli dopo da {url}"},
    # ---- mail watch ----
    "mail_step": {"en": "Mail watch (optional)", "it": "Controllo della posta (facoltativo)"},
    "mail_what": {
        "en": "Every hour from 8 to 22 the assistant looks at your new mail with a small, cheap model and writes to you\n"
              "   only about the mail that matters (deadlines, payments, people, appointments). For newsletters it asks\n"
              "   once whether to unsubscribe you. It never deletes mail. Change it later with /mail on or /mail off.",
        "it": "Ogni ora dalle 8 alle 22 l'assistente guarda le mail nuove con un modello piccolo ed economico e ti scrive\n"
              "   solo per quelle che contano (scadenze, pagamenti, persone, appuntamenti). Per le newsletter ti chiede\n"
              "   una volta se disiscriverti. Non cancella mai le mail. Puoi cambiarlo dopo con /mail on o /mail off."},
    "mail_ask": {"en": "Turn on mail watch?", "it": "Accendo il controllo della posta?"},
    "mail_kept": {"en": "mail watch: {value} (MAIL_WATCH in .env)", "it": "controllo della posta: {value} (MAIL_WATCH nel .env)"},
    # ---- awake ----
    "awake_step": {"en": "Keep the computer awake (important)", "it": "Computer sempre sveglio (importante)"},
    "awake_what": {"en": "The bot answers only while the computer is on and awake.",
                   "it": "Il bot risponde solo quando il computer è acceso e sveglio."},
    "awake_mac_ask": {"en": "Keep the Mac awake while it is on power (a caffeinate LaunchAgent)?",
                      "it": "Tengo sveglio il Mac quando è collegato alla corrente (un LaunchAgent con caffeinate)?"},
    "awake_mac_battery": {
        "en": "On battery the Mac still sleeps: keep it plugged in. 'pmset -g' shows the sleep settings.",
        "it": "A batteria il Mac va comunque in stop: tienilo collegato. 'pmset -g' mostra le impostazioni."},
    "awake_win_ask": {"en": "Never sleep while plugged in (powercfg /change standby-timeout-ac 0)?",
                      "it": "Mai in sospensione quando è collegato (powercfg /change standby-timeout-ac 0)?"},
    "awake_win_done": {"en": "sleep on power is off", "it": "sospensione con alimentatore disattivata"},
    "awake_win_manual": {
        "en": "could not change it here. Open Settings > System > Power and battery > Screen and sleep, and set\n"
              "   \"When plugged in, put my device to sleep after\" to Never.",
        "it": "non riesco a cambiarlo da qui. Apri Impostazioni > Sistema > Alimentazione e batteria > Schermo e\n"
              "   sospensione, e metti \"Con alimentazione, sospendi dopo\" su Mai."},
    "awake_win_lid": {
        "en": "A laptop with the lid closed sleeps anyway: Control Panel > Power Options > Choose what closing the lid "
              "does.",
        "it": "Un portatile con il coperchio chiuso va comunque in sospensione: Pannello di controllo > Opzioni "
              "risparmio energia > Specifica cosa avviene alla chiusura del coperchio."},
    "awake_linux": {
        "en": "Set the desktop's power settings to never suspend on AC power, or keep it awake with:\n"
              "   systemd-inhibit --what=sleep --why=homebrain sleep infinity &",
        "it": "Nelle impostazioni di alimentazione del desktop metti \"mai sospendere\" con l'alimentatore, oppure:\n"
              "   systemd-inhibit --what=sleep --why=homebrain sleep infinity &"},
    # ---- starter routines ----
    "routine_step": {"en": "Starter routines (optional)", "it": "Routine di partenza (facoltative)"},
    "routine_kept": {"en": "you already have {path}: kept as it is", "it": "hai già {path}: lo lascio com'è"},
    "routine_morning_ask": {"en": "A morning check on weekdays at 7:00 ({what})?",
                            "it": "Un controllo del mattino nei giorni feriali alle 7:00 ({what})?"},
    "routine_morning_full": {"en": "mail, calendar and deadlines", "it": "mail, calendario e scadenze"},
    "routine_morning_vault": {"en": "deadlines in your notes", "it": "scadenze nelle tue note"},
    "routine_weekly_ask": {"en": "A weekly summary on Monday at 8:00?", "it": "Un riepilogo settimanale il lunedì alle 8:00?"},
    "routine_morning_text": {
        "en": "Morning check. Read .agent/prompts/morning.md and follow it.",
        "it": "Controllo del mattino. Leggi .agent/prompts/morning.md e seguilo. Scrivi in italiano."},
    "routine_morning_novault": {
        "en": " Mail and calendar are not connected: look only at the notes.",
        "it": " Mail e calendario non sono collegati: guarda solo le note."},
    "routine_weekly_text": {
        "en": "Weekly review. Read .agent/prompts/weekly.md and follow it.",
        "it": "Riepilogo settimanale. Leggi .agent/prompts/weekly.md e seguilo. Scrivi in italiano."},
    # ---- profiles ----
    "prof_step_check": {"en": "Checking", "it": "Controllo"},
    "prof_where": {"en": "profile: {name}, folder: {home}", "it": "profilo: {name}, cartella: {home}"},
    "prof_step_rights": {"en": "What this person may do", "it": "Cosa può fare questa persona"},
    "prof_vault_note": {
        "en": "Shared notes: none (only their own folder), read (they can read your notes, not change them) or write.",
        "it": "Note condivise: none (solo la sua cartella), read (legge le tue note senza cambiarle) o write."},
    "prof_vault_ask": {"en": "Shared notes", "it": "Note condivise"},
    "prof_actions_note": {"en": "Sending, buying and paying: ask (Yes/No buttons on their own chat) or deny (never).",
                          "it": "Inviare, comprare e pagare: ask (pulsanti Sì/No nella sua chat) o deny (mai)."},
    "prof_actions_ask": {"en": "Actions", "it": "Azioni"},
    "prof_mcp_note": {"en": "Mail, calendar, drive and browser are the accounts connected to YOUR Claude. 0 keeps them off.",
                      "it": "Mail, calendario, drive e browser sono gli account collegati al TUO Claude. 0 li lascia spenti."},
    "prof_mcp_ask": {"en": "Give them your connected accounts? 1 = yes, 0 = no",
                     "it": "Gli dai i tuoi account collegati? 1 = sì, 0 = no"},
    "prof_handoff_note": {"en": "Handoffs (docs/handoffs.md): your assistants may pass work, messages, voice notes and photos.",
                          "it": "Passaggi (docs/handoffs.md): i vostri assistenti possono passarsi lavori, messaggi, vocali e foto."},
    "prof_handoff_ask": {"en": "Allow handoffs between you and them? 1 = yes, 0 = no",
                         "it": "Permetti i passaggi tra voi due? 1 = sì, 0 = no"},
    "prof_display_ask": {"en": "Their first name, as the other assistants should call them",
                         "it": "Il suo nome, come lo devono chiamare gli altri assistenti"},
    "prof_voice_ask": {"en": "Language they speak in voice notes", "it": "Lingua in cui parla nei vocali"},
    "prof_step_bot": {"en": "Their Telegram bot", "it": "Il suo bot Telegram"},
    "prof_bot_note": {"en": "Every person needs a bot of their own.", "it": "Ogni persona ha bisogno di un bot suo."},
    "prof_step_folder": {"en": "Their folder", "it": "La sua cartella"},
    "prof_folder_note": {"en": "soul.md and CLAUDE.md are theirs to edit; they start from vault/.agent/profile_template",
                         "it": "soul.md e CLAUDE.md sono suoi da modificare; partono da vault/.agent/profile_template"},
    "prof_check": {"en": "check Telegram: {name} should see a message from @{bot}",
                   "it": "guarda Telegram: {name} dovrebbe vedere un messaggio da @{bot}"},
    "prof_all_set": {"en": "All set. 'python3 install.py remove-profile {name}' stops it. Logs are in {logs}.",
                     "it": "Fatto. 'python3 install.py remove-profile {name}' lo ferma. I log sono in {logs}."},
    "updates_note": {"en": "Updates are automatic: once a day the assistant installs a new version only if it is signed "
                            "by the project and passes a safety check, then tells you what it learned. To change it, "
                            "write /updates notify (only tell me) or /updates off in the chat.",
                     "it": "Gli aggiornamenti sono automatici: una volta al giorno l'assistente installa una nuova "
                           "versione solo se è firmata dal progetto e passa un controllo di sicurezza, poi ti racconta "
                           "cosa ha imparato. Per cambiare, scrivi in chat /updates notify (solo avvisi) o /updates off."},
    "all_set": {"en": "All set. Logs are in {logs}. 'python3 install.py uninstall' stops the bot.",
                "it": "Fatto. I log sono in {logs}. 'python3 install.py uninstall' ferma il bot."},
    # ---- browser ----
    "browser_step": {"en": "Browser (Chrome, optional)", "it": "Browser (Chrome, facoltativo)"},
    "browser_what": {
        "en": "With Claude in Chrome the assistant can look things up, fill in forms and use the sites where you\n"
              "   are logged in, in your own Chrome. Final clicks (send, buy, confirm) always ask you first.",
        "it": "Con Claude in Chrome l'assistente può cercare informazioni, compilare moduli e usare i siti in cui\n"
              "   hai già fatto l'accesso, nel tuo Chrome. I clic finali (invia, compra, conferma) chiedono sempre a te."},
    "browser_no_chrome": {
        "en": "Google Chrome is not installed. Get it from {url}, then run this setup again to add the browser.",
        "it": "Google Chrome non è installato. Scaricalo da {url}, poi rilancia questa installazione per aggiungere "
              "il browser."},
    "browser_ask": {"en": "Set up the browser now?", "it": "Configuro il browser adesso?"},
    "browser_steps": {
        "en": "Chrome opens on the page of the Claude extension. There:\n"
              "   1. click \"Add to Chrome\", then \"Add extension\";\n"
              "   2. click the puzzle icon at the top right and pin Claude;\n"
              "   3. click the Claude icon and log in with the same Claude account you use here.",
        "it": "Chrome si apre sulla pagina dell'estensione Claude. Lì:\n"
              "   1. clicca \"Aggiungi a Chrome\", poi \"Aggiungi estensione\";\n"
              "   2. clicca l'icona del puzzle in alto a destra e fissa Claude;\n"
              "   3. clicca l'icona di Claude e accedi con lo stesso account Claude che usi qui."},
    "browser_open_by_hand": {"en": "If Chrome did not open, open this page by hand: {url}",
                             "it": "Se Chrome non si è aperto, apri questa pagina a mano: {url}"},
    "browser_wait": {"en": "Press Enter when you are done", "it": "Premi Invio quando hai finito"},
    "browser_on": {"en": "browser on (BROWSER=1). More in docs/browser.md",
                   "it": "browser attivo (BROWSER=1). Dettagli in docs/browser.md"},
    "browser_off": {"en": "browser off (BROWSER=0). To add it later see docs/browser.md",
                    "it": "browser spento (BROWSER=0). Per aggiungerlo dopo vedi docs/browser.md"},
    "browser_kept": {"en": "browser: BROWSER={value}, kept from .env", "it": "browser: BROWSER={value}, preso dal .env"},
}


def t(lang, key, **values):
    entry = TEXT[key]
    return (entry.get(lang) or entry["en"]).format(**values)


def code(value):
    """Two-letter language code from a locale value (it_IT.UTF-8, Italian_Italy, en-US), or "" when it says none."""
    value = (value or "").strip().lower()
    if not value or value in ("c", "posix") or value.startswith(("c.", "posix")):
        return ""
    for name, short in NAMES.items():
        if value.startswith(name):
            return short
    return value.split(":")[0][:2]


def system_language(env=None, getlocale=locale.getlocale):
    """The language of this system, supported or not: the first locale setting that names one. get.ps1 passes
    Windows' own (Get-UICulture) in HOMEBRAIN_LANG_DEFAULT."""
    env = os.environ if env is None else env
    for key in ("HOMEBRAIN_LANG_DEFAULT", "LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE"):
        found = code(env.get(key))
        if found:
            return found
    try:
        return code(getlocale()[0]) or "en"
    except (ValueError, TypeError):
        return "en"


def supported(value):
    """The language code if this installer speaks it, else ""."""
    found = code(value)
    return found if found in LANGUAGES else ""
