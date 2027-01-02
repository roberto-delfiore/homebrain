# What's new

Each version has a part in English and one in Italian. After an update the assistant tells you, in your language, what it learned from this file.

## 0.1.16

### en
- If you do not answer a Yes/No question in time, a job working in the background is no longer lost. Its reply has a button: tap it when you are back, within a day, and the assistant goes on from where it stopped. It asks you again before the last step.
- A new conversation starts with the 15 commitments nearest in time. Before, with a long list, some of the nearest could be left out.
- When Claude answers the nightly tidy-up with an error, such as an expired login, the day's chat is kept for the next night. The notebook and the weekly review no longer take such an error for a real answer.
- The morning message gives more weight to what you decided recently than to older notes, and gives deadlines only as they are written. This is in the prompt of new installs; an existing one keeps its own.

### it
- Se non rispondi in tempo a una domanda Sì/No, un lavoro in sfondo non va più perso. Sotto la sua risposta c'è un pulsante: toccalo quando torni, entro un giorno, e l'assistente riprende da dove si era fermato. Prima dell'ultimo passo te lo chiede di nuovo.
- Una nuova conversazione parte con i 15 impegni più vicini nel tempo. Prima, con un elenco lungo, alcuni dei più vicini potevano restare fuori.
- Quando Claude risponde al riordino notturno con un errore, per esempio un accesso scaduto, la chat del giorno resta da parte per la notte dopo. Anche il taccuino e la revisione settimanale non scambiano più un errore per una risposta vera.
- Il messaggio del mattino dà più peso a quello che hai deciso di recente che alle note vecchie, e riporta le scadenze solo come sono scritte. Vale per il prompt delle nuove installazioni; chi lo ha già tiene il suo.

## 0.1.15

### en
- When the plan limit is reached, the assistant keeps what you asked and takes it up by itself after the reset. You no longer have to write it again. At night it waits for the morning, unless you write first; `stop` drops what is waiting.
- In the browser the assistant works in one tab and closes the ones it opened when it is done.
- The nightly tidy-up of a family member's assistant knows where its own files are, so it no longer loses time on folders that are closed to it.
- Two harmless commands are no longer refused: reading part of one of the bot's own files, and asking the usage report for help.
- If you have rules of your own (`EXTRA_RULES`), they now also decide which files the assistant may send in the chat.

### it
- Quando si raggiunge il limite del piano, l'assistente tiene da parte quello che hai chiesto e lo riprende da solo dopo l'azzeramento. Non serve più riscriverlo. Di notte aspetta il mattino, a meno che tu non scriva prima; `stop` cancella quello che è in attesa.
- Nel browser l'assistente lavora in una scheda sola e alla fine chiude quelle che ha aperto.
- Il riordino notturno dell'assistente di un familiare sa dove sono i suoi file, quindi non perde più tempo su cartelle che per lui sono chiuse.
- Due comandi innocui non vengono più rifiutati: leggere una parte di un file del bot e chiedere aiuto al resoconto dei consumi.
- Se hai regole tue (`EXTRA_RULES`), ora decidono anche quali file l'assistente può mandare in chat.

## 0.1.14

### en
- A family member's assistant can put a copy of their files (documents, pictures, 3D models) on the computer's desktop, if you turn it on with `PROFILE_DESKTOP=1`. Nothing already there is replaced or deleted.

### it
- L'assistente di un familiare può mettere sul desktop del computer una copia dei suoi file (documenti, immagini, modelli 3D), se lo attivi con `PROFILE_DESKTOP=1`. Non sostituisce e non cancella niente di quello che c'è già.

## 0.1.13

### en
- When you write again while the assistant is working, it answers everything together. After a restart it no longer answers the first of those messages a second time.

### it
- Quando scrivi di nuovo mentre l'assistente sta lavorando, ti risponde a tutto insieme. Dopo un riavvio non risponde più una seconda volta al primo di quei messaggi.

## 0.1.12

### en
- The assistant of a family member knows from the start which commands it may run, so it loses less time on attempts that are refused. What it may read and do has not changed.
- Putting the cursor in a comment or reply box no longer asks for your Yes. Publishing or sending still does.

### it
- L'assistente di un familiare sa fin dall'inizio quali comandi può usare, così perde meno tempo in tentativi che vengono rifiutati. Quello che può leggere e fare non è cambiato.
- Mettere il cursore nella casella di un commento o di una risposta non chiede più il tuo Sì. Per pubblicare o inviare lo chiede sempre.

## 0.1.11

### en
- Good morning, reminders, scheduled tasks and chat now sound like one person. The assistant greets you once a day, connects a message to what you already said to each other, and does not repeat the same information or the same kind of message every day.
- The assistant remembers the messages it sends on its own, such as today's deadlines, a failed backup or the weekly self-review. When you answer one of them, it knows what you are talking about.
- In a new vault the morning message starts from what matters most that day, instead of following the same order every time.

