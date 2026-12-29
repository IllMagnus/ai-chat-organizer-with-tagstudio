"""Finish line A3: does TagStudio's own search find the right chats in the stand-in library?

    py -3.14 experiment/tools/search_check.py expect     writes experiment/searches.md: every search with
                                                         the chats it must find, worked out from chat.json
                                                         and tags.json only, before TagStudio is asked
    <venv python> experiment/tools/search_check.py run   runs the searches with TagStudio's code and compares

The expectations come from rules written here, not from chatlib or TagStudio.
"""

import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LIBRARY = ROOT / "experiment" / "AI Chats"
OUT = ROOT / "experiment" / "searches.md"
sys.stdout.reconfigure(encoding="utf-8")


class Model:
    """The library as chat.json and tags.json describe it."""

    def __init__(self) -> None:
        self.tags = json.loads((LIBRARY / "tags.json").read_text(encoding="utf-8"))["tags"]
        self.chats = json.loads((LIBRARY / "chat.json").read_text(encoding="utf-8"))["chats"]
        short = {}
        for t in self.tags:
            if t["disambiguation"] is None:
                short[t["name"]] = t["shorthand"] or t["name"]
        self.form = {}
        for i, t in enumerate(self.tags):
            d = t["disambiguation"]
            self.form[i] = t["name"] if d is None else f"{t['name']} ({short.get(d) or d.split(' (')[0]})"
        self.children: dict[str, set[str]] = {}
        for i, t in enumerate(self.tags):
            for p in t["parents"]:
                self.children.setdefault(p, set()).add(self.form[i])

    def under(self, *forms: str) -> set[str]:
        """These tags and everything below them."""
        assert all(f in self.form.values() for f in forms), forms
        found, todo = set(), list(forms)
        while todo:
            f = todo.pop()
            if f not in found:
                found.add(f)
                todo += self.children.get(f, ())
        return found

    def tagged(self, *forms: str) -> set[str]:
        tags = self.under(*forms)
        return {c["id"] for c in self.chats if tags & set(c["tags"])}

    def exactly(self, form: str) -> set[str]:
        return {c["id"] for c in self.chats if form in c["tags"]}

    def field(self, text: str, name: str | None = None) -> set[str]:
        return {c["id"] for c in self.chats for n, v in c["fields"].items() if text.lower() in v.lower() and (name is None or n.lower() == name.lower())}

    def path(self, text: str) -> set[str]:
        plain = unicodedata.normalize("NFD", text)
        return {c["id"] for c in self.chats if plain.lower() in unicodedata.normalize("NFD", c["file"]).lower()}


def searches(m: Model) -> list[tuple[str, str, set[str]]]:
    """(what it shows, the search as typed, the chats it must find)"""
    everything = {c["id"] for c in m.chats}
    t = m.tagged
    return [
        ("a parent finds what's below it", '"Vintage Story"', t("Vintage Story")),
        ("a shortened name that two tags share finds both", "VS", t("Vintage Story", "Visual Studio")),
        ("an alias that two tags share finds both", "Rift", t("RiftLauncher", "Visual Studio")),
        ("a name four tags have finds all four", "Mods", t("Mods (VS)", "Mods (MC)", "Mods (Skyrim)", "Mods (SV)")),
        ("the name as it's shown finds one of them (newtag's extra alias)", '"Mods (VS)"', t("Mods (VS)")),
        ("the same for the second one", '"Mods (MC)"', t("Mods (MC)")),
        ("an alias of one of them", "Modding", t("Mods (VS)")),
        ("the same name under two parents, with another parent to choose", 'Setup Linux', t("Setup (Win)", "Setup (Linux)", "Setup (Server)", "Setup (Home)") & t("Linux")),
        ("Go: the language and the board game", "Go", t("Go (Programming Language)", "Go (Board Games)")),
        ("only the board game, by a Japanese alias", "囲碁", t("Go (Board Games)")),
        ("a grandparent", "Games", t("Games")),
        ("the top of a chain of 12 tags", '"Level 1"', t("Level 1")),
        ("the middle of it", '"Level 7"', t("Level 7")),
        ("a tag with two parents that meet again (diamond)", "Science", t("Science")),
        ("one side of the diamond", "Maths", t("Mathematics")),
        ("a tag renamed by hand, by its new name", '"Meeting point"', t("Meeting point")),
        ("and by the old one, kept as an alias", "crossroads", t("Meeting point")),
        ("upper and lower case don't matter", "minecraft", t("Minecraft")),
        ("an underscore instead of the space", "vintage_story", t("Vintage Story")),
        ("a sign in the name", "C#", t("C#")),
        ("brackets in the name need quotes", '"C++ (old)"', t("C++ (old)")),
        ("C++ without the old one", '"C++"', t("C++")),
        ("a tag called AND", '"AND"', t("AND")),
        ("a tag with quotes in its name", "'say \"hi\"'", t('say "hi"')),
        ("a tag that looks like a search word", '"tag:x"', t("tag:x")),
        ("a semicolon and a comma", '"a, b; c"', t("a, b; c")),
        ("an emoji", "🎮", t("🎮")),
        ("the same tag by its alias", "gaming", t("🎮")),
        ("Japanese", "日本語", t("日本語")),
        ("Russian in lower case", "русский", t("Русский")),
        ("accents matter: Caffè", "caffè", t("Caffè")),
        ("accents matter: Caffe", "caffe", t("Caffe")),
        ("ß and SS are the same", "STRASSE", t("Straße")),
        ("a platform", "Perplexity", t("Perplexity")),
        ("two tags together", "Claude Minecraft", t("Claude") & t("Minecraft")),
        ("one or the other", "Ireland OR Physics", t("Ireland") | t("Physics")),
        ("one without the other", "Games NOT Minecraft", t("Games") - t("Minecraft")),
        ("brackets and NOT", "Claude (Rust OR Python) NOT Games", (t("Claude") & (t("Rust") | t("Python"))) - t("Games")),
        ("chats without any tag", "special:untagged", {c["id"] for c in m.chats if not c["tags"]}),
        ("a tag nobody uses", "Unused", set()),
        ("a word that is no tag", "nonsense", set()),
        ("a field with a certain name", 'field:rust[name=language]', m.field("rust", "Language")),
        ("a part of a date", 'field:2026-12[name=date]', m.field("2026-12", "Date")),
        ("a field name with a space, a text with brackets", 'field:"key [lock]"[name="project name"]', m.field("key [lock]", "Project Name")),
        ("a text in any field", 'field:"line two"', m.field("line two")),
        ("a field and a tag", "field:python[name=language] Claude", m.field("python", "Language") & t("Claude")),
        ("the topic in the title", 'path:"[vintage story]"', m.path("[vintage story]")),
        ("a chat by its short id", "path:04444444", m.path("04444444")),
        ("the four chats with the same title", 'path:"[same title]"', m.path("[same title]")),
        ("all chats", "filetype:url", everything),
        ("TagStudio's own tags aren't touched", "Favorite", set()),
    ]


