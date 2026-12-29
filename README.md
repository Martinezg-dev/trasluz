# Trasluz

**English** · [Español](README.es.md)

**Hold your files up to the light before you send them.** Trasluz finds the location in your photos, the comments you forgot in Word, the hidden sheets in Excel, the notes in PowerPoint and the text that is still there under a black box in a PDF. Then it creates a clean copy, and it can redact whatever you choose so that it is really gone.

Works on Windows and Linux, in English and Spanish. Free, and it never goes online.

![The home screen lights up what an envelope hides, then checks five files and creates a clean copy](docs/trasluz.gif)

| Hidden content in Word | Real redaction | Every file at once |
|---|---|---|
| ![Word report with deleted, added, hidden and commented text marked in the preview](docs/en/informe.png) | ![Editor with the personal data of a PDF covered](docs/en/editor.png) | ![Summary of several files in the dark theme](docs/en/resumen.png) |

*“Al trasluz” is Spanish for holding something against the light to see through it.*

## What it finds

| File | Looks for | In the copy |
|---|---|---|
| **Photos** JPEG, PNG, WebP, HEIC | GPS location, author, date, device, serial number, hidden text, data appended at the end | Everything is removed without recompressing: pixels stay identical |
| **Word** .docx | Name and company, dates, template, data in images, editing traces | Always removed |
| | Comments, tracked changes, hidden text | You decide |
| | Embedded files, links to your folders | Warning only |
| **Excel** .xlsx | Name and company, dates, workbook folder, printer, data in images | Always removed |
| | Hidden sheets, comments and notes | You decide |
| | Hidden rows and columns, connections, data from other workbooks, pivot tables | Warning only |
| **PowerPoint** .pptx | Name and company, dates, thumbnail, data in images | Always removed |
| | Speaker notes, hidden slides, comments | You decide |
| | Objects off the slide | Warning only |
| **PDF** | Author, dates, software, earlier versions, data in images | Always removed |
| | Text under a black box, invisible text, notes, attachments | You decide |
| | Hidden layers, redactions never applied | Warning only |

When you remove a hidden Excel sheet, formulas that used it keep their last result. If a chart or a drop-down depends on it, no copy is created and the program explains why.

In Office files it also warns about cropped images whose cropped part can be recovered. In Office files and PDFs it warns if the text contains a Spanish ID, a US Social Security number, a bank account (IBAN), a card, an email, a phone number or a password. These are shown masked and are not changed.

## Redacting

Works in PDFs and photos. Click **Redact areas** and choose how:

- **Drag** to cover an area. You can then move it, resize it or delete it.
- **Double-click** a word in a PDF to cover it whole.
- **Redact throughout** finds a name or an amount on every page.
- **Redact personal data** covers ID numbers, accounts, cards, emails, phone numbers, passwords and your private words.

Redacted PDF pages become a new image, so their text can no longer be selected. The program checks that each area is black, that no text is left underneath and that the rest of the page looks the same. If what you redacted still appears elsewhere, it tells you where.

A redacted HEIC photo is saved as JPEG.

## Private words

In Settings, **Private words** keeps your own list: clients, projects, prices. The program warns you if they show up in the text, comments, hidden sheets or the file name. Accents and capitals don't matter, and `invoic*` matches any ending. The list stays in your user account.

## Accuracy

Tested on 3,327 randomly generated pages (different fonts, sizes, colours, backgrounds and rotations):

| Measure | Result |
|---|---|
| Bad redactions detected | 17,217 of 17,222 |
| Visible text flagged by mistake | 2 of 39,813 |
| Our own redactions placed on the right text | 2,209 of 2,209 |
| Copies with recoverable text | 0 of 1,108 |

These are synthetic pages: real documents may bring other cases. `tests/test_precision.py` repeats a sample on every change.

## Installation

### Download the program

In the repository's **Releases** section:

- **Windows:** download the `.zip`, unpack it and open `Trasluz.exe`. It is not signed, so Windows may show a warning the first time.
- **Linux:** download the `.tar.gz`, unpack it and run `./Trasluz`.

Each release includes a `SHA256SUMS` file to verify your download.

### From source

