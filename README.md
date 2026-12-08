# IB Question Bank · Chemistry + Biology

An **offline question browser** for IB students: 5,689 Chemistry + 5,599 Biology = **11,288 questions**. Filter by topic, question type, cognitive level; question and answer crops side by side. No internet, no install.

Ready-to-use student package: **[GitHub Releases](https://github.com/Leonlee114514/ib-question-bank/releases)** → download `IB-Qbank-Student-v1.0.0.zip`, unzip, double-click the launcher. The rest of this README is for developers.

---

## Install guide (students)

No Python, Git, internet, or system changes. "Install" = unzip → double-click the launcher → wait for the first extraction (~5–10 min), then it opens instantly.

| Item | Requirement |
|---|---|
| OS | Windows 7+ (10/11), macOS, or Linux |
| Disk | **≥7 GB free** (1.7 GB package + 4.9 GB extracted) |
| Extras | none (Windows: built-in PowerShell; mac/Linux: built-in `unzip`) |

Download `IB-Qbank-Student-v1.0.0.zip` from Releases, extract it **as a whole**, then:

- **Windows**: double-click `launch-windows.bat`
- **macOS / Linux**: `chmod +x launch-mac.command` then double-click (or run `./launch-mac.command`)

First run shows a progress bar (`解压中 [████░░] 50% ...`) while extracting 1.7 GB into 4.9 GB; when it reaches 100% the full entry page opens. Subsequent runs say "题库已就绪，直接启动" and open immediately. Three cards appear: Chemistry browse / Biology browse / Biology study. If a Windows SmartScreen warning appears, click **More info → Run anyway**.

Keep the whole folder together — HTML uses relative `data/` paths. To reset: delete extracted `qbank/` and `Qbankbio/`, rerun the launcher. To uninstall: delete the folder; nothing is written to the registry. The short student guide is `tools/STUDENT-GUIDE.md`.

---

## Developer: repository layout

```
.
├─ index.html                      ← full entry page (Chemistry + Biology + study)
├─ 启动IB题库.bat / .command        ← dev launcher (opens entry page only)
├─ README.md / LICENSE
├─ tools/                          ← student-edition build & launcher sources
│  ├─ build_student_edition.py     ← PNG→lossless WebP converter (build data)
│  ├─ package_student.py           ← packs chem/bio zips + single-subject entries
│  ├─ unzip-qbank.ps1             ← extraction with progress bar
│  ├─ launch-windows.bat / launch-mac.command
│  ├─ full-entry.html             ← full entry page
│  └─ STUDENT-GUIDE.md
├─ qbank/                          ← Chemistry (browser + data + scripts)
│  ├─ IB_CHEM_EXPLORER_V2.html
│  ├─ data/
│  └─ scripts/
└─ Qbankbio/                       ← Biology
   ├─ IB_BIO_EXPLORER_V2.html
   ├─ IB_BIO_STUDY_V2.html
   ├─ data/
   └─ scripts/
```

**Local browsing (dev)**: double-click `index.html` — works offline via `file://`, no Python/server needed (the old "must run an HTTP server" note was wrong). One-line launchers: `启动IB题库.bat` / `.command`.

**Rebuild the student package** (requires Python 3.11+ and Pillow):

```bash
python tools/build_student_edition.py    # convert & copy data into ../ib-qbank-student
python tools/package_student.py          # pack ib-chem-student.zip / ib-bio-student.zip
```

Rename the zips to `IB题库-化学-学生版.zip` / `IB题库-生物-学生版.zip` if using the Chinese-named legacy launchers; the `tools/` English-named launchers already use the new names.

---

## Usage (in the browser)

- Search: question text, topic, paper name; `/` focuses search.
- Left filters: source, session, paper, HL/SL, question type, cognitive level, topic verdict, answer form, strand.
- Theme: top-right button or `T` toggles light/dark.
- Progress: "done / not done" uses browser localStorage, never uploaded.

---

## FAQ

**Internet / Python / Git needed?** No, for browsing or the student edition. Only data regeneration needs Python.

**Why 1.7 GB?** 38,875 question/answer PNG crops (~4.9 GB raw) packed to ~1.7 GB. Extract once.

**Missing image?** A few questions have no answer crop (labeled "无答案图"). If all images break, you likely copied HTML without its `data/` folder.

**Progress sync?** No — stored per browser, lost on cache clear.

**Phone / iPad?** Opens, but designed for desktop; filters are cramped on small screens.

**Chinese questions?** Original IB English wording; topic tags are Chinese.

---

## Data pipeline (maintainers)

Only needed to extend the bank: Python 3.11+; crawler/PDF deps per subdir scripts. Images are in Git LFS — after clone run `git lfs pull` or you get pointer files and no images. Browsing needs none of this.

## Sources

Questions and papers come from public IB study sites, collected and organized by an automated pipeline, for personal study and research only.

## License

MIT (see [LICENSE](LICENSE); the student package includes a copy). Bank content copyright belongs to original authors; this project only indexes it, no commercial use.

---
