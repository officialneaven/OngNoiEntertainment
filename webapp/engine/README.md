# Pikafish engine

Pikafish is the Xiangqi (Chinese chess) engine used by the local opponent.
It is distributed under GPL-3.0-or-later.

## Download

`git` does not keep the engine binary or its network file. Download the
latest release and put both files in this folder:

1. Open https://github.com/official-pikafish/Pikafish/releases/latest
2. Download the asset named `Pikafish.<date>.7z`
3. Extract `Pikafish-Windows-x86-64-universal.exe` and rename it to `pikafish.exe`
4. Extract `pikafish.nnue` next to it

`main.py` starts the engine by the name `pikafish.exe` on Windows and
`pikafish` on Linux/macOS, and expects `pikafish.nnue` in the same folder.

## Source and license

https://github.com/official-pikafish/Pikafish
