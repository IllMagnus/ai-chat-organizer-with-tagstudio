"""Tests for chat.json, tags.json, file names and `init` (M2). No TagStudio code is needed.

Setup: helpers.py and conftest.py; run like test_chatlib.py.
"""

import json
import random
import re
import unicodedata
from pathlib import Path

import pytest

import chatlib
from helpers import RELEASE, REPO, Fake, lines, snapshot

CHAT_ID = "04444444-4444-4444-4444-444444444444"


def tag(name: str, **rest: object) -> dict:
    return {"name": name, **rest}


def chat(n: int = 0, **rest: object) -> dict:
    chat_id = f"{n}4444444-4444-4444-4444-444444444444"
    return {
        "id": chat_id,
        "platform": "Claude",
        "title": f"[Vintage Story] Chat {n}",
        "url": f"https://claude.ai/chat/{chat_id}",
        "tags": [],
        **rest,
    }


VS = tag("Vintage Story", shorthand="VS")
MC = tag("Minecraft")
MODS_VS = tag("Mods", parents=["Vintage Story"], disambiguation="Vintage Story")
MODS_MC = tag("Mods", parents=["Minecraft"], disambiguation="Minecraft")


def tag_problems(*tags: dict) -> list[str]:
    return chatlib.validate_tags({"format": 1, "tags": list(tags)})


def chat_problems(*chats: dict, known: tuple[str, ...] | None = ("Code", "Mods (VS)")) -> list[str]:
    return chatlib.validate_chats({"format": 1, "chats": list(chats)}, known)


# --------------------------------------------------------------------------- the design's examples


def design_examples() -> dict[str, str]:
    """The JSON blocks of design §5 "File formats", by file name."""
    text = (REPO / "docs" / "design.md").read_text(encoding="utf-8")
    return dict(re.findall(r"`(\w+\.json)`[^\n]*:\n\n```json\n(.*?)```", text, re.DOTALL))


def test_design_examples_are_valid_and_written_the_same_way() -> None:
    examples = design_examples()
    assert {"chat.json", "tags.json"} <= examples.keys()
    tags = json.loads(examples["tags.json"])
    chats = json.loads(examples["chat.json"])
    assert chatlib.validate_tags(tags) == []
    assert chatlib.validate_chats(chats, chatlib.Catalog(tags=tags["tags"]).tag_by_form) == []  # the two samples fit together
    assert chatlib.catalog_text(tags) == examples["tags.json"]
    assert chatlib.catalog_text(chats) == examples["chat.json"]
    assert chatlib.Catalog(tags=tags["tags"]).forms == ["Vintage Story", "RiftLauncher", "Mods (VS)", "Code"]


# --------------------------------------------------------------------------- names and links


@pytest.mark.parametrize(
    ("a", "b"),
    [("Vintage Story", "vintage_story"), ("Caffè", "CAFFE\u0300"), ("Straße", "STRASSE"), (" Mods ", "mods"), ("ПРИВЕТ", "привет")],
)
def test_tag_key_compares_like_tagstudio(a: str, b: str) -> None:
    assert chatlib.tag_key(a) == chatlib.tag_key(b)


def test_tag_key_keeps_accents_apart() -> None:
    assert chatlib.tag_key("Caffè") != chatlib.tag_key("Caffe")


@pytest.mark.parametrize("bad", ["", " ", " x", "x ", "a\nb", "a\tb", "a\x00b", "\u200b", "a\u2028b", "\ud800", None, 5, ["x"]])
def test_not_one_line(bad: object) -> None:
    assert not chatlib._is_line(bad)


@pytest.mark.parametrize("good", ["x", "C++ (old)", "🎮", "it's \"quoted\"", "日本語が", "a  b", "50%", "AND"])
def test_one_line(good: str) -> None:
    assert chatlib._is_line(good)


@pytest.mark.parametrize(
    "bad",
    [
        "file:///C:/Windows/System32/calc.exe",
        "javascript:alert(1)",
        "claude.ai/chat/x",
        "https://",
        "https:///x",
        "https://claude.ai/chat/a b",
        "https://claude.ai/\r\nIconFile=x",
        "https://claude.ai/caffè",
        "http://[bad/",
        "\\\\server\\share",
        " https://claude.ai/x",
        "",
        None,
    ],
)
def test_links_that_are_refused(bad: object) -> None:
    assert not chatlib._is_url(bad)