### it
- Buongiorno, promemoria, compiti a orario e chat adesso sembrano scritti da una persona sola. L'assistente ti saluta una volta al giorno, collega il messaggio a quello che vi siete già detti e non ripete ogni giorno le stesse informazioni o lo stesso tipo di messaggio.
- L'assistente ricorda i messaggi che manda da solo, come le scadenze di oggi, un backup non riuscito o l'auto-analisi settimanale. Quando rispondi a uno di questi, sa di che cosa parli.
- In un vault nuovo il messaggio del mattino parte dalla cosa più importante di quel giorno, invece di seguire sempre lo stesso ordine.

## 0.1.10

### en
- When you add details while a search or another long job is running, the assistant joins them into one job and gives you one answer. Before, each message started its own job, and you got an outdated answer followed by an almost identical one. Browser jobs still run one by one, because they are often different things.
- Before a job, the assistant asks for a detail that would change the result, such as the budget or the size, instead of searching first and asking later. When nothing fits what you asked, it says so and asks what can change, instead of recommending something else.
- To make something that must look like a photo, such as a 3D model, the assistant asks for a good photo first, works with the strongest model, and compares its result with the photo and corrects it before showing it to you.
- A new conversation sees more of what the assistant told you before: its own notes no longer take the place of its replies, so it asks less often for things already said.
- When the internet connection drops, the assistant tries again by itself, twice, if it had not started working on your message yet. If it still fails you get a plain sentence in your language, not a technical error.
- Fewer tokens: instructions that never change are sent once per conversation instead of with every message.
- The assistant keeps seeing a promise that is late, for 14 days; some late promises disappeared from its view. In a new vault, the nightly tidy-up also closes or renews old promises.
- After every update each assistant, also the one of a family member, tells its person in a few words what it learned to do. Before, only the assistant that installed the update said it, and not after a `git pull`.
- For whoever signs releases: signing takes seconds, because `sign_release.py --check` runs every test before.

### it
- Quando aggiungi dettagli mentre è in corso una ricerca o un altro lavoro lungo, l'assistente li unisce in un lavoro solo e ti dà una risposta sola. Prima ogni messaggio faceva partire un lavoro suo, e ricevevi una risposta superata seguita da un'altra quasi uguale. I lavori nel browser vanno ancora uno per uno, perché spesso sono cose diverse.
- Prima di un lavoro l'assistente chiede il dettaglio che cambierebbe il risultato, come il budget o la misura, invece di cercare subito e chiedere dopo. Quando niente corrisponde a quello che hai chiesto lo dice, e chiede che cosa si può cambiare, invece di consigliarti altro.
- Per creare qualcosa che deve somigliare a una foto, come un modello 3D, l'assistente chiede prima una foto adatta, usa il modello più potente e confronta da solo il risultato con la foto, correggendolo prima di mostrartelo.
- Una conversazione nuova vede meglio quello che l'assistente ti ha detto prima: i suoi appunti non prendono più il posto delle risposte, quindi chiede meno spesso cose già dette.
- Quando cade la connessione internet l'assistente riprova da solo, due volte, se non aveva ancora cominciato a lavorare al tuo messaggio. Se non riesce, ricevi una frase semplice nella tua lingua e non un errore tecnico.
- Meno token: le istruzioni che non cambiano mai si mandano una volta per conversazione e non a ogni messaggio.
- L'assistente continua a vedere una promessa in ritardo, per 14 giorni; alcune promesse in ritardo sparivano dalla sua vista. In un vault nuovo, il riordino notturno chiude o rinnova anche le promesse vecchie.
- Dopo ogni aggiornamento ogni assistente, anche quello di un familiare, racconta in poche parole alla sua persona che cosa ha imparato a fare. Prima lo diceva solo l'assistente che installava l'aggiornamento, e non dopo un `git pull`.
- Per chi firma le release: la firma richiede pochi secondi, perché `sign_release.py --check` esegue prima tutti i test.

## 0.1.9

### en
- A conversation stays open longer. The bot measured a session by adding up every step of a reply, so it often closed a small one as if it were too big and started again from zero, writing everything into the cache again. Now it looks at the real size.
- `/usage` counts the cost of each message correctly: when a conversation went on, the cost of the earlier messages was counted again, so the chat looked more expensive than it was.
- A family profile no longer loads the owner's `CLAUDE.md` and Claude Code memory in every session: less of your text in their chat, and about 7,000 tokens less each time. If a profile relied on a rule written there, copy it into the profile's own `CLAUDE.md`.
- A family profile can run the Python scripts its assistant writes, for example to make a 3D model to print, with `PROFILE_SCRIPTS=1` (off by default, macOS only). The system closes the script in: it sees only the profile's folder, writes only next to itself and has no network.
- In a family profile a search given to a helper brings its result back. The guard refused that step, so the search was written twice and then lost.