def expect() -> None:
    m = Model()
    title = {c["id"]: c["title"] for c in m.chats}
    lines = [
        "# Searches in the stand-in library (finish line A3)",
        "",
        "Written before TagStudio was asked: which chats each search must find, worked out from chat.json and tags.json.",
        "",
        "| Nr. | What it shows | Search | Chats | For example |",
        "| --- | --- | --- | --- | --- |",
    ]
    data = []
    for n, (what, query, ids) in enumerate(searches(m), 1):
        example = next((title[c["id"]] for c in m.chats if c["id"] in ids), "none")
        cell = lambda s: s.replace("|", "\\|").replace("`", "'")  # noqa: E731
        lines.append(f"| {n} | {cell(what)} | `{cell(query)}` | {len(ids)} | {cell(example[:60])} |")
        data.append({"query": query, "ids": sorted(ids)})
    lines += ["", "<details><summary>All expected ids</summary>", "", "```json", json.dumps(data, ensure_ascii=False), "```", "", "</details>", ""]
    OUT.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    empty = sum(not d["ids"] for d in data)
    print(f"{len(data)} searches written, {empty} of them must find nothing")


def run() -> int:
    sys.path.insert(0, str(ROOT))
    import chatlib

    files = chatlib.load_files(ROOT)
    active = chatlib.find_release(files.compat, files.settings["active"])
    chatlib.load_tagstudio(chatlib.source_dir_of(files, active), active["app_version"], active["db_version"])
    from tagstudio.core.library.alchemy.enums import BrowsingState
    from tagstudio.core.library.alchemy.library import Library

    text = OUT.read_text(encoding="utf-8")
    expected = json.loads(re.search(r"```json\n(.*?)\n```", text, re.DOTALL)[1])
    links = {c["url"]: c["id"] for c in json.loads((LIBRARY / "chat.json").read_text(encoding="utf-8"))["chats"]}
    lib = Library()
    assert lib.open_library(LIBRARY).success
    wrong = 0
    try:
        for n, search in enumerate(expected, 1):
            ids = lib.search_library(BrowsingState.from_search_query(search["query"]), page_size=None).ids
            found = set()
            for entry in lib.get_entries(ids):  # which chat is it? By the link in the file, not by chatlib's records
                name = unicodedata.normalize("NFC", entry.path.as_posix())
                found.add(links[(LIBRARY / name).read_text(encoding="utf-8").split("URL=")[1].strip()])
            ok = found == set(search["ids"]) and len(ids) == len(found)
            wrong += not ok
            print(f"{'PASS' if ok else 'FAIL'}  {n:2}  {len(found):3} chats  {search['query']}")
            if not ok:
                print(f"      missing: {sorted(set(search['ids']) - found)[:5]}  too many: {sorted(found - set(search['ids']))[:5]}")
    finally:
        lib.close()
    result = f"{len(expected) - wrong}/{len(expected)} searches found exactly the expected chats"
    print(result)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(expect() if sys.argv[1:] == ["expect"] else run())
