# Project rules for Claude

Rules specific to this project. My global rules (I1–I5) still apply; a copy is in [docs/working-with-claude.md](docs/working-with-claude.md).

- P1. Read [AI-NOTES.md](AI-NOTES.md) at the start of each session; it is the hub (state, decisions, next steps).
- P2. `start context\` is read-only: never edit, create or delete anything in it. To use one of its files, copy it outside first. Don't run scripts from inside it. It stays local (git-ignored): it holds real chat ids.
- P3. Use full real paths (`C:\Users\damor\...`) in the notes; the username is not treated as private.
- P4. Don't touch the real library `C:\Users\damor\Desktop\Desktop Archive\AI Chats\` until `chatlib.py check` exists and I agree.
- P5. This repo is meant to be public: no real chat ids, private links or secrets in tracked files. Test data uses made-up ids (`04444444-…` to `44444444-…`).
- P6. Commit only when I ask. I review every commit.