### it
- Una conversazione resta aperta più a lungo. Il bot misurava una sessione sommando tutti i passaggi di una risposta, così spesso ne chiudeva una piccola come se fosse troppo grande e ripartiva da zero, riscrivendo tutto nella cache. Ora guarda la dimensione reale.
- `/usage` conta bene il costo di ogni messaggio: quando una conversazione continuava, il costo dei messaggi precedenti veniva contato di nuovo, e la chat sembrava più cara di quanto fosse.
- Un profilo di famiglia non carica più a ogni sessione il `CLAUDE.md` e la memoria di Claude Code del titolare: meno testi tuoi nella sua chat, e circa 7.000 token in meno ogni volta. Se un profilo contava su una regola scritta lì, copiala nel `CLAUDE.md` del profilo.
- Un profilo di famiglia può eseguire gli script Python scritti dal suo assistente, per esempio per creare un modello 3D da stampare, con `PROFILE_SCRIPTS=1` (spento di base, solo macOS). Il sistema chiude lo script in un recinto: vede solo la cartella del profilo, scrive solo accanto a sé e non ha rete.
- In un profilo di famiglia una ricerca affidata a un aiutante ora riporta il suo risultato. Il controllo rifiutava quel passaggio, così la ricerca veniva scritta due volte e poi persa.

## 0.1.8

### en
- Background jobs use the strongest model only when a mistake would be costly: health, contracts, taxes, official documents, bank payments, job applications. Searches, shopping, prices and gift ideas run on the lighter model, so the plan lasts longer.
- The guard lets the assistant bring a frozen Chrome to the front, as 0.1.6 promised.

### it
- I lavori in background usano il modello più potente solo quando un errore costerebbe caro: salute, contratti, tasse, documenti ufficiali, pagamenti in banca, candidature. Ricerche, acquisti, prezzi e idee regalo girano sul modello più leggero, così il piano dura di più.
- Il controllo lascia all'assistente portare in primo piano Chrome quando è bloccato, come promesso nella 0.1.6.

## 0.1.7

### en
- Fewer tokens for the same chat. The fixed instructions (soul and rules) now travel in the system prompt, so a new session reads them from the prompt cache instead of writing them again; a session that moved to Opus stays on Opus instead of switching back and forth, and a change of model starts a light new session instead of rewriting the whole history; a session stays open for 55 minutes, the life of the cache, and up to 20 turns.
- When something in the assistant itself goes wrong, it offers to report it and prepares a short report without personal data. After an update it tells you when something you reported has been fixed.
- The guard no longer blocks a progress note written in the same command as a short progress message.

### it
- Meno token per la stessa chat. Le istruzioni fisse (carattere e regole) ora viaggiano nel prompt di sistema, così una sessione nuova le rilegge dalla cache invece di riscriverle; una sessione passata a Opus resta su Opus invece di cambiare modello avanti e indietro, e un cambio di modello apre una sessione nuova e leggera invece di riscrivere tutta la storia; una sessione resta aperta 55 minuti, quanto dura la cache, e fino a 20 scambi.
- Quando qualcosa non va nell'assistente stesso, propone di segnalarlo e prepara una breve segnalazione senza dati personali. Dopo un aggiornamento ti dice se una cosa che avevi segnalato è stata corretta.
- Il controllo non blocca più la nota di avanzamento scritta nello stesso comando di un breve messaggio di aggiornamento.

## 0.1.6

### en
- When a Chrome tab freezes (its screenshots time out), the assistant no longer keeps clicking a button that cannot work: it brings Chrome to the front with `browser.py front` (Mac), reloads the tab and checks it answers. A final click (send, post, pay) is repeated only once, after checking on the page that it did not already go through.

### it
- Quando una scheda di Chrome si blocca (gli screenshot non arrivano), l'assistente non continua a cliccare un pulsante che non può funzionare: porta Chrome in primo piano con `browser.py front` (Mac), ricarica la scheda e controlla che risponda. Un click finale (invio, pubblicazione, pagamento) si ripete una volta sola, dopo aver controllato sulla pagina che non sia già andato a buon fine.

## 0.1.5

### en
- A family profile can be given the Mac Photos library with `PROFILE_PHOTOS=1`: it gets its own index of the photos every night and may look at them and send them, read only. The rest of your home folder stays closed to it.

### it
- A un profilo di famiglia si può dare la libreria Foto del Mac con `PROFILE_PHOTOS=1`: ogni notte riceve il suo indice delle foto e può guardarle e mandarle, in sola lettura. Il resto della tua cartella home gli resta chiuso.

