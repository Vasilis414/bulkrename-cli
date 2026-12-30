# bulkrename-cli

[![CI](https://github.com/Vasilis414/bulkrename-cli/actions/workflows/ci.yml/badge.svg)](https://github.com/Vasilis414/bulkrename-cli/actions/workflows/ci.yml)
![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
<!-- Enable after the first PyPI release:
[![PyPI](https://img.shields.io/pypi/v/bulkrename-cli)](https://pypi.org/project/bulkrename-cli/)
-->

Rename many files at once without the fear of losing any. You always see a
preview first, existing files are never overwritten, and every run can be undone.

```console
$ bulkrename photos --name "trip_{n}" --pad 3
  IMG_1.jpg -> trip_001.jpg
  IMG_2.jpg -> trip_002.jpg
  IMG_10.jpg -> trip_003.jpg
Dry run: 3 files would be renamed. Add --apply to do it.
```

## Features

- **Preview by default:** nothing changes until you add `--apply`
- **Collision checks:** if two files would get the same name, or a name is
  taken, the whole run is refused
- **Undo:** every applied run writes a log that `--undo` can revert
- **All or nothing:** if a rename fails halfway, the earlier ones are rolled back
- Regex or plain-text replace, prefix, suffix, numbering and case changes
- Extension filter and subfolders; no dependencies beyond Python 3.9+

## Install

With [pipx](https://pipx.pypa.io/) (recommended for command-line tools):

```sh
pipx install git+https://github.com/Vasilis414/bulkrename-cli
```

Or with pip:

```sh
python -m pip install git+https://github.com/Vasilis414/bulkrename-cli
```

## Usage

```
bulkrename [FOLDER] [RULES] [--apply | --json]
```

```sh
# Replace text, using a regex group
bulkrename photos --find "IMG_(\d+)" --replace "photo-\1"

# Remove " copy" from names, in subfolders too
bulkrename . --find " copy" --recursive

# Number only the JPEG files: 010-beach.jpg, 020-sunset.jpg, ...
bulkrename photos --ext jpg,jpeg --prefix "{n}-" --start 10 --step 10 --pad 3

# "My Holiday Photo.jpg" -> "my-holiday-photo.jpg"
bulkrename photos --case kebab

# Change the extension itself
bulkrename photos --find "\.jpeg$" --replace ".jpg" --include-ext
```

### JSON preview

Use `--json` to print one plan instead of the usual preview. For example, with
just `beach.jpg` in the folder:

```console
$ bulkrename photos --prefix trip_ --json
{"renames": [{"old": "beach.jpg", "new": "trip_beach.jpg"}], "collisions": []}
```

Paths are relative to the selected folder and use `/` as the separator.
An empty plan has an empty `renames` list. A collision still prints the plan
but adds descriptions to `collisions` and exits with code 1. An undo preview
(`--undo --json`) also lists any skipped filenames under `missing`.
JSON mode never applies changes and cannot be combined with `--apply`.

### Rules

Rules can be combined. They change the name without its extension, in this order:

| Option | Effect |
| --- | --- |
| `--name TEMPLATE` | Replace the whole name |
| `-f`, `--find REGEX` with `-t`, `--replace TEXT` | Replace every match; `--literal` for plain text, `-i` to ignore case |
| `--case STYLE` | `lower`, `upper`, `title`, `snake` or `kebab` |
| `--prefix TEXT`, `--suffix TEXT` | Add text before or after |

- `{n}` in `--name`, `--replace`, `--prefix` or `--suffix` becomes a running
  number, controlled by `--start`, `--step` and `--pad`.
- Files are numbered in natural order (`img2` before `img10`).
- With `--find`, files that do not match are left alone completely.
- `--include-ext` lets `--find` and `--case` change the extension too.

### Choosing files

`--ext jpg,png` limits the run to some extensions, `--recursive` includes
subfolders, and `--hidden` includes hidden files. Folders are never renamed.

### Undo

```sh
bulkrename photos --undo            # preview
bulkrename photos --undo --apply    # restore the old names
```

Applied runs leave a small `.bulkrename-undo-….json` file in the folder. Undo
reverts the latest one and removes it; repeat to step further back. Delete these
files whenever you no longer need them.

The exit code is `0` on success, `1` if the run was refused or failed, and `2`
for wrong usage.

> The check for existing files happens right before each rename. As with any
> such tool, avoid running it while another program is creating files in the
> same folder.

## Contributing

Contributions are welcome, see [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE) © 2026 Vasilis Papaspyrou