You need Python 3.11 or later.

```bash
git clone https://github.com/Martinezg-dev/trasluz.git
cd trasluz
python -m venv .venv
source .venv/bin/activate        # On Windows: .venv\Scripts\activate
pip install .
trasluz-gui
```

On Linux the window may need a system package: `sudo apt install libegl1 libxcb-cursor0`.

## Usage

**Window:** drop files or folders, read the report, choose what to remove and click **Create clean copy**. No files at hand? Click **Try it with sample files**. The copy is saved next to the original with `_clean` in its name. With several files, the **Summary** shows them all and **Clean all** creates every copy at once. **Copy file** puts the copy on the clipboard, ready to paste into an email or a chat.

**Language:** the button at the top and the Settings menu switch between English and Spanish on the spot, open reports included. The first time, your system language is used.

**Right click:** in Settings, turn on **Add to right-click menu**. On Windows 11 it is under “Show more options”; on GNOME, under “Scripts”. It only changes your user account and can be undone the same way.

Shortcuts: `Ctrl+O` adds files, `Ctrl+Enter` creates the copy and `Del` removes a file from the list. Settings lists the rest, and lets you reduce motion. If your system already asks for that, the program respects it.

**Command line:**

```bash
trasluz check contract.docx photo.jpg
trasluz check --json *.pdf
trasluz check --report report.html ./folder
trasluz clean photo.jpg
trasluz clean --remove word.comentarios,word.cambios contract.docx
trasluz clean --remove-all --output ./to-send ./folder
trasluz clean --redact "Jane Sample" --redact-personal report.pdf
trasluz check --words clients.txt ./folder
trasluz integrate            # right-click menu; --remove undoes it
```

`--lang en` or `--lang es` picks the language. Finding keys such as `word.comentarios` and the JSON fields are the same in both languages, so scripts work everywhere.

| Exit code | Meaning |
|---|---|
| `0` | Nothing found |
| `1` | There are findings, or some remain in the copy |
| `2` | Error, or the file was only partly checked |

## How it protects your files

- **The original is never changed.** It is opened read-only, and the copy never overwrites an existing file.
- **The copy is analysed again before it is saved.** If something that should be gone is still there, or content that should be kept has changed, it is not saved.
- **Files are opened in separate processes** with a time limit. On Linux, a memory limit too.
- **Redactions really delete.** The page becomes a new image and the text underneath is gone from the file.
- **No connections, accounts or statistics.** The tests fail if anything tries to go online.

The threat model is in [SECURITY.md](SECURITY.md).

## What it doesn't do

No tool can guarantee that a file reveals nothing. This one has specific limits:

- It doesn't look at what **is visible** in a photo or a scanned PDF, such as faces, number plates or documents.
- The Office preview shows the content, not the exact layout.
- `.doc`, `.xls`, `.ppt` and password-protected documents are not supported.
- It doesn't look inside attached or embedded files, or read text in Office charts, diagrams and drawings.
- It may miss covered text if the box is semi-transparent or leaves part of the letters visible.
- Finding text to redact only works with selectable text. On a scanned page, draw the redactions yourself.
- The **file name** is kept. Check it yourself.
- Cleaning a signed document breaks its signature. The program warns you first.
- It is not an antivirus.

If something could not be checked, the report says so and doesn't give the file a pass.

## Development

```bash
pip install -e ".[dev]"
pytest
ruff check . && ruff format --check .
```

The code and its comments are in Spanish. The engine is in `src/trasluz/motor/`, the window in `src/trasluz/gui/` and the command line in `src/trasluz/terminal.py`. The tests build their own trap files, all with made-up data.

**Another language:** copy `src/trasluz/idiomas/en.json`, translate the right-hand side of each line and add the language in `src/trasluz/idioma.py`. The tests tell you if a sentence is missing.

To publish a version, change the number in `src/trasluz/__init__.py` and create a release with a tag such as `v0.5.0`. GitHub builds the Windows and Linux programs.

**Next steps:** reading text in images, ZIP files and videos.

## Licence

[MIT](LICENSE). The bundled libraries and typeface have their own licences: [TERCEROS.md](TERCEROS.md).