## 0.1.4

### en
- The assistant remembers what happened earlier today too: its memory search now reads the newest messages before it looks, instead of waiting for the night tidy-up.
- Before it says it does not know or does not remember something, it searches first.

### it
- L'assistente si ricorda anche quello che è successo prima, nella stessa giornata: la ricerca nella memoria ora legge i messaggi più recenti prima di cercare, invece di aspettare il riordino della notte.
- Prima di dire che non sa o non si ricorda una cosa, la cerca.

## 0.1.3

### en
- Printing from a family profile: the assistant is told to write the file's path in full, because a path with `$PWD` or another variable is refused and nothing was printed.

### it
- Stampa da un profilo di famiglia: l'assistente sa che il percorso del file va scritto per intero, perché un percorso con `$PWD` o un'altra variabile viene rifiutato e non si stampava niente.

## 0.1.2

### en
- The model is picked for each message: Sonnet for the everyday chat, Opus by itself for money, health, documents, forms, decisions and analyses, even when the week is tight. `CLAUDE_MODEL=opus` keeps Opus for everything, as before.
- The model decides too: Sonnet passes a message to Opus when it sees it needs careful reasoning, and the chat marks the background jobs that touch money, health, documents or payments, which then run on Opus. Nothing to set up, in any language.
- A free first check by words, now built in for Italian too (tax forms, contributions, payments...).
- After a background job replies, the chat goes on in the same conversation instead of starting a new one: less of the plan used, nothing forgotten.

### it
- Il modello si sceglie per ogni messaggio: Sonnet per la chat di tutti i giorni, Opus da solo per soldi, salute, documenti, moduli, decisioni e analisi, anche quando la settimana è stretta. `CLAUDE_MODEL=opus` tiene Opus per tutto, come prima.
- Decide anche il modello: Sonnet passa un messaggio a Opus quando vede che serve un ragionamento attento, e la chat segna i lavori in background su soldi, salute, documenti o pagamenti, che girano su Opus. Niente da configurare, in qualsiasi lingua.
- Un primo controllo gratuito per parole, ora anche in italiano (moduli delle tasse, contributi, pagamenti...).
- Quando un lavoro in background risponde, la chat continua nella stessa conversazione invece di ricominciarne una nuova: meno consumo del piano, niente dimenticato.

## 0.1.1

### en
- When the internet connection drops while a reply is being sent, the assistant tries again by itself.
- If it still cannot get through, it says that the connection dropped instead of a generic technical error, and offers to send the reply again.

### it
- Se la connessione internet cade mentre arriva una risposta, l'assistente riprova da solo.
- Se non ci riesce comunque, dice che è caduta la connessione invece di un generico errore tecnico, e si offre di rimandare la risposta.

## 0.1.0

First public release.

### en
- A personal assistant on Telegram that runs on your computer through the official Claude Code, on your own Claude plan.
- Memory in plain markdown notes, tidied every night; reminders, deadlines and optional morning and weekly summaries.
- Voice notes in and out, transcribed on your computer; photos and documents read and filed.
- Mail, calendar and drive through Claude's connectors, with drafts that are sent only after your Yes; optional mail watch that tells you only about the mail that matters and offers to unsubscribe you from newsletters.
- Websites through Chrome, with your Yes before the final click; printing of PDFs and images; on a Mac, search in your Photos library.
- Watches your plan limits without spending tokens and slows down when the week gets tight.
- A hook checks every action before it runs; updates install only when signed by the project.
- One-command install on macOS (in daily use), Windows and Linux (new), with a step-by-step guide in English and Italian.

### it
- Un assistente personale su Telegram che gira sul tuo computer con Claude Code ufficiale, sul tuo piano Claude.
- Memoria in semplici note markdown, riordinate ogni notte; promemoria, scadenze e, se vuoi, un riepilogo del mattino e uno settimanale.
- Messaggi vocali in entrata e in uscita, trascritti sul tuo computer; foto e documenti letti e archiviati.
- Posta, calendario e documenti tramite i connettori di Claude, con bozze che partono solo dopo il tuo Sì; controllo della posta facoltativo, che ti avvisa solo delle mail che contano e ti propone di disiscriverti dalle newsletter.
- Siti web tramite Chrome, con il tuo Sì prima del clic finale; stampa di PDF e immagini; sul Mac, ricerca nella libreria Foto.
- Tiene d'occhio i limiti del piano senza spendere token e rallenta quando la settimana si fa stretta.
- Un controllo verifica ogni azione prima che parta; gli aggiornamenti si installano solo se firmati dal progetto.
- Installazione con un comando su macOS (in uso ogni giorno), Windows e Linux (nuovi), con una guida passo passo in italiano e in inglese.
