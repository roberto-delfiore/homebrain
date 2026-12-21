# Releases

Every release is signed, and installs update themselves only to signed releases (see [install.md](install.md#updating) and [security.md](security.md#updates)). Updates are automatic by default; the person can choose `/updates notify` or `/updates off`. The model review is extra: the signature is what makes an update trusted.

## What is signed

`release/MANIFEST` lists, one per line:

- `version X.Y.Z`;
- `sensitive <kind> <detail>`: the changes the safety rules flag (guard hook, settings, the updater, new network hosts, new secret reads, download commands, eval, deletions, binaries) that this release declares as intended. The list is cumulative: earlier declarations are carried forward, so an install that skips versions still finds them;
- `file <sha256> <path>`: every file of the release (as in `git archive`), except the manifest and its signature. CRLF line endings hash like LF.

`release/MANIFEST.sig` is its OpenSSH signature with namespace `homebrain-release`. `release/allowed_signers` holds the public key with principal `homebrain-release`. Installs verify with the `allowed_signers` they already have, so a new key reaches them only inside a release signed with the old one (rotation: put the new key line in `allowed_signers`, sign that release with the old key, sign the following ones with the new key).

## The key (once)

```
ssh-keygen -t ed25519 -C homebrain-release -f ~/.ssh/homebrain_release
```

Use a passphrase. Keep a backup of `~/.ssh/homebrain_release` offline (a password manager or an encrypted USB stick): without it there are no more updates for existing installs, except by reinstalling. Then put the public key in `release/allowed_signers` as one line, replacing the placeholder comment:

```
homebrain-release ssh-ed25519 AAAA... homebrain-release
```

While that file has no key line, installs never update automatically.

## Making a release

1. Set `VERSION`, add the `## X.Y.Z` section to `CHANGELOG.md` with `### en` and `### it`, commit. Push the commit to a branch (`git push origin HEAD:release-X.Y.Z`), not to main: installs read `VERSION` on main and would look for a release that is not there yet. If the online tests fail, read the log and fix the cause, also when a second run passes.
2. `python3 scripts/sign_release.py --check` waits for the online tests (`--no-ci` for a fork without them), runs every test on this computer and notes the commit that passed. It needs no key and takes minutes.
3. `python3 scripts/sign_release.py` (`--key <path>` for another key) signs, in seconds. It refuses a tree with uncommitted changes and a commit that step 2 has not passed, compares the release with the previous tag, prints the sensitive changes and asks whether they are intended, writes `release/MANIFEST` and `release/MANIFEST.sig`, checks the signature against the key that installs have now, and commits the two files.
4. `git tag vX.Y.Z && git push origin HEAD:main && git push origin vX.Y.Z`, then `python3 scripts/ci_status.py` again: the release is done when the online tests of the tag have passed too. Installs read `VERSION` on main and download the tag's zip.

## Verify a release by hand

From the unpacked release (or a checkout of the tag), with the key you trust:

```
ssh-keygen -Y verify -f release/allowed_signers -I homebrain-release -n homebrain-release -s release/MANIFEST.sig < release/MANIFEST
```

It prints `Good "homebrain-release" signature` when the manifest is genuine. Then check the files against it (macOS: `shasum -a 256` instead of `sha256sum`):

```
grep '^file ' release/MANIFEST | while read -r _ sum path; do echo "$sum  $path"; done | sha256sum -c --quiet
```

No output means every file matches. For a real check, take `allowed_signers` from a copy you already trust (your install, or an older release), not from the download itself.

## Forks

The update source and its signer belong together. A fork creates its own key, puts it in its `release/allowed_signers`, signs its releases with `scripts/sign_release.py` and sets `UPDATE_URL` to where it publishes `VERSION`, `CHANGELOG.md` and `homebrain-X.Y.Z.zip`; or it sets `AUTO_UPDATE=off`. An install without a manifest of its own (a fork that does not sign, a development copy) never updates automatically, so it cannot lose its changes to upstream.
