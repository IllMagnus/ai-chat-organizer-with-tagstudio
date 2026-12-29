# Every command of the README, run in a fresh copy (finish line A10)

1. `py -3.14 chatlib.py test` (44.8 s, exit 0)

```text
...   making a Python environment
  ...   installing 11 packages (a few minutes)
  ...   installing TagStudio's source copy
  ...   testing with real Qt
  ...   testing with the stand-in for Qt
chatlib.py test, 2026-12-24
  OK    source copy tagstudio-src/v9.7.0-pr1: TagStudio 9.7.0-rc1, database version 502
  MADE  venv .venvs/v9.7.0-pr1: TagStudio 9.7.0rc1, installed from that source
  OK    80/80 checks passed with real Qt
  OK    80/80 checks passed with the stand-in for Qt
  DONE  compat.json: release v9.7.0-pr1 is tested
Result: chatlib works with TagStudio 9.7.0-rc1, the release in use
```

2. `py -3.14 chatlib.py init` (2.2 s, exit 0)

```text
chatlib.py init, 2026-12-24
  MADE  folder C:\Users\damor\AppData\Local\Temp\claude\s\664867607757\scratchpad\readme-final\AI Chats
  MADE  .chatlib/
  MADE  TagStudio library (database version 502)
  MADE  .chatlib line in .TagStudio/.ts_ignore
  MADE  chats/
  MADE  tags.json (empty)
  MADE  chat.json (empty)
  OK    chat.json: 0 chats; tags.json: 0 tags
Result: library ready: C:\Users\damor\AppData\Local\Temp\claude\s\664867607757\scratchpad\readme-final\AI Chats
```

3. `py -3.14 chatlib.py newtag Games --category` (2.4 s, exit 0)

```text
chatlib.py newtag, 2026-12-24
  DONE  tag made: Games
Result: done
```

4. `py -3.14 chatlib.py newtag "Vintage Story" --shorthand VS --parent Games` (2.4 s, exit 0)

```text
chatlib.py newtag, 2026-12-24
  DONE  tag made: Vintage Story
Result: done
```

5. `py -3.14 chatlib.py newtag Code` (2.4 s, exit 0)

```text
chatlib.py newtag, 2026-12-24
  DONE  tag made: Code
Result: done
```

6. `py -3.14 chatlib.py add https://claude.ai/chat/04444444-4444-4444-4444-444444444444 "[Vintage Story] KeyLock fork" --tag VS Code` (2.3 s, exit 0)

```text
chatlib.py add, 2026-12-24
  DONE  chat added: [Vintage Story] KeyLock fork  [Vintage Story, Code]
Result: done
```

7. `py -3.14 chatlib.py rename 04444444 "[Vintage Story] KeyLock fork cleanup"` (2.3 s, exit 0)

```text
chatlib.py rename, 2026-12-24
  DONE  chat renamed: [Vintage Story] KeyLock fork__04444444.url -> [Vintage Story] KeyLock fork cleanup__04444444.url
Result: done
```

8. `py -3.14 chatlib.py field 04444444 "Language=C#" "Date=2026-12-08"` (2.3 s, exit 0)

```text
chatlib.py field, 2026-12-24
  DONE  field added: [Vintage Story] KeyLock fork cleanup: Language = C#
  DONE  field added: [Vintage Story] KeyLock fork cleanup: Date = 2026-12-08
Result: done
```

9. `py -3.14 chatlib.py untag 04444444 Code` (2.2 s, exit 0)

```text
chatlib.py untag, 2026-12-24
  DONE  tag taken off a chat: [Vintage Story] KeyLock fork cleanup: Code
Result: done
```

10. `py -3.14 chatlib.py newtag Mods --disambiguation "Vintage Story"` (2.2 s, exit 0)

```text
chatlib.py newtag, 2026-12-24
  DONE  tag made: Mods (VS)
Result: done
```

11. `py -3.14 chatlib.py import chats.csv --dry-run` (2.1 s, exit 0)

```text
chatlib.py import, 2026-12-24
  NOTE  columns that become fields: Date
  WOULD chat added: [RiftLauncher] backup and restore  [Vintage Story, Code]
  WOULD chat added: [Outbreak] worldbuilding sheet
Result: nothing was changed (--dry-run)
```

