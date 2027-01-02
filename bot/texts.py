"""The bot's fixed messages, the ones it sends without asking the model, in every language it speaks.

One dict per language. English is the fallback: a key missing in a language shows in English. The language is
LANGUAGE in .env (chosen as the first step of install.py); a profile inherits it unless its own .env.<name> sets it.
Values are str.format templates: {name} is filled by the caller. Standard library only.
"""

EN = {
    # chat
    "version": "homebrain version {version}.",
    "update_unreachable": "I could not check for updates right now (no connection to the server). I will try again tomorrow.",
    "update_none": "You have the latest version ({version}).",
    "update_checking": "Version {version} is out: I am checking it and, if all is fine, installing it.",
    "update_skipped": "I skipped the update {version}: the safety check was not convinced, so nothing changed. I will "
                      "take the next one.",
    "update_skipped_unsigned": "I skipped an update that did not look like it came from the project; nothing changed.",
    "update_skipped_local": "Version {version} is out, but my code was changed here, so I do not update myself and "
                            "overwrite those changes. Nothing changed.",
    "update_ready": "Version {version} is ready and passed the safety check. Write /update when you want me to "
                    "install it.",
    "updates_mode_on": "Updates are automatic: once a day I check for a new version, verify it and install it.",
    "updates_mode_notify": "I only tell you when a verified new version is ready; you install it with /update.",
    "updates_mode_off": "I do not look for updates by myself; write /update when you want me to check.",
    "updates_usage": "Write /updates on, /updates notify or /updates off.",
    "updates_owner_only": "Updates are managed by the owner of this assistant.",
    "update_failed": "The update to {version} did not work, so I stayed on the old version. Reason: {why}",
    "update_ok": "Updated to version {version}, all good.",
    "handle_error": "I could not handle that message (technical error). Please try again in a moment.",
    "net_lost": "The internet connection dropped while I was working on your message. It is not on your side: "
                "please try again in a few minutes.",
    "net_lost_reply": "The internet connection dropped while I was sending you my reply, so it may have arrived "
                      "cut short or not at all. When the connection is back, write \"repeat\" and I will send it again.",
    "background_net": "A background job stopped because the internet connection dropped. Do you want me to start "
                      "it again?",
    "pending_dropped": "Sorry, I stopped twice while working on this message and could not answer it: \"{text}\". "
                       "Please send it again.",
    "background_error": "A background job stopped because of a technical error. Do you want me to start it again?",
    "jobs_stopped": "Ok, I stopped. Tell me if and how to go on.",
    "attachment_lost": "I could not download your last attachment, even after 3 hours: Telegram does not answer. "
                       "Please send it again.",
    "file_missing": "I could not send the file {name}.",
    "file_refused": "I did not send the file {name}: it has not passed a check of this assistant yet.",
    "new_conversation": "Ok, new conversation.",
    "limit_hit": "I have reached the plan limit, I will be back at {when}. I kept your request and will take it up "
                 "by myself, no need to write it again.",
    "limit_hit_day": "I have reached the plan limit, I will be back on {day} at {when}. I kept your request and will "
                     "take it up by myself, no need to write it again.",
    "limit_hit_soon": "I have reached the plan limit. I kept your request and will try again by myself, no need to "
                      "write it again.",
    "done": "Done.",
    "reload_bad": "The edit to the bot had an error, so I restored the previous version.",
    "reload_ok": "I updated the bot and I am restarting with the new version.",
    # reminders
    "reminder_not_saved": "The reminder was not saved.",
    # drafts and buttons
    "draft_bad_id": "That draft id looks wrong, so I did not send anything. The draft is still in your mailbox.",
    "draft_bad_id_note": "There is no Send button this time: check the draft in your mailbox.",
    "draft_ask": "Shall I send it? Press Send or tell me.",
    "draft_sent": "Sent: {what}.",
    "the_email": "the email",
    "draft_failed": "I could not send it ({why}). The draft is still in your mailbox, you can send it yourself.",
    "draft_error": "I could not send it (technical error). The draft is still in your mailbox.",
    "button_send": "Send",
    "button_keep": "Do not send",
    "approved": "Confirmed.",
    "not_approved": "Not confirmed: nothing was done.",
    "approval_expired": "This question had expired: nothing was done with this tap.",
    "approval_answered": "Already answered.",
    "retry_offer": "My question has expired. When you are here, tap and I will go on from there.",
    "button_retry": "I'm here, go on",
    "retry_started": "I am taking it up again. I will ask you for the Yes again before the last step.",
    "retry_gone": "There is nothing left to take up here. Write to me if you still need it.",
    "approval_which": "Two questions are open: tap Yes or No under the right one.",
    "sending": "Sending.",
    "not_sent": "Not sent: the draft stays in your mailbox.",
    # mail watch (automations/mailwatch.py, /mail)
    "mail_new": "New mail that matters:",
    "mail_unsub_offer": "A newsletter from {sender} arrived. Shall I unsubscribe you? I never delete mail.",
    "mail_yes": "Yes, unsubscribe",
    "mail_no": "No, keep it",
    "mail_unsub_started": "Ok, I am unsubscribing you. I will tell you how it went.",
    "mail_unsub_kept": "Ok, I keep it and will not ask again.",
    "mail_on": "Mail watch is on: every hour from {hours} I tell you only about the mail that matters, and I offer "
               "to unsubscribe you from new newsletters. /mail off stops it.",
    "mail_off": "Mail watch is off. /mail on turns it on (it needs Gmail connected on claude.ai).",
    "mail_usage": "Write /mail on or /mail off.",
    "mail_owner_only": "Mail watch is for the owner of this assistant.",
    # handoffs
    "handoff_not_sent": "The message for {who} did not go out.",
    "handoff_letter_head": "\U0001f48c From {sender}:",
    "handoff_via": "(via {label}'s assistant) ",
    # voice
    "voice_changed": "Voice changed to {spec}.",
    "voice_system": "the system voice",
    "voice_none": "none found for your language",
    "voice_menu": "Current voice: {now}.\nVoices for your language:\n{names}\n"
                  "To change it send /voice <name>, for example /voice Samantha, or ask me to let you hear a few. "
                  "Add /1.15 to speak a little slower. A downloadable voice: ask me and I fetch it.",
    "voice_sample_failed": "I could not play a sample of {spec}.",
    # usage (bot/usage.py)
    "usage_off": "Usage tracking is off (USAGE_CHECK=0 in .env).",
    "usage_none": "No runs recorded in the last {days} days.",
    "usage_total": "Last {days} days: {millions:.1f} million tokens in {runs} runs (cache reads included, so a rough "
                   "measure).",
    "usage_by_source": "By source: {share}.",
    "usage_by_model": "By model: {share}.",
    "usage_by_person": "By person: {share}.",
    "usage_heaviest": "Heaviest runs: {runs}.",
    "usage_weight": "Weight (list price): {cost:.1f}, {each:.2f} per run.",
    "usage_unknown": "Limits unknown (no recent reading).",
    "usage_limits": "Plan usage (read {time}): 5 hour window {session}% (resets {session_reset}), week {week}% "
                    "(resets {week_reset})",
    "usage_pace": ", on pace for {pct}% by the end of the week",
    "usage_level": "; level {level}.",
    "usage_rising": "Heads up: usage is going up ({what}, last {recent} days against the {before} before). "
                    "Ask me for the usage report and I will look at what is behind it.",
    "usage_per_message": "+{pct:.0f}% per chat message",
    "usage_per_day": "+{pct:.0f}% per day overall",
}