@pytest.mark.parametrize("good", ["https://claude.ai/chat/x", "http://localhost:8080/a?b=c#d", "HTTPS://character.ai/chat/a_b?hist=1%20"])
def test_links_that_are_accepted(good: str) -> None:
    assert chatlib._is_url(good)


@pytest.mark.parametrize(
    "bad",
    [
        "x.url",
        "chats/a/b.url",
        "chats/../../evil.url",
        "chats/..\\..\\evil.url",
        "../chats/a.url",
        "/chats/a.url",
        "C:/chats/a.url",
        "chats/a.txt",
        "chats/a.url:stream.url",
        "chats/.url",
        "chats/a.url ",
        "chats\\a.url",
        "",
        7,
    ],
)
def test_file_keys_that_could_hit_another_file_are_refused(bad: object) -> None:
    assert not chatlib._is_chat_file(bad)


def test_file_key_accepted() -> None:
    assert chatlib._is_chat_file("chats/[Vintage Story] KeyLock fork cleanup__04444444.url")
    assert chatlib._is_chat_file("chats/Caffè 🎮__04444444.URL")


# --------------------------------------------------------------------------- file names (S6)


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("[Vintage Story] KeyLock fork cleanup", "[Vintage Story] KeyLock fork cleanup"),
        ('a/b\\c:d*e?f"g<h>i|j', "a_b_c_d_e_f_g_h_i_j"),
        ("Caffe\u0300", "Caffè"),  # e + accent becomes one character (NFC), as TagStudio needs it on disk
        ("\u212belvin", "Åelvin"),  # the Angstrom sign, which TagStudio couldn't find on disk
        ("100% cotton", "100% cotton"),
        ("echo %PATH%", "echo _PATH_"),
        (".hidden", "_.hidden"),
        ("._mac", "_._mac"),
        ("CON", "_CON"),
        ("nul.txt", "_nul.txt"),
        ("COM1 .x", "_COM1 .x"),
        ("Contest", "Contest"),
        ("ends with dots...", "ends with dots..."),
        ("🎮 game", "🎮 game"),
    ],
)
def test_file_title(title: str, expected: str) -> None:
    assert chatlib.file_title(title) == expected