12. `py -3.14 chatlib.py import chats.csv` (2.2 s, exit 0)

```text
chatlib.py import, 2026-12-24
  NOTE  columns that become fields: Date
  DONE  chat added: [RiftLauncher] backup and restore  [Vintage Story, Code]
  DONE  chat added: [Outbreak] worldbuilding sheet
Result: done
```

13. `py -3.14 chatlib.py sync` (2.1 s, exit 0)

```text
chatlib.py sync, 2026-12-24
Result: nothing to do: TagStudio and chats/ match chat.json and tags.json
```

14. `py -3.14 chatlib.py restore` (1.0 s, exit 0)

```text
chatlib.py restore, 2026-12-24
  -     2026-12-24_193256.635Z_import  (7 KB)
  -     2026-12-24_193251.472Z_newtag  (7 KB)
  -     2026-12-24_193248.832Z_untag  (7 KB)
  -     2026-12-24_193246.164Z_field  (7 KB)
  -     2026-12-24_193243.443Z_rename  (7 KB)
  -     2026-12-24_193240.675Z_add  (7 KB)
  -     2026-12-24_193237.914Z_newtag  (7 KB)
  -     2026-12-24_193235.019Z_newtag  (6 KB)
  -     2026-12-24_193232.067Z_newtag  (6 KB)
Result: 9 backups, newest first; the time is UTC, and each one was made just before that command wrote.
  To go back to one: py -3.14 "C:/Users/damor/AppData/Local/Temp/claude/s/664867607757/scratchpad/readme-final/organizing-ai-chats/chatlib.py" restore <name>
```

15. `py -3.14 chatlib.py check` (1.8 s, exit 0)

```text
chatlib.py check, 2026-12-24
  OK    settings.json, compat.json and state.json (not written yet) are valid
  OK    TagStudio app 9.7.0rc1 (C:\Users\damor\AppData\Local\Programs\TagStudio)
  OK    active release v9.7.0-pr1 is tested (app 9.7.0rc1, DB 502, 3 test runs)
  OK    source tagstudio-src/v9.7.0-pr1: version 9.7.0-rc1, DB_VERSION 502
  OK    venv .venvs/v9.7.0-pr1: TagStudio 9.7.0rc1, installed from that source
  OK    library C:\Users\damor\AppData\Local\Temp\claude\s\664867607757\scratchpad\readme-final\AI Chats: database version 502 (read-only, nothing changed)
  OK    chat.json (3 chats) and tags.json (4 tags) are valid
  OK    versions match: app 9.7.0rc1 = release v9.7.0-pr1, library database 502 = 502
  OK    GitHub: newest release v9.7.0-pr1; the installed app is not older
Result: OK
```

16. `.venvs\v9.7.0-pr1\Scripts\python -m pip install -r requirements.txt` (9.8 s, exit 0)

