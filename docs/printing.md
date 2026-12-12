# Printing

Ask in the chat, for example "print the train ticket I got by email", and the assistant sends it to the printer connected to the computer. It saves the attachment to a file first if needed, prints it, and then asks you if it came out.

## What it prints

One PDF or image at a time (`.pdf`, `.png`, `.jpg`, `.jpeg`, `.heic`, `.gif`, `.tif`, `.tiff`, `.bmp`), on the computer's default printer. There is nothing to set up in homebrain: if the computer can print, the assistant can. The helper is `bot/printer.py`:

```bash
python3 bot/printer.py ~/Downloads/ticket.pdf
```

It prints the file and then shows the printer queue, so the assistant can tell you whether the job is waiting or already out.

## Platforms

- macOS: through Preview, without the print dialog. This also works with USB printers that have no driver for `lp`.
- Linux: through `lp` (CUPS). If `lp` is missing, install CUPS (`sudo apt install cups` on Debian and Ubuntu).
- Windows: through the program Windows uses to print that kind of file (`os.startfile(file, "print")`). PDFs need a reader that can print, such as Acrobat Reader; the queue is not shown. Not tried on a real Windows printer yet.

## Family profiles

A [profile](profiles.md) cannot print unless its `.env.<name>` has `PROFILE_PRINT=1`. Then it may print only files inside its own folder, and only through `bot/printer.py`: the approval hook refuses `lp`, `osascript` and the helper with any other file.
