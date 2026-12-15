# Photos search (Mac)

Optional and macOS only. Photos in the Photos library have random file names, so the assistant could not find "the photo of the car insurance" by itself. With this turned on it can.

## Turn it on

Add `PHOTOS=1` to `.env`. Every night the tidy-up (`automations/night.py`) writes `.agent/photos.txt` in your vault: one line per photo or video with date, place, people Photos recognised, albums and the file path. Then ask on Telegram: "send me the photo of the passport", "photos from the trip to Rome". The assistant searches the index with grep and sends the best matches. To build it right now: `python3 bot/photos.py index`.

The library is opened read only. Hidden and deleted photos are left out. Photos that live only in iCloud are listed with their large preview when there is one, otherwise marked `(only in iCloud)`. The default library is `~/Pictures/Photos Library.photoslibrary`.

## Permissions

macOS may refuse to let the program read the Photos library. The night log (`.agent/telegram/night.log`) and `python3 bot/photos.py index` then say so in plain words. Fix it in System Settings, Privacy and Security, Full Disk Access: switch on the program that runs the assistant (Terminal, or the Python from the background service), then run it again. Nothing else breaks while it is off.

## Privacy

The index is a private file: it is kept out of git (autosave ignores it) and out of reach of family profiles, because `.agent` is closed to them and so is your home folder. A profile therefore cannot search or open your photos, unless you give it the whole library with `PROFILE_PHOTOS=1` in its `.env.<name>`: then the night tidy-up writes the same index in the profile's own folder, and the profile may read the picture files of the library (never change them, never read its database or the rest of your home folder). Every photo of the library becomes visible to that person, documents and other people included: turn it on only for someone you would hand your phone to. Nothing is sent anywhere except the photos you ask the assistant to send you.