def utf16_length(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


@pytest.mark.parametrize("title", ["x" * 121, "🎮" * 61, "x" * 118 + "👨\u200d👩\u200d👧", "word " * 40, "é" * 300, "語" * 71, "👨\u200d👩\u200d👧 " * 30])
def test_long_titles_are_cut_and_marked(title: str) -> None:
    text = chatlib.file_title(title)
    assert utf16_length(text) <= chatlib.TITLE_LIMIT and len(text.encode("utf-8")) <= chatlib.TITLE_BYTES
    assert len(chatlib.chat_file_name(title, CHAT_ID).encode("utf-8")) <= 255
    assert text.endswith("…") and text[-2] not in " \u200d\ufe0f"
    text.encode("utf-8")  # no half emoji


@pytest.mark.parametrize("title", ["x" * 120, "é" * 105, "語" * 70])
def test_titles_at_the_limit_are_not_cut(title: str) -> None:
    assert chatlib.file_title(title) == title


def test_chat_file_name_and_longer_ids_on_a_clash() -> None:
    first = chatlib.chat_file_name("[A] b", CHAT_ID)
    assert first == "[A] b__04444444.url"
    taken = {chatlib.file_key(first)}
    second = chatlib.chat_file_name("[a] B", "04444444-9999-4444-4444-444444444444", taken)  # same name for Windows
    assert second == "[a] B__04444444-999.url"
    taken.add(chatlib.file_key(second))
    assert chatlib.chat_file_name("[A] b", "short", taken) == "[A] b__short.url"
    every_name = {chatlib.file_key(f"x__{short}.url") for short in chatlib.id_prefixes(CHAT_ID)}
    with pytest.raises(chatlib.ChatlibError, match="No free file name"):
        chatlib.chat_file_name("x", CHAT_ID, every_name)


def test_ids_with_odd_characters_give_safe_names() -> None:
    assert chatlib.id_prefixes("ab/cd?e.f_g-h:i") == ["ab_cd_e.", "ab_cd_e.f_g-", "ab_cd_e.f_g-h_i"]


def test_name_fits() -> None:
    assert chatlib.name_fits("[A] b__04444444.url", "[A] b", CHAT_ID)
    assert chatlib.name_fits("[A] b__04444444-444.url", "[A] b", CHAT_ID)
    assert not chatlib.name_fits("[A] c__04444444.url", "[A] b", CHAT_ID)
    assert not chatlib.name_fits("[A] b__0444.url", "[A] b", CHAT_ID)


@pytest.mark.parametrize("title", ["What now?", "a__b", "__", "_", "x_", "plain", "04444444", "a?__?"])
def test_the_short_id_is_found_in_every_file_name(title: str) -> None:
    """A title that ends in "?" gives three underscores in a row: x___04444444.url."""
    for name in (f"{chatlib.file_title(title)}__{short}.url" for short in chatlib.id_prefixes(CHAT_ID)):
        assert set(chatlib.short_ids_in(name)) & set(chatlib.id_prefixes(CHAT_ID)), name
    assert "_ab__cd" in chatlib.short_ids_in("x___ab__cd.url")  # an id may have underscores itself


def test_url_file_content_and_reading_it_back(scratch: Path) -> None:
    path = scratch / "a.url"
    url = f"https://claude.ai/chat/{CHAT_ID}"
    path.write_bytes(chatlib.url_file_content(url))
    assert path.read_bytes() == f"[InternetShortcut]\r\nURL={url}\r\n".encode() and len(path.read_bytes()) == 85
    assert chatlib.read_url_file(path) == url
    path.write_text(f"[{{000214A0-0000}}]\nProp3=19,11\n[InternetShortcut]\nIDList=\nurl = no\nURL={url}\nHotKey=0\n", "utf-8")
    assert chatlib.read_url_file(path) == url  # as Windows rewrites it when its properties are changed
    path.write_text(f"[Other]\nURL={url}\n", "utf-8")
    assert chatlib.read_url_file(path) is None
    path.write_bytes(b"\xff\xfe\x00")
    assert chatlib.read_url_file(path) is None


# --------------------------------------------------------------------------- tags.json


def test_valid_tags() -> None:
    assert tag_problems() == []
    assert tag_problems(VS, MC, MODS_VS, MODS_MC, tag("RiftLauncher", aliases=["Rift"], parents=["Vintage Story"])) == []


def test_forms_are_worked_out_whatever_the_order() -> None:
    deep = tag("Harmony", parents=["Mods (VS)"], disambiguation="Mods (VS)")
    tags = [deep, MODS_MC, MODS_VS, MC, VS]
    assert tag_problems(*tags) == []
    # the parent's shortened name, or its plain name: TagStudio shows only one level (tag_cache.py)
    assert chatlib.Catalog(tags=tags).forms == ["Harmony (Mods)", "Mods (Minecraft)", "Mods (VS)", "Minecraft", "Vintage Story"]


@pytest.mark.parametrize(
    ("tags", "expected"),
    [
        ([tag("")], "tags[0]: 'name' must be one line"),
        ([tag(" x")], "'name' must be one line"),
        ([{"shorthand": "x"}], "key 'name' is missing"),
        ([tag("x", colour="red")], "tag 'x': unknown key 'colour'"),
        ([tag("x", aliases="y")], "'aliases' must be a list"),
        ([tag("x", aliases=["y", 5])], "alias 5 must be one line"),
        ([tag("x", aliases=["y", "Y", "y"])], "alias 'y' is listed twice"),  # "y" and "Y" are two aliases for TagStudio
        ([tag("x", category="yes")], "'category' must be true or false"),
        ([tag("x", ts_id=5)], "'ts_id' must be null or TagStudio's tag id (1000 or higher)"),
        ([tag("x", ts_id=True)], "'ts_id' must be null"),
        ([tag("x", ts_id=1000), tag("y", ts_id=1000)], "tag 'y': ts_id 1000 is also the id of 'x'"),
        ([tag("x"), tag("x")], "2 tags are named 'x': each needs a disambiguation"),
        ([VS, tag("Mods"), MODS_VS], "2 tags are named 'Mods': each needs a disambiguation"),
        ([VS, MODS_VS, MODS_VS], "two tags are shown as 'Mods (VS)'"),
        ([VS, tag("Visual Studio", shorthand="VS"), MODS_VS, tag("Mods", parents=["Visual Studio"], disambiguation="Visual Studio")],
         "two tags are shown as 'Mods (VS)'"),
        ([VS, MODS_VS, tag("Mods (VS)")], "two tags are shown as 'Mods (VS)'"),
        ([tag("Vintage Story"), tag("vintage_story")], "are the same for TagStudio's search"),
        ([tag("x", parents=["y"])], "parent 'y' isn't in tags.json"),
        ([VS, tag("x", parents=["vintage story"])], "(did you mean 'Vintage Story'?)"),
        ([VS, MC, MODS_VS, MODS_MC, tag("x", parents=["Mods"])], "(did you mean 'Mods (VS)' or 'Mods (Minecraft)'?)"),
        ([VS, tag("x", parents=["Vintage Story", "Vintage Story"])], "parent 'Vintage Story' is listed twice"),
        ([tag("x", parents=["x"])], "'x' is its own parent"),
        ([VS, MC, tag("x", parents=["Minecraft"], disambiguation="Vintage Story")], "must be one of its parents"),
        ([tag("x", disambiguation="gone")], "disambiguation 'gone' must be one of its parents"),
        ([tag("a", parents=["b"]), tag("b", parents=["a"])], "parent loop: a -> b -> a"),
        ([tag("a", parents=["b"]), tag("b", parents=["c"]), tag("c", parents=["a"])], "parent loop: a -> b -> c -> a"),
        ([tag("Favorite")], "TagStudio has a built-in tag with this name"),
        ([tag("meta_tags")], "TagStudio has a built-in tag with this name"),
        (["x"], "tags[0] must be an object"),
    ],
)
def test_bad_tags_are_refused(tags: list, expected: str) -> None:
    problems = tag_problems(*tags)
    assert any(expected in p for p in problems), problems


def test_loop_through_disambiguations() -> None:
    a = tag("a", parents=["b (a)"], disambiguation="b (a)")
    b = tag("b", parents=["a (b)"], disambiguation="a (b)")
    problems = tag_problems(a, b)
    assert problems and all("isn't in tags.json" in p for p in problems)  # neither can be worked out: refused, no hang


def test_two_separate_loops_are_both_named_once() -> None:
    tags = [tag("a", parents=["b"]), tag("b", parents=["a"]), tag("c", parents=["d"]), tag("d", parents=["c"]), tag("e", parents=["a"])]
    assert len([p for p in tag_problems(*tags) if "parent loop" in p]) == 2


def test_a_diamond_is_not_a_loop_and_deep_chains_work() -> None:
    diamond = [tag("top"), tag("l", parents=["top"]), tag("r", parents=["top"]), tag("low", parents=["l", "r"])]
    assert tag_problems(*diamond) == []
    chain = [tag("t0")] + [tag(f"t{i}", parents=[f"t{i - 1}"]) for i in range(1, 3000)]
    assert tag_problems(*chain) == []


# --------------------------------------------------------------------------- chat.json


def test_valid_chats() -> None:
    assert chat_problems() == []
    assert chat_problems(chat(0, tags=["Code"], fields={"Language": "C#", "Note": "two\nlines"}), chat(1)) == []


@pytest.mark.parametrize(
    ("chats", "expected"),
    [
        ([chat(id="a b")], "chats[0]: 'id' must be the platform's chat id"),
        ([chat(id="")], "'id' must be"),
        ([chat(url="file:///C:/x.exe")], "'url' must be a link starting with http"),
        ([chat(title="a\nb")], "'title' must be one line"),
        ([chat(file="../x.url")], "'file' must be null or a file directly in chats/"),
        ([chat(tags="Code")], "'tags' must be a list"),
        ([chat(tags=["Code", "code"])], "tag 'code' is listed twice"),
        ([chat(tags=["Cod"])], "1 chat uses the tag 'Cod', which isn't in tags.json (did you mean 'Code'?)"),
        ([chat(0, tags=["Nope"]), chat(1, tags=["Nope"])], "2 chats use the tag 'Nope'"),
        ([chat(tags=["Mods"])], "(did you mean 'Mods (VS)'?)"),
        ([chat(tags=["Code (VS)"])], "(did you mean 'Code'?)"),
        ([chat(fields=["x"])], "'fields' must be an object"),
        ([chat(fields={"x": 5})], "field 'x' must be a text"),
        ([chat(fields={"x": ""})], "field 'x' must be a text"),
        ([chat(fields={"x": "a\x00"})], "field 'x' must be a text"),
        ([chat(fields={" x": "a"})], "field \" x\" must be one line"),
        ([chat(fields={"Date": "a", "date": "b"})], "field 'date' is listed twice"),
        ([chat(0), chat(0)], "chat 04444444-4444-4444-4444-444444444444 is listed twice"),
        ([chat(0), chat(1, url=chat(0)["url"])], "has the same url as chat 04444444"),
        ([chat(0, file="chats/A.url"), chat(1, file="chats/a.URL")], "has the same file as chat 04444444"),
        ([{k: v for k, v in chat().items() if k != "tags"}], "key 'tags' is missing"),
        ([{**chat(), "colour": 1}], "unknown key 'colour'"),
        ([5], "chats[0] must be an object"),
    ],
)
def test_bad_chats_are_refused(chats: list, expected: str) -> None:
    problems = chat_problems(*chats)
    assert any(expected in p for p in problems), problems


def test_unknown_tags_are_not_reported_when_tags_json_is_broken() -> None:
    assert chat_problems(chat(tags=["Anything"]), known=None) == []


def test_problem_lists_are_cut_short() -> None:
    text = chatlib.problem_list("Problems", [str(n) for n in range(50)])
    assert text.count("\n") == chatlib.PROBLEMS_SHOWN + 1 and text.endswith("- ... and 30 more")


# --------------------------------------------------------------------------- the catalog and its files


def write(folder: Path, name: str, data: object) -> None:
    (folder / name).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def test_missing_optional_keys_get_defaults_and_are_written(scratch: Path) -> None:
    write(scratch, "tags.json", {"format": 1, "tags": [{"name": "Code"}]})
    write(scratch, "chat.json", {"format": 1, "chats": [chat(tags=["Code"])]})
    catalog = chatlib.load_catalog(scratch)
    assert catalog.tags == [{"name": "Code", **chatlib.TAG_DEFAULTS}]
    assert catalog.chats[0]["file"] is None and catalog.chats[0]["fields"] == {}
    assert list(json.loads(chatlib.catalog_text(catalog.documents()["chat.json"]))["chats"][0]) == list(chatlib.CHAT_RULES)
    catalog.tags[0]["aliases"].append("x")
    assert chatlib.TAG_DEFAULTS["aliases"] == []  # the defaults themselves never change


def test_accents_typed_in_two_ways_are_the_same_tag(scratch: Path) -> None:
    write(scratch, "tags.json", {"format": 1, "tags": [{"name": unicodedata.normalize("NFD", "Caffè")}]})
    write(scratch, "chat.json", {"format": 1, "chats": [chat(tags=[unicodedata.normalize("NFC", "Caffè")])]})
    catalog = chatlib.load_catalog(scratch)
    assert catalog.tags[0]["name"] == catalog.chats[0]["tags"][0] == "Caffè"


def test_problems_of_both_files_are_listed_together(scratch: Path) -> None:
    write(scratch, "tags.json", {"format": 1, "tags": [{"name": ""}]})
    write(scratch, "chat.json", {"format": 1, "chats": [chat(url="x")]})
    with pytest.raises(chatlib.CheckStop) as caught:
        chatlib.load_catalog(scratch)
    assert "tags.json: tags[0]" in str(caught.value) and "'url' must be" in str(caught.value)
    assert caught.value.exit_code == chatlib.EXIT_CHECK


def test_a_missing_file_names_init(scratch: Path) -> None:
    write(scratch, "tags.json", {"format": 1, "tags": []})
    with pytest.raises(chatlib.CheckStop, match="chat.json not found(.|\n)*`init` makes a missing file"):
        chatlib.load_catalog(scratch)


@pytest.mark.parametrize("text", ["", "[]", "{", '{"format": 1, "chats": [], "chats": []}', '{"format": 2, "chats": []}', "null"])
def test_broken_chat_json_is_refused(scratch: Path, text: str) -> None:
    write(scratch, "tags.json", {"format": 1, "tags": []})
    (scratch / "chat.json").write_text(text, encoding="utf-8")
    with pytest.raises(chatlib.CheckStop):
        chatlib.load_catalog(scratch)


def test_a_file_in_another_encoding_says_what_to_do(scratch: Path) -> None:
    write(scratch, "tags.json", {"format": 1, "tags": []})
    (scratch / "chat.json").write_text('{"format": 1, "chats": []}', encoding="utf-16")
    with pytest.raises(chatlib.CheckStop, match="save it again as UTF-8"):
        chatlib.load_catalog(scratch)


def test_a_copy_can_be_changed_without_touching_the_original() -> None:
    catalog = chatlib.Catalog([chat(tags=["Code"], fields={"a": "b"})], [tag("Code")])
    other = catalog.copy()
    other.chats[0]["tags"].append("x")
    other.chats[0]["fields"]["a"] = "c"
    other.tags[0]["aliases"].append("y")
    assert catalog.chats[0]["tags"] == ["Code"] and catalog.chats[0]["fields"] == {"a": "b"} and catalog.tags[0]["aliases"] == []


def test_written_files_read_back_the_same_with_random_texts(scratch: Path) -> None:
    """Whatever texts are allowed, writing and reading must give the same data."""
    rng = random.Random(4)
    letters = "abcXYZ 0189\"'\\/{}[]():,;#%&=+-_.~`^|<>?*!@$€èéüßøñçñ日本語が한국🎮👨👩\u0301\u200d\ufe0f"

    def text(extra: str = "") -> str:
        while True:
            value = chatlib.nfc("".join(rng.choice(letters + extra) for _ in range(rng.randint(1, 40)))).strip()
            if chatlib._is_line(value) or (extra and chatlib._is_field_text(value)):
                return value

    tags = {chatlib.tag_key(name): name for name in (text() for _ in range(200))}
    names = [name for key, name in tags.items() if key not in chatlib.BUILT_IN_TAGS]
    entries = [tag(name, shorthand=rng.choice([None, text()]), aliases=[text()]) for name in names]
    chats = [
        chat(n, id=f"id-{n:05}", url=f"https://claude.ai/chat/id-{n:05}", title=text(), tags=rng.sample(names, 3), fields={"a": text("\n\t")})
        for n in range(200)
    ]
    catalog = chatlib.Catalog(chats, entries)
    assert catalog.problems() == []
    for name, document in catalog.documents().items():
        chatlib.write_file(scratch / name, chatlib.catalog_text(document).encode("utf-8"))
    again = chatlib.load_catalog(scratch)
    assert again.chats == catalog.chats and again.tags == catalog.tags


def test_a_layout_mistake_would_write_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    document = chatlib.Catalog(tags=[tag("x")]).documents()["tags.json"]
    monkeypatch.setattr(chatlib.json, "loads", lambda text: {"format": 1, "tags": []})
    with pytest.raises(chatlib.ChatlibError, match="nothing was written"):
        chatlib.catalog_text(document)


# --------------------------------------------------------------------------- check reads the library's own files


def test_check_validates_the_library_files(fake: Fake) -> None:
    assert any("not in this library yet" in t for t in lines(fake.check(), "SKIP"))
    chatlib.run_init(fake.base, library=fake.library)
    assert any("chat.json (0 chats) and tags.json (0 tags) are valid" in t for t in lines(fake.check(), "OK"))
    write(fake.library, "chat.json", {"format": 1, "chats": [chat(tags=["Nope"])]})
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_CHECK
    assert "'Nope', which isn't in tags.json" in lines(report, "STOP")[0]


# --------------------------------------------------------------------------- init


def test_init_in_a_tagstudio_library(fake: Fake) -> None:
    ignore = fake.library / ".TagStudio" / ".ts_ignore"
    ignore.write_bytes(b"# mine\r\n*.json")  # Windows line ends, none at the end
    report = chatlib.run_init(fake.base, library=fake.library)
    assert report.exit_code == chatlib.EXIT_OK, report.render()
    assert ignore.read_bytes() == b"# mine\r\n*.json\r\n# chatlib's lock file and backups\r\n.chatlib\r\n"
    assert chatlib.read_json(fake.library / "chat.json") == {"format": 1, "chats": []}
    assert chatlib.read_json(fake.library / "tags.json") == {"format": 1, "tags": []}
    assert (fake.library / "chats").is_dir() and (fake.library / ".chatlib").is_dir()
    assert not list(fake.library.rglob("*.tmp"))
    assert fake.check().exit_code == chatlib.EXIT_OK and not lines(fake.check(), "WARN")


def test_init_again_changes_nothing(fake: Fake) -> None:
    chatlib.run_init(fake.base, library=fake.library)
    before = snapshot(fake.library)
    report = chatlib.run_init(fake.base, library=fake.library)
    assert report.exit_code == chatlib.EXIT_OK and not lines(report, "MADE")
    assert snapshot(fake.library) == before
    assert fake.state() is None  # it never looks for new releases (conftest's no_network fails the test if it does)


def test_init_never_overwrites(fake: Fake) -> None:
    write(fake.library, "chat.json", {"format": 1, "chats": [chat()]})
    report = chatlib.run_init(fake.base, library=fake.library)
    assert report.exit_code == chatlib.EXIT_OK, report.render()
    assert len(chatlib.load_catalog(fake.library).chats) == 1


def test_init_changes_nothing_when_an_existing_file_is_broken(fake: Fake) -> None:
    write(fake.library, "chat.json", {"format": 1, "chats": [chat(tags=["Lost"])]})  # its tags.json is gone
    before = snapshot(fake.library)
    with pytest.raises(chatlib.CheckStop, match="'Lost', which isn't in tags.json(.|\\n)*Earlier copies"):
        chatlib.run_init(fake.base, library=fake.library)
    assert snapshot(fake.library) == before


def test_init_adds_the_line_after_a_byte_order_mark(fake: Fake) -> None:
    ignore = fake.library / ".TagStudio" / ".ts_ignore"
    ignore.write_bytes(b"\xef\xbb\xbf")
    chatlib.run_init(fake.base, library=fake.library)
    assert chatlib.ts_ignore_has_chatlib(fake.library)


def test_init_without_a_ts_ignore_makes_one(fake: Fake) -> None:
    (fake.library / ".TagStudio" / ".ts_ignore").unlink()
    chatlib.run_init(fake.base, library=fake.library)
    assert chatlib.ts_ignore_has_chatlib(fake.library)


def test_init_refuses_a_folder_with_other_files(fake: Fake) -> None:
    folder = fake.root / "documents"
    folder.mkdir()
    (folder / "taxes.xlsx").write_text("x")
    before = snapshot(folder)
    with pytest.raises(chatlib.UsageError, match=r"holds other files \(taxes\.xlsx\) and isn't a TagStudio library"):
        chatlib.run_init(fake.base, library=folder)
    assert snapshot(folder) == before


def test_init_refuses_a_file_and_a_folder_in_nowhere(fake: Fake) -> None:
    with pytest.raises(chatlib.UsageError, match="is a file"):
        chatlib.run_init(fake.base, library=fake.base / "settings.json")
    with pytest.raises(chatlib.UsageError, match="doesn't exist: make it first"):
        chatlib.run_init(fake.base, library=fake.root / "no" / "where")
    assert not (fake.root / "no").exists()


def test_init_needs_a_library(fake: Fake) -> None:
    with pytest.raises(chatlib.UsageError, match="No library chosen"):
        chatlib.run_init(fake.base)


def test_init_stops_when_check_stops(fake: Fake) -> None:
    fake.set_library_db(503)
    before = snapshot(fake.library)
    report = chatlib.run_init(fake.base, library=fake.library)
    assert report.exit_code == chatlib.EXIT_CHECK and "Nothing was changed" in report.render()
    assert snapshot(fake.library) == before


def test_init_makes_settings_for_this_computer(fake: Fake, monkeypatch: pytest.MonkeyPatch) -> None:
    (fake.base / "settings.json").unlink()
    monkeypatch.setenv("LOCALAPPDATA", str(fake.root / "local"))
    (fake.root / "local" / "Programs").mkdir(parents=True)
    fake.app.rename(fake.root / "local" / "Programs" / "TagStudio")
    report = chatlib.run_init(fake.base, library=fake.library)
    assert report.exit_code == chatlib.EXIT_OK, report.render()
    settings = fake.settings()
    assert settings["active"] == RELEASE and settings["library_dir"] is None
    assert chatlib.validate_settings(settings) == []


def test_main_init(fake: Fake, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    monkeypatch.setattr(chatlib, "SCRIPT_DIR", fake.base)
    monkeypatch.setattr(chatlib, "rerun_in_venv", lambda base_dir, argv: None)  # tested for real in test_tagstudio.py
    assert chatlib.main(["init", "--library", str(fake.library)]) == chatlib.EXIT_OK
    out = capsys.readouterr().out
    assert out.startswith("chatlib.py init, ") and "Result: library ready: " in out
    assert chatlib.main(["init", "--library", str(fake.root / "no" / "where")]) == chatlib.EXIT_USAGE


def synced(fake: Fake) -> tuple[bytes, bytes]:
    """A library after a write, with chatlib's record of it."""
    chatlib.run_init(fake.base, library=fake.library)
    tags = [{"name": "Vintage Story", "shorthand": "VS", "category": True, "ts_id": 1000},
            {"name": "Mods", "parents": ["Vintage Story"], "disambiguation": "Vintage Story", "aliases": ["Mods (VS)"], "ts_id": 1001}]  # fmt: skip
    chats = [{"id": f"{n}4444444-4444-4444-4444-444444444444", "platform": "Mine", "title": f"[T] {n}", "url": f"https://example.com/{n}",
              "file": f"chats/[T] {n}__{n}4444444.url", "tags": ["Mods (VS)"], "fields": {"Note": "a\nb"}} for n in range(3)]  # fmt: skip
    catalog = chatlib.Catalog(chats, tags)
    for name, document in catalog.documents().items():
        (fake.library / name).write_text(chatlib.catalog_text(document), encoding="utf-8", newline="\n")
    last = chatlib.synced_from(catalog)
    (fake.library / ".chatlib" / "last-sync.json").write_text(json.dumps(last.document(), ensure_ascii=False), encoding="utf-8")
    return (fake.library / "tags.json").read_bytes(), (fake.library / "chat.json").read_bytes()


@pytest.mark.parametrize("lost", [("chat.json",), ("tags.json",), ("chat.json", "tags.json")])
def test_init_makes_lost_files_again_from_the_last_write(fake: Fake, lost: tuple[str, ...]) -> None:
    before = synced(fake)
    if lost == ("chat.json",):  # a tag was renamed in tags.json since: the chats get its new name
        before = tuple(text.replace(b"Mods", b"Addons") for text in before)
        (fake.library / "tags.json").write_bytes(before[0])
    for name in lost:
        (fake.library / name).unlink()
    with pytest.raises(chatlib.CheckStop, match="`init` makes a missing file again, as it was after the last write"):
        chatlib.load_catalog(fake.library)
    report = chatlib.run_init(fake.base, library=fake.library)
    assert ((fake.library / "tags.json").read_bytes(), (fake.library / "chat.json").read_bytes()) == before
    made = "\n".join(lines(report, "MADE"))
    assert all(name in made for name in lost) and "as it was after the last write" in made


def test_init_never_makes_an_empty_list_beside_backups(fake: Fake) -> None:
    synced(fake)
    (fake.library / ".chatlib" / "last-sync.json").unlink()
    backup = fake.library / ".chatlib" / "backups" / "2026-12-23_100000.000Z_sync.zip"
    backup.parent.mkdir()
    backup.write_bytes(b"x")
    assert chatlib.run_init(fake.base, library=fake.library).exit_code == chatlib.EXIT_OK  # no list is missing
    (fake.library / "chat.json").unlink()
    with pytest.raises(chatlib.CheckStop, match="2026-12-23_100000.000Z_sync"):
        chatlib.run_init(fake.base, library=fake.library)
    assert not (fake.library / "chat.json").exists()


@pytest.mark.parametrize("name", ["chats", ".chatlib"])
def test_init_refuses_a_file_where_a_folder_belongs(fake: Fake, name: str) -> None:
    (fake.library / name).write_text("x")
    before = snapshot(fake.library)
    with pytest.raises(chatlib.CheckStop, match="is a file, not a folder"):
        chatlib.run_init(fake.base, library=fake.library)
    assert snapshot(fake.library) == before


def test_init_refuses_a_tagstudio_folder_without_a_database(fake: Fake) -> None:
    chatlib.library_db_path(fake.library).unlink()
    before = snapshot(fake.library)
    with pytest.raises(chatlib.CheckStop, match="has no database"):
        chatlib.run_init(fake.base, library=fake.library)
    assert snapshot(fake.library) == before
