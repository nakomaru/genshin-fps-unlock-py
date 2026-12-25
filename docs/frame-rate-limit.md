# The frame rate limit in the game's code

The limit is a 32-bit int in the writable data of `GenshinImpact.exe`. It is Unity's `targetFrameRate`: the unlocker writes the wanted FPS there. `game_scan.py` finds its address in the file on disk. The address is relative to where Windows loads the game (an RVA), and it changes with every build.

## What the code does

From a Ghidra decompile of 7.3.0:

- The setter only stores its argument in the limit, and the getter only returns it.
- The limit starts at -1, Unity's value for "no limit set".
- One reader returns the limit as a float for the rest of the engine: -1 when the limit is zero or less, otherwise the limit, at most 1000.
- The engine's per-frame code has a second reader, with the same -1 and 1000 rules.
- A performance report stores the first reader's result under the name `target_frame_rate`. A second report, `changed_target_frame_rate`, goes out when the value changes.
- The same reporting code counts a frame as long when it takes longer than the limit allows.
- Game code calls the setter with 60 in two places.

The code that waits between frames has not been traced.

## The two routes

**Pattern.** `B9 3C 00 00 00 E8` is `mov ecx, 60` followed by a call. The call leads through jumps to the setter, `89 0D <offset> C3`, whose offset gives the limit's address. The bytes occur 15 times in 7.3.0, and 13 of those are unrelated code, including the first one in the file. A match counts only when its call ends at a setter whose target is aligned and in writable data.

**Name.** The text `target_frame_rate` is in the file's constants. The engine code that fetches it calls the first reader shortly before. The route looks at the functions called just before each use of the name, and keeps the ints they read that also have a setter.

The pattern depends on the game asking for 60 FPS and on how that call is compiled. The name depends on Unity's performance report. A change to one leaves the other alone, which is why their agreement is the test.

| Result | Exit code | What the unlocker does |
| :--- | :--- | :--- |
| Both routes give the same address | 0 | Uses it |
| One route finds an address, and the int starts at -1 | 1 | Uses it |
| The routes disagree, are ambiguous or find nothing | 2 | Starts the game without the FPS unlock and shows a notification |

After launch, the unlocker also compares the setter in memory with the one in the file, and writes nothing if they differ.

## Results by version

| Game version | Limit | Setter | Getter | Readers | Name | Result |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 7.3.0 | `0x5421c9c` | `0x1213290` | `0x1213280` | `0x12131f0`, `0x1216e20` | `0x3a7d250` | Both routes agree |

## When an update breaks it

1. Run `python game_scan.py`. The output names the route that failed.
2. If one route still works, run `python tools/decompile.py`. It writes the C of the setter, getter, readers and the readers' callers to `%LOCALAPPDATA%\coding_bench\fpsunlocker\build\decompile\<version>\fps.c`. Compare it with the description above to see what changed for the failed route.
3. If both fail, start from what is likely to remain:
   - Search the file for `target_frame_rate`, `total_long_frames` and `frames_since_reset`, which name fields of the same report. The code that uses them reads the limit nearby.
   - Look for a small function that turns an int into a float, returns -1 when it is not positive, and limits it to 1000.
   - Pass the RVA of any instruction in a function to `python tools/decompile.py 0x<RVA>` to read that function.
   - Check whether the original project has found a new pattern.
4. If the text and the pattern are both missing from the file, check whether the code is encrypted on disk or has moved to another file.
5. Change the rule in `game_scan.py`, add a test for the new shape to `tests/test_game_scan.py`, and add a row to the table above.

Accept a new address only if the decompiled code around it behaves as described above. A valid-looking address in the wrong place makes the unlocker write into unrelated game memory.

`tools/decompile.py` needs a JDK on `PATH` and Ghidra, either in the folder `GHIDRA_HOME` names or as downloaded by ba-companion. Its output is the game's code and stays out of the repo.
