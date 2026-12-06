# StudApl Reader

Desktop app (Windows / macOS) for reading foreign-language books with instant, context-aware word explanations, familiarity highlighting, a vocabulary bank and flashcards.

```
desktop-app/   Electron + React + TypeScript + Tailwind (electron-vite)
backend/       FastAPI + SQLAlchemy + SQLite sidecar (bundled with PyInstaller)
scripts/       cross-platform setup / build helpers
```

## Requirements
Node 20+ and Python 3.11+.

## Setup & run
```bash
npm run setup     # creates backend/.venv, installs Python + npm deps
npm run dev       # starts Electron; it spawns the backend automatically
```
On first launch, open **Settings** (gear icon), paste a Gemini API key (or switch to OpenAI / Ollama) and click **Test connection**.

## Features
- Import `.epub`, `.pdf`, `.docx`, `.fb2`, `.html`, `.md`, `.txt` and `.rtf` by dragging them onto the window or using **Import book**. A dialog lets you confirm the detected title, author, book language and translation language. Parsers live in [backend/app/parsers/](backend/app/parsers/) (one adapter per format; format is detected by magic bytes, then extension). PDFs are parsed with PyMuPDF: running headers and page numbers are removed, hyphenation is joined, and chapters follow the outline. Scanned PDFs need the optional `pytesseract` + Pillow and a Tesseract install.
- **Discover** tab: search Project Gutenberg (Gutendex), Open Library / Archive.org and Standard Ebooks at the same time, then **Install to Library** with live download and parsing progress. Covers are cached in `storage/covers/` and downloads in `storage/books/` under the user-data folder.
- Each book has its own language and target language, which are used for lookups, highlighting and pronunciation.
- Paginated reader with Light / Sepia / Dark themes, font, size, line spacing, margins, single or two-page layout.
- **Click a word** or **drag across a phrase** to open a popover with the translation, an explanation of the word in its sentence, part of speech, IPA, and pronunciation.
- Looked-up words are saved with their sentence and highlighted amber (*Learning*). Mark them *Known* from the popover, the Vocabulary list, or Flashcards.
- Flashcards use simple spaced repetition. A word is promoted to *Known* when you press **Known** or its interval reaches 21 days.
- Keys: `←`/`→` turn pages · `Space` pronounces · `Esc` closes popups · `1–4` grade flashcards.

## How it works
- **Lifecycle:** the main process ([desktop-app/src/main/backend.ts](desktop-app/src/main/backend.ts)) picks a free port and a random token, then spawns the backend (`backend/.venv` python in dev, `resources/backend/backend.exe` when packaged). It waits for `/health`. On quit it calls `/shutdown` and falls back to killing the process tree. The backend also exits on its own if its stdin pipe closes (parent died).
- **Security:** the backend binds to `127.0.0.1` and requires an `X-App-Token` header on every request. API keys are encrypted with Electron `safeStorage` (DPAPI / Keychain) and pushed to the backend, which keeps them in memory only.
- **Cache:** each lookup is cached per sentence and also as a generic entry per word. A repeat lookup is a single indexed SQLite read (well under 10 ms, works offline). When offline, a word seen before in another sentence falls back to its generic entry.
- **Data:** `studapl.db` and `backend.log` are stored in the Electron user-data folder (`%APPDATA%\StudApl Reader` on Windows).

## Checks
```bash
npm run check     # ruff, pyright, pytest, tsc, eslint
```

## Build the Windows installer
```bash
npm run dist:win  # PyInstaller backend → electron-builder NSIS installer
```
Output: `desktop-app/release/StudApl Reader-Setup-<version>.exe`. Use `npm run dist:mac` on a Mac (PyInstaller can't cross-compile). The default Electron icon is used; to use your own, add `desktop-app/build/icon.ico` / `icon.icns`.
