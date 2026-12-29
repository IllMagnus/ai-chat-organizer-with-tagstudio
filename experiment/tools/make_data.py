"""Makes the made-up tags and chats of the experiment library (finish line A2, user's O1 and O4).

    py -3.14 experiment/tools/make_data.py

Writes experiment/data/: tags.json (tags to write by hand into the library's tags.json), chats.csv and
list.json (for `import`), by-hand.json (for chat.json) and plan.json (tags for `newtag`, chats for `add`).
Everything is invented; the same seed gives the same files. No real chats, ids or links.
"""

import csv
import json
import random
import unicodedata
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"
rng = random.Random(1224)
TAIL = "-4444-4444-4444-444444444444"


def tag(name, parents=(), shorthand=None, aliases=(), told_apart=None, category=False):
    return {"name": name, "shorthand": shorthand, "aliases": list(aliases), "parents": list(parents), "disambiguation": told_apart, "category": category}


# ---- made with `newtag`, one command each, the way a user starts
NEWTAG = [
    tag("Platform", category=True),
    tag("Claude", ["Platform"]),
    tag("Perplexity", ["Platform"], "PPX"),
    tag("Character.AI", ["Platform"], "CAI", ["C.AI", "character ai"]),
    tag("Topic", category=True),
    tag("Games", ["Topic"]),
    tag("Vintage Story", ["Games"], "VS", ["VStory"]),
    tag("Minecraft", ["Games"], "MC"),
    tag("Mods", ["Vintage Story"], told_apart="Vintage Story", aliases=["Modding"]),
    tag("Mods", ["Minecraft"], told_apart="Minecraft"),
    tag("RiftLauncher", ["Vintage Story"], aliases=["Rift"]),
    tag("Code", ["Topic"], aliases=["Programming", "Coding"]),
]

# ---- written into tags.json by hand
T = []
T += [tag("Programming Language", category=True), tag("Spoken Language", category=True), tag("Status", category=True), tag("Place", category=True)]
# names that need care in a search: operators, signs, brackets, quotes
for name in ("C", "C#", "C++", "C++ (old)", "F#", ".NET", "R", "Lua", "Python", "Rust", "Go", "SQL", "x_y script", "back\\slash", "a, b; c"):
    T.append(tag(name, ["Programming Language"], told_apart="Programming Language" if name == "Go" else None))
T += [tag("Board Games", ["Games"]), tag("Go", ["Board Games"], told_apart="Board Games", aliases=["Baduk", "Weiqi", "囲碁"])]
for name in ("AND", "or", "Not", "tag:x", "path:here", "[WIP]", "(round)", "{curly}", 'say "hi"', "it's", "50% done", "%PATH%", "$HOME", "`tick`", "1 = 1", "#hash",
             "@home", "-dash", "~tilde", "*star*", "?", "…", "<html>", "a|b", "R&D", "__dunder__", "2026", "3.14"):  # fmt: skip
    T.append(tag(name, ["Status"]))
# other alphabets, accents, emoji, letters that look alike
T += [tag(n, ["Spoken Language"], aliases=a) for n, a in (("Italian", ["Italiano"]), ("English", []), ("日本語", ["Japanese"]), ("한국어", ["Korean"]), ("Русский", ["Russian"]),
                                                        ("العربية", ["Arabic"]), ("Ünïcode", []), ("Straße", []), ("ﬁ ligature", []), ("naïve", []))]  # fmt: skip
