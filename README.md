# QDVC Meetings

Keep a record of your meetings: when and where they are (a room, a Google
Maps link, or a Microsoft Teams or Zoom link), who is in them, and the notes,
decisions and action items that come out of them. Export a meeting's notes as
a Word document, as Markdown, or as plain text for an email.

This repository holds two native editions of the app, which read and write the
same workspace — a plain folder of small YAML files, one per meeting — so you
can use either, or both, on one folder kept in Git, Syncthing or a cloud drive:

| Edition | Folder | Toolkit | Runs on |
| --- | --- | --- | --- |
| QDVC Meetings for macOS | [`macos/`](macos/README.md) | Swift, SwiftUI and AppKit | macOS 14 Sonoma or later |
| QDVC Meetings for GNOME | [`gnome/`](gnome/README.md) | Python, GTK 4 and libadwaita | Linux with GNOME 46 or later (or any desktop with libadwaita 1.5) |

![The GNOME edition](gnome/docs/screenshots/list-light.png)

## Build and install

From the repository root, on either platform:

```sh
scripts/build-app.sh --install
```

builds the edition for the computer you are on — the `.app` in
`~/Applications` on macOS; on Linux the app under `~/.local`, in Activities and
pinnable to the Dock. Every option is passed on to the edition's own script
(`macos/scripts/build-app.sh`, `gnome/scripts/build-app.sh`); add
`--edition macos` or `--edition gnome` to choose one explicitly. Each
edition's README lists its requirements and options.

## Layout

```
docs/FILE_FORMAT.md     the workspace format: the contract both editions keep
sample-workspace/       nine meetings (one with attachments) to try either edition on
scripts/build-app.sh    builds this platform's edition
macos/                  the macOS edition (Swift package, app bundle script, docs)
gnome/                  the GNOME edition (Python package, install script, docs)
ai-assistance-logs/     records of AI-assisted work on the code
```

The editions share no code: each has its own core library and tests, and
each checks the format against [docs/FILE_FORMAT.md](docs/FILE_FORMAT.md). The
GNOME edition's tests also re-render every file in `sample-workspace/`, which
the macOS edition wrote, and require the same bytes back. **Any change to the
format is a change to both editions**: update the file-format document, both
cores and both test suites together.

## License

No license has been chosen yet. Add a `LICENSE` file before publishing.
