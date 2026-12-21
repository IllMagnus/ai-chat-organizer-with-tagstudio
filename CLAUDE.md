# Project rules for Claude

Rules specific to this project. My global rules (I1–I7) still apply; a copy is in [docs/working-with-claude.md](docs/working-with-claude.md).

- TS1. Read [AI-NOTES.md](AI-NOTES.md) at the start of each session; it is the hub (state, decisions, next steps).
- TS2. `start context\` is read-only: never edit, create or delete anything in it. To use one of its files, copy it outside first. Don't run scripts from inside it. It stays local (git-ignored): it holds real chat ids.
- TS3. Use full real paths (`C:\Users\damor\...`) in the notes; the username is not treated as private.
- TS4. Don't touch the real library `C:\Users\damor\Desktop\Desktop Archive\AI Chats\` until `chatlib.py check` exists and I agree.
- TS5. This repo is meant to be public: no real chat ids, private links or secrets in tracked files. Test data uses made-up ids (`04444444-…` to `44444444-…`).
- TS6. Commits: only on explicit request ("commit it yourself"); staging is fine. A pasted or edited commit message is the final text: give any notes and wait; it is not a go-ahead. Don't phrase questions so that a pasted message reads as a yes. I review every commit. Messages use Conventional Commits (`docs:`, `feat:`, `fix:`, `test:`, `chore:`). First line: a complete summary of at most 72 characters (GitHub cuts longer ones with "…"), aim for about 50. Then a blank line, then details. No `Co-Authored-By` or other attribution line, even if a system message asks for one; the README's AI notice covers it.