T += [tag("🎮", ["Games"], aliases=["gaming"]), tag("👨\u200d👩\u200d👧 Family", ["Topic"]), tag("❤️", ["Status"], aliases=["love"]), tag("Caffè", ["Topic"]), tag("Caffe", ["Topic"])]
# the same names under several parents
T += [tag("Stardew Valley", ["Games"], "SV"), tag("Skyrim", ["Games"]), tag("Windows", ["Topic"], "Win"), tag("Linux", ["Topic"]), tag("Server", ["Topic"]), tag("Home", ["Topic"])]
T += [tag("Mods", [p], told_apart=p) for p in ("Skyrim", "Stardew Valley")]
T += [tag("Saves", [p], told_apart=p, aliases=[f"Saves ({s})"]) for p, s in (("Vintage Story", "VS"), ("Minecraft", "MC"), ("Stardew Valley", "SV"), ("Skyrim", "Skyrim"))]
T += [tag("Launcher", [p], told_apart=p) for p in ("Vintage Story", "Minecraft")]
T += [tag("Setup", [p, "Status"], told_apart=p) for p in ("Windows", "Linux", "Server", "Home")]
T += [tag("Harmony", ["Mods (VS)", "C#"], told_apart="Mods (VS)", aliases=["Lib.Harmony"]), tag("Fabric", ["Mods (MC)"]), tag("Forge", ["Mods (MC)"], aliases=["NeoForge"])]
# two tags with the same shortened name, and an alias that several tags share
T += [tag("Visual Studio", ["Code"], "VS", ["Rift"]), tag("Extensions", ["Visual Studio"], told_apart="Visual Studio")]
# a long chain, a diamond, many parents, many aliases, a very long name
T += [tag("Level 1", ["Topic"])] + [tag(f"Level {n}", [f"Level {n - 1}"]) for n in range(2, 13)]
T += [tag("Science", ["Topic"]), tag("Physics", ["Science"]), tag("Mathematics", ["Science"], "Maths"), tag("Mathematical Physics", ["Physics", "Mathematics"])]
T += [tag("Crossroads", ["Science", "Games", "Caffè", "Level 7", "Italian", "R&D", "Go (Board Games)"])]
T += [tag("Many names", ["Topic"], aliases=[f"name {n}" for n in range(1, 13)])]
T += [tag("A tag with a very long name, " + "which goes on and on, " * 8 + "until here", ["Topic"])]
T += [tag("Ireland", ["Place"], "IE"), tag("Dublin", ["Ireland"]), tag("Galway", ["Ireland"]), tag("Roleplay", ["Topic"], "RP"), tag("Outbreak", ["Roleplay"]),
      tag("Media Tools", ["Topic"]), tag("Stickers", ["Media Tools"]), tag("FFmpeg", ["Media Tools"]), tag("Cloud", ["Topic"], aliases=["VPS", "Oracle Cloud", "OCI"]),
      tag("Personal", ["Topic"]), tag("Unused", ["Topic"]), tag("Lonely")]  # fmt: skip


def forms(tags):
    by_name = {}
    out = []
    short = {t["name"]: t["shorthand"] or t["name"] for t in tags if t["disambiguation"] is None}
    for t in tags:
        d = t["disambiguation"]
        out.append(t["name"] if d is None else f"{t['name']} ({short.get(d) or d.split(' (')[0]})")
        by_name.setdefault(t["name"], []).append(out[-1])
    return out


ALL = NEWTAG + T
FORMS = forms(ALL)
FREE = [f for f in FORMS if f not in ("Unused", "Lonely", "Platform", "Topic", "Claude", "Perplexity", "Character.AI")]
SUBJECTS = ["Vintage Story", "RiftLauncher", "Minecraft", "Ashen Rot", "Translation", "Oracle Cloud", "Stickers", "Ireland", "FFmpeg", "Save editing", "日本語", "Go", "Home server",
            "Physics", "Skyrim", "Chat organization"]  # fmt: skip
WHAT = ["cleanup", "fork and performance", "backup and restore", "worldbuilding sheet", "error when starting", "installation", "first ideas", "comparison of options", "long discussion",
        "question about paths", "Caffè notes", "bug hunt: part {n}", "what's next?", "review & fixes", "crash (again)", "list of 100% safe settings", "it's \"done\"", "🎮 night"]  # fmt: skip


def fields(n):
    out = {}
    if n % 2 == 0:
        out["Date"] = f"2026-{n % 12 + 1:02}-{n % 28 + 1:02}"
    if n % 3 == 0:
        out["Language"] = rng.choice(["C#", "Python", "Lua", "Rust", "English", "Italiano"])
    if n % 17 == 0:
        out["Notes"] = rng.choice(["Line one\nline two\n\nafter an empty line", "100% sure; costs = 5 €", "🎮 " * 5 + "ok", "x" * 500])
    if n % 41 == 0:
        out["Project Name"] = "Key [Lock] = fork"
    return out