IT = {
    "version": "Versione di homebrain: {version}.",
    "update_unreachable": "Ora non riesco a controllare gli aggiornamenti (il server non risponde). Riprovo domani.",
    "update_none": "Hai già l'ultima versione ({version}).",
    "update_checking": "È uscita la versione {version}: la controllo e, se è tutto a posto, la installo.",
    "update_skipped": "Ho saltato l'aggiornamento {version}: il controllo di sicurezza non era convinto, quindi non è "
                      "cambiato niente. Prenderò il prossimo.",
    "update_skipped_unsigned": "Ho saltato un aggiornamento che non sembrava venire dal progetto; non è cambiato niente.",
    "update_skipped_local": "È uscita la versione {version}, ma il mio codice qui è stato modificato, quindi non mi "
                            "aggiorno per non cancellare quelle modifiche. Non è cambiato niente.",
    "update_ready": "La versione {version} è pronta e ha passato il controllo di sicurezza. Scrivi /update quando "
                    "vuoi che la installi.",
    "updates_mode_on": "Gli aggiornamenti sono automatici: una volta al giorno cerco una nuova versione, la controllo "
                       "e la installo.",
    "updates_mode_notify": "Ti avviso soltanto quando è pronta una nuova versione verificata; la installi con /update.",
    "updates_mode_off": "Non cerco aggiornamenti da solo; scrivi /update quando vuoi che controlli.",
    "updates_usage": "Scrivi /updates on, /updates notify oppure /updates off.",
    "updates_owner_only": "Gli aggiornamenti li gestisce il proprietario di questo assistente.",
    "update_failed": "L'aggiornamento alla {version} non è andato, quindi resto sulla versione di prima. Motivo: {why}",
    "update_ok": "Aggiornato alla versione {version}, tutto a posto.",
    "handle_error": "Non riesco a gestire questo messaggio (errore tecnico). Riprova tra un momento.",
    "net_lost": "È caduta la connessione internet mentre lavoravo al tuo messaggio. Non dipende da te: riprova "
                "tra qualche minuto.",
    "net_lost_reply": "È caduta la connessione internet mentre ti mandavo la risposta, quindi forse ti è arrivata "
                      "a metà o non è arrivata. Quando la rete torna scrivimi \"ripeti\" e te la rimando.",
    "background_net": "Un lavoro in background si è fermato perché è caduta la connessione internet. Vuoi che lo "
                      "faccia ripartire?",
    "pending_dropped": "Scusa, mi sono fermato due volte mentre lavoravo a questo messaggio e non sono riuscito a "
                       "risponderti: \"{text}\". Mandamelo di nuovo, per favore.",
    "background_error": "Un lavoro in background si è fermato per un errore tecnico. Vuoi che lo faccia ripartire?",
    "jobs_stopped": "Ok, mi sono fermato. Dimmi tu se e come andare avanti.",
    "attachment_lost": "Non riesco a scaricare il tuo ultimo allegato, nemmeno dopo 3 ore: Telegram non risponde. "
                       "Mandamelo di nuovo, per favore.",
    "file_missing": "Non è stato possibile mandare il file {name}.",
    "file_refused": "Il file {name} non è partito: non ha ancora superato un controllo di questo assistente.",
    "new_conversation": "Ok, nuova conversazione.",
    "limit_hit": "Ho raggiunto il limite del piano, torno alle {when}. La tua richiesta l'ho tenuta da parte e la "
                 "riprendo da solo, non serve riscriverla.",
    "limit_hit_day": "Ho raggiunto il limite del piano, torno il {day} alle {when}. La tua richiesta l'ho tenuta da "
                     "parte e la riprendo da solo, non serve riscriverla.",
    "limit_hit_soon": "Ho raggiunto il limite del piano. La tua richiesta l'ho tenuta da parte e ci riprovo da solo, "
                      "non serve riscriverla.",
    "done": "Fatto.",
    "reload_bad": "La modifica al bot aveva un errore, quindi ho rimesso la versione di prima.",
    "reload_ok": "Ho aggiornato il bot e riparto con la versione nuova.",
    "reminder_not_saved": "Il promemoria non è stato salvato.",
    "draft_bad_id": "L'id della bozza non sembra giusto, quindi non ho inviato niente. La bozza è ancora nella tua "
                    "casella.",
    "draft_bad_id_note": "Questa volta non c'è il pulsante Invia: controlla la bozza nella tua casella.",
    "draft_ask": "La invio? Premi Invia o dimmelo.",
    "draft_sent": "Inviata: {what}.",
    "the_email": "la mail",
    "draft_failed": "Non riesco a inviarla ({why}). La bozza è ancora nella tua casella, puoi inviarla tu.",
    "draft_error": "Non riesco a inviarla (errore tecnico). La bozza è ancora nella tua casella.",
    "button_send": "Invia",
    "button_keep": "Non inviare",
    "approved": "Confermato.",
    "not_approved": "Non confermato: non è stato fatto niente.",
    "approval_expired": "Questa domanda era scaduta: con questo tocco non è stato fatto niente.",
    "approval_answered": "Hai già risposto.",
    "retry_offer": "La mia domanda è scaduta. Quando ci sei, tocca e riprendo da lì.",
    "button_retry": "Sono qui, riprova",
    "retry_started": "Lo riprendo. Prima dell'ultimo passo ti chiedo di nuovo il Sì.",
    "retry_gone": "Qui non c'è più niente da riprendere. Scrivimi se ti serve ancora.",
    "approval_which": "Ci sono due domande aperte: tocca Sì o No sotto quella giusta.",
    "sending": "Invio in corso.",
    "not_sent": "Non inviata: la bozza resta nella tua casella.",
    "mail_new": "Mail nuove che contano:",
    "mail_unsub_offer": "È arrivata una newsletter da {sender}. Vuoi che ti disiscriva? Non cancello mai le mail.",
    "mail_yes": "Sì, disiscrivimi",
    "mail_no": "No, tienila",
    "mail_unsub_started": "Ok, ti disiscrivo. Ti dico com'è andata.",
    "mail_unsub_kept": "Ok, la tengo e non te lo chiedo più.",
    "mail_on": "Il controllo della posta è attivo: ogni ora dalle {hours} ti avviso solo delle mail che contano, e ti "
               "propongo di disiscriverti dalle newsletter nuove. /mail off lo ferma.",
    "mail_off": "Il controllo della posta è spento. /mail on lo accende (serve Gmail collegato su claude.ai).",
    "mail_usage": "Scrivi /mail on oppure /mail off.",
    "mail_owner_only": "Il controllo della posta è del proprietario di questo assistente.",
    "handoff_not_sent": "Il messaggio per {who} non è partito.",
    "handoff_letter_head": "\U0001f48c Da {sender}:",
    "handoff_via": "(tramite l'assistente di {label}) ",
    "voice_changed": "Voce cambiata: {spec}.",
    "voice_system": "la voce di sistema",
    "voice_none": "nessuna trovata per la tua lingua",
    "voice_menu": "Voce attuale: {now}.\nVoci per la tua lingua:\n{names}\n"
                  "Per cambiarla manda /voice <nome>, per esempio /voice Alice, o chiedimi di fartene sentire "
                  "qualcuna. Aggiungi /1.15 per parlare un po' più piano. Una voce scaricabile: chiedimelo e la scarico.",
    "voice_sample_failed": "Non sono riuscito a farti sentire {spec}.",
    "usage_off": "Il controllo dei consumi è spento (USAGE_CHECK=0 nel .env).",
    "usage_none": "Nessuna esecuzione registrata negli ultimi {days} giorni.",
    "usage_total": "Ultimi {days} giorni: {millions:.1f} milioni di token in {runs} esecuzioni (letture dalla cache "
                   "comprese, quindi una misura approssimativa).",
    "usage_by_source": "Per origine: {share}.",
    "usage_by_model": "Per modello: {share}.",
    "usage_by_person": "Per persona: {share}.",
    "usage_heaviest": "Esecuzioni più pesanti: {runs}.",
    "usage_weight": "Peso (prezzo di listino): {cost:.1f}, {each:.2f} per esecuzione.",
    "usage_unknown": "Limiti sconosciuti (nessuna lettura recente).",
    "usage_limits": "Uso dell'abbonamento (letto alle {time}): finestra di 5 ore {session}% (riparte {session_reset}), "
                    "settimana {week}% (riparte {week_reset})",
    "usage_pace": ", di questo passo {pct}% a fine settimana",
    "usage_level": "; livello {level}.",
    "usage_rising": "Attenzione: i consumi stanno salendo ({what}, ultimi {recent} giorni contro i {before} prima). "
                    "Chiedimi il resoconto dei consumi e guardo cosa c'è dietro.",
    "usage_per_message": "+{pct:.0f}% per messaggio in chat",
    "usage_per_day": "+{pct:.0f}% al giorno in tutto",
}

LANGUAGES = {"en": EN, "it": IT}

# Names of the languages a person may choose, for the line that tells the model which one to speak
NAMES = {"en": "English", "it": "Italian", "es": "Spanish", "fr": "French", "de": "German", "pt": "Portuguese",
         "nl": "Dutch", "pl": "Polish", "ro": "Romanian", "ca": "Catalan", "sv": "Swedish", "da": "Danish"}


def language_name(code):
    """The English name of a language code (it -> Italian); an unknown code is returned as it is."""
    code = (code or "").strip()
    return NAMES.get(code.lower()[:2], code) if code else ""


def language_line(code):
    """One line for every prompt: the person's language (LANGUAGE in .env), empty when none was chosen."""
    name = language_name(code)
    return (f"The person's language is {name}: answer in {name} unless they write to you in another language."
            if name else "")


def t(lang, key, **values):
    """The message KEY in LANG, else in English, filled with VALUES."""
    table = LANGUAGES.get((lang or "en").strip().lower()[:2], EN)
    return table.get(key, EN[key]).format(**values)