```text
Collecting pytest==9.0.3 (from -r requirements.txt (line 5))
  Using cached pytest-9.0.3-py3-none-any.whl.metadata (7.6 kB)
Collecting pytest-xdist==3.9.0 (from -r requirements.txt (line 7))
  Using cached pytest_xdist-3.9.0-py3-none-any.whl.metadata (3.1 kB)
Collecting psutil==7.2.2 (from -r requirements.txt (line 9))
  Using cached psutil-7.2.2-cp37-abi3-win_amd64.whl.metadata (22 kB)
Collecting colorama>=0.4 (from pytest==9.0.3->-r requirements.txt (line 5))
  Using cached colorama-0.4.6-py2.py3-none-any.whl.metadata (17 kB)
Collecting iniconfig>=1.0.1 (from pytest==9.0.3->-r requirements.txt (line 5))
  Using cached iniconfig-2.3.1-py3-none-any.whl.metadata (2.8 kB)
Collecting packaging>=22 (from pytest==9.0.3->-r requirements.txt (line 5))
  Using cached packaging-26.4-py3-none-any.whl.metadata (3.5 kB)
Collecting pluggy<2,>=1.5 (from pytest==9.0.3->-r requirements.txt (line 5))
  Using cached pluggy-1.7.0-py3-none-any.whl.metadata (5.0 kB)
Collecting pygments>=2.7.2 (from pytest==9.0.3->-r requirements.txt (line 5))
  Using cached pygments-2.21.1-py3-none-any.whl.metadata (2.5 kB)
Collecting execnet>=2.1 (from pytest-xdist==3.9.0->-r requirements.txt (line 7))
  Using cached execnet-2.1.2-py3-none-any.whl.metadata (2.9 kB)
Using cached pytest-9.0.3-py3-none-any.whl (375 kB)
Using cached pytest_xdist-3.9.0-py3-none-any.whl (48 kB)
Using cached psutil-7.2.2-cp37-abi3-win_amd64.whl (137 kB)
Using cached pluggy-1.7.0-py3-none-any.whl (27 kB)
Using cached colorama-0.4.6-py2.py3-none-any.whl (25 kB)
Using cached execnet-2.1.2-py3-none-any.whl (40 kB)
Using cached iniconfig-2.3.1-py3-none-any.whl (7.6 kB)
Using cached packaging-26.4-py3-none-any.whl (140 kB)
Using cached pygments-2.21.1-py3-none-any.whl (1.3 MB)
Installing collected packages: pygments, psutil, pluggy, packaging, iniconfig, execnet, colorama, pytest, pytest-xdist

Successfully installed colorama-0.4.6 execnet-2.1.2 iniconfig-2.3.1 packaging-26.4 pluggy-1.7.0 psutil-7.2.2 pygments-2.21.1 pytest-9.0.3 pytest-xdist-3.9.0
ERROR: pip's dependency resolver does not currently take into account all the packages that are installed. This behaviour is the source of the following dependency conflicts.
tagstudio 9.7.0rc1 requires audioop-lts~=0.2.2, which is not installed.
tagstudio 9.7.0rc1 requires av~=19.0, which is not installed.
tagstudio 9.7.0rc1 requires chardet~=5.2, which is not installed.
tagstudio 9.7.0rc1 requires mutagen~=1.47, which is not installed.
tagstudio 9.7.0rc1 requires numpy~=2.2, which is not installed.
tagstudio 9.7.0rc1 requires opencv-python~=4.11, which is not installed.
tagstudio 9.7.0rc1 requires pillow>=13.0, which is not installed.
tagstudio 9.7.0rc1 requires pillow-heif~=1.8.1, which is not installed.
tagstudio 9.7.0rc1 requires pillow-jxl-plugin~=1.3, which is not installed.
...
```

17. `.venvs\v9.7.0-pr1\Scripts\python -m pytest` (96.0 s, exit 0)

```text
============================= test session starts =============================
platform win32 -- Python 3.14.10, pytest-9.0.3, pluggy-1.7.0
rootdir: C:\Users\damor\AppData\Local\Temp\claude\s\664867607757\scratchpad\readme-final\organizing-ai-chats
configfile: pytest.ini
testpaths: tests
plugins: platformdirs-4.16.0, xdist-3.9.0
created: 14/14 workers
14 workers [841 items]

........................................................................ [  8%]
........................................................................ [ 17%]
........................................................................ [ 25%]
........................................................................ [ 34%]
........................................................................ [ 42%]
........................................................................ [ 51%]
........................................................................ [ 59%]
......................................................................s. [ 68%]
........................................................................ [ 77%]
........................................................................ [ 85%]
........................................................................ [ 94%]
.................................................                        [100%]
============================== warnings summary ===============================
tests/test_tagstudio.py::test_renaming_keeps_tags_and_fields_and_sorts_by_the_new_name
  C:\Users\damor\AppData\Local\Temp\claude\s\664867607757\scratchpad\readme-final\organizing-ai-chats\tagstudio-src\v9.7.0-pr1\src\tagstudio\core\library\alchemy\library.py:1171: SADeprecationWarning: DISTINCT ON is currently supported only by the PostgreSQL dialect.  Use of DISTINCT ON for other backends is currently silently ignored, however this usage is deprecated, and will raise CompileError in a future release for all backends that do not support this syntax.
    ids = list(connection.execute(statement).scalars())

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
=========================== short test summary info ===========================
SKIPPED [1] tests\test_files.py:162: outside chats/, chatlib knows a file only through TagStudio
============ 840 passed, 1 skipped, 1 warning in 94.53s (0:01:34) =============
```

17 of 17 commands worked as written.
