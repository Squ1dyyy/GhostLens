# 👻 GhostLens — Stealth AI Screen Solver

An invisible, background AI assistant with no UI that instantly solves quizzes and tasks straight from your screen.

---

## 🕶 Supported Task Types

1. **Multiple-choice tests (A, B, C, D or 1, 2, 3, 4)**:
   - Outputs **only a single letter or digit** of the correct answer (e.g. `B` or `2`).
2. **Fill-in-the-blank tasks (Completați / Допишите / Fill in)**:
   - When there are no options and you need to write the answer, the AI outputs **only the missing word, number or term** in small, discreet text (e.g. `photosynthesis`, `Chișinău`, `1945`).
   - No introductory phrases, no "Answer:", just the word itself.
3. **Multiple questions on screen**:
   - Outputs a compact numbered list of answers (`1. B`, `2. H2O`, etc.).

---

## 🖥 Stealth HUD
- The answer is shown in the bottom-right corner of the screen (next to the system clock) in a **small, unobtrusive font** (`#94a3b8`).
- The **background is 100% transparent** (no panels, boxes or borders).
- The answer is **automatically copied to the clipboard**.
- It disappears on its own after 8 seconds, when clicked, or instantly by pressing **`Esc`**.

---

## 🖱 Controls & Triggers
- **Double-click (left mouse button)** — Captures the full screen and shows the answer (set `"left"`, `"right"` or `"both"` in `config.json`).
- **`G` key** — Alternative keyboard trigger (change it, or disable it with `""`, in `config.json`).
- **`Esc`** — Instantly hide the answer.
- **`Ctrl+Shift+Q`** — Quit the program completely.

---

## ⚙️ Setup & Launch
1. Copy `config.example.json` to `config.json` (or run the program once — the file is created automatically).
2. Put your Gemini API key into the `"api_key"` field in `config.json` (or set the `GEMINI_API_KEY` environment variable).
3. Run:
   - **`run_silent.bat`** — Fully hidden background launch (no windows, no taskbar icon).
   - **`run.bat`** — Regular launch with a console.