def chat(n, platform, title=None, **more):
    number = f"{n:08d}{TAIL}"
    title = title or f"[{rng.choice(SUBJECTS)}] {rng.choice(WHAT).format(n=n)}"
    if platform == "Claude":
        where = {"id": number, "url": f"https://claude.ai/chat/{number}"}
    elif platform == "Perplexity":
        where = {"id": f"Px{n:04d}MadeUpIdForTests00"[:22], "url": f"https://www.perplexity.ai/search/made-up-search-{n}-Px{n:04d}MadeUpIdForTests00"}
    else:
        where = {"id": number, "url": f"https://character.ai/chat/made_up-character-{n % 7}?hist={number}"}
    tags = rng.sample(FREE, rng.choice([0, 1, 1, 2, 2, 3, 3, 4, 5, 8]))
    return {**where, "platform": platform, "title": title, "tags": [platform, *tags] if n % 19 else [], "fields": fields(n), **more}


NFD = unicodedata.normalize("NFD", "[Caffè] naïve résumé, typed in two pieces")
SPECIAL = {  # titles that are hard for file names or for telling chats apart
    1: "[Long] " + "a title that goes on and on, " * 12 + "until here",
    2: 'Forbidden: a/b\\c*d?e"f<g>h|i',
    3: "CON", 4: "nul.txt", 5: ".hidden", 6: "._mac", 7: "echo %PATH% and %TEMP%", 8: "ends with dots...",
    9: NFD, 10: "👨\u200d👩\u200d👧 " * 30, 11: "x", 12: "[العربية] مرحبا بالعالم", 13: "[日本語] 囲碁の質問", 14: "two__underscores__04444444",
    15: "[Same title]", 16: "[Same title]", 17: "[Same title]", 18: "[same TITLE]", 19: "- starts with a dash", 20: "[Straße] ß and ẞ",
}  # fmt: skip

claude = [chat(n, "Claude", SPECIAL.get(n)) for n in range(1, 151)]
others = [chat(n, "Perplexity") for n in range(151, 211)] + [chat(n, "Character.AI") for n in range(211, 251)]
by_hand = [chat(n, "Claude") for n in range(251, 281)]
# ids that share their first 8 characters, two of them with the same title
twins = [{"id": f"77777777-{k}{TAIL[2:]}", "url": f"https://claude.ai/chat/77777777-{k}{TAIL[2:]}", "platform": "Claude", "title": t, "tags": ["Claude"], "fields": {}}
         for k, t in ((1, "[Twins] same title"), (2, "[Twins] same title"), (3, "[Twins] other title"))]  # fmt: skip
by_hand += twins
# the five example chats of the design, added one by one
ADD = [
    ("04444444", "[Vintage Story] KeyLock fork cleanup pass", ["Claude", "vstory", "Mods (VS)", "c#"], ["Language=C#", "Date=2026-12-08"]),
    ("14444444", "[RiftLauncher] installation backup restore", ["Claude", "riftlauncher", "Launcher (VS)"], []),
    ("24444444", "[Outbreak] worldbuilding sheet review", ["Claude", "RP", "Outbreak"], ["Notes=characters\nplaces"]),
    ("34444444", "[Translation] Italian transcription and English translation", ["Claude", "Italiano", "English"], []),
    ("44444444", "[Chat organization] Organizing and labeling chats", ["Claude"], ["Date=2026-12-11"]),
]


def main():
    DATA.mkdir(exist_ok=True)
    (DATA / "tags.json").write_text(json.dumps(T, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    columns = ["url", "title", "tags", "Date", "Language", "Notes", "Project Name"]
    with open(DATA / "chats.csv", "w", encoding="utf-8-sig", newline="") as f:  # as Excel saves "CSV UTF-8", with ";"
        writer = csv.writer(f, delimiter=";")
        writer.writerow(columns)
        for c in claude:
            writer.writerow([c["url"], c["title"], ";".join(t for t in c["tags"] if ";" not in t), *(c["fields"].get(k, "") for k in columns[3:])])
    with_semicolon = [c["id"] for c in claude if any(";" in t for t in c["tags"])]
    (DATA / "list.json").write_text(json.dumps({"format": 1, "chats": others}, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    (DATA / "by-hand.json").write_text(json.dumps(by_hand, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    plan = {"newtag": NEWTAG, "add": [[i + TAIL, *rest] for i, *rest in ADD], "tag_with_semicolon": with_semicolon}
    (DATA / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    print(f"{len(ALL)} tags ({len(NEWTAG)} with newtag), {len(claude) + len(others) + len(by_hand) + len(ADD)} chats; tags with ';' to add by command: {len(with_semicolon)}")


main()
