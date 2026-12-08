# IB Question Bank · Chemistry + Biology

**English** · [中文](README_ZH.md)

An **offline question browser** for IB students: 5,689 Chemistry + 5,599 Biology = **11,288 questions**. Filter by topic, question type and cognitive level; question and answer crops side by side. No internet, no install.

## Which version do you need?

This repository is the **developer source**. There is a separate, ready-to-use package for students.

| If you want to… | Then… |
|---|---|
| **Use the question bank** (student) | Download `IB-Qbank-Student-v1.0.0.zip` from [GitHub Releases](https://github.com/Leonlee114514/ib-question-bank/releases), unzip it, double-click the launcher. **You can stop reading here.** |
| **Modify or rebuild the bank** (developer) | Clone this repository and keep reading — everything below is for you. |

---

# For students

The student package needs **no Python, no Git, no internet and no system changes**. "Install" just means: unzip → double-click the launcher → wait for a one-time extraction (~5–10 min). After that it opens instantly.

| Requirement | Detail |
|---|---|
| OS | Windows 7+ (10/11), macOS, or Linux |
| Disk | **≥7 GB free** (1.7 GB package + 4.9 GB extracted) |
| Extras | None (Windows: built-in PowerShell; macOS/Linux: built-in `unzip`) |

1. Download `IB-Qbank-Student-v1.0.0.zip` from [Releases](https://github.com/Leonlee114514/ib-question-bank/releases) and unzip the **whole** folder.
2. **Windows**: double-click `launch-windows.bat`. **macOS / Linux**: `chmod +x launch-mac.command`, then double-click it (or run `./launch-mac.command`).
3. First run shows a progress bar while it extracts 1.7 GB into 4.9 GB; at 100% the full entry page opens. Later runs open immediately.

The entry page has three cards: Chemistry browse / Biology browse / Biology study. If Windows SmartScreen warns, click **More info → Run anyway**.

Keep the whole folder together — the HTML uses relative `data/` paths. To reset: delete the extracted `qbank/` and `Qbankbio/` folders, then rerun the launcher. To uninstall: delete the folder (nothing is written to the registry). The short in-package guide is `STUDENT-GUIDE.md`.

---

# For developers

## Repository layout

```
.
├─ index.html                      ← full entry page (Chemistry + Biology + study)
├─ 启动IB题库.bat / .command        ← dev launcher (opens the entry page only)
├─ README.md / README_ZH.md / LICENSE
├─ tools/                          ← student-edition build & launcher sources
│  ├─ build_student_edition.py     ← PNG → lossless WebP converter (build data)
│  ├─ package_student.py           ← packs the chem/bio zips and single-subject entries
│  ├─ unzip-qbank.ps1              ← extraction with a progress bar
│  ├─ launch-windows.bat / launch-mac.command
│  ├─ full-entry.html              ← full entry page template
│  └─ STUDENT-GUIDE.md             ← student guide shipped in the package
├─ qbank/                          ← Chemistry (browser + data + scripts)
│  ├─ IB_CHEM_EXPLORER_V2.html
│  ├─ data/
│  └─ scripts/
└─ Qbankbio/                       ← Biology
   ├─ IB_BIO_EXPLORER_V2.html
   ├─ IB_BIO_STUDY_V2.html         ← practice mode
   ├─ data/
   └─ scripts/
```

**Local browsing (dev)**: double-click `index.html` — works offline via `file://`, no Python or server needed. The one-line launchers `启动IB题库.bat` / `.command` do the same.

**Rebuild the student package** (requires Python 3.11+ and Pillow):

```bash
python tools/build_student_edition.py    # convert & copy data into ../IB题库-发行版
python tools/package_student.py          # pack ib-chem-student.zip / ib-bio-student.zip
```

The `tools/` launchers and the shipped package use English file names throughout; no renaming is needed.

**Data pipeline**: only needed to extend the bank — Python 3.11+, crawler/PDF deps per subdir scripts. Images live in Git LFS, so after cloning run `git lfs pull` or you get pointer files and no images. Browsing needs none of this.

---

# Using the browser

- Search: question text, topic, paper name; `/` focuses the search box.
- Left filters: source, session, paper, HL/SL, question type, cognitive level, topic verdict, answer form, strand.
- Theme: top-right button or `T` toggles light/dark.
- Progress: "done / not done" uses browser localStorage and is never uploaded.

---

# FAQ

**Do I need internet / Python / Git?** No — not for browsing or the student package. Only regenerating data needs Python.

**Why is the package 1.7 GB?** 38,875 question/answer PNG crops (~4.9 GB raw) packed to ~1.7 GB; extracted once.

**An image is missing?** A few questions have no answer crop (labeled "无答案图"). If all images break, you probably copied the HTML without its `data/` folder.

**Does progress sync?** No — it stays in the local browser and is lost when the cache is cleared.

**Phone / iPad?** It opens, but the interface is designed for desktop; filters are cramped on small screens.

**Chinese questions?** Original IB English wording; topic tags are Chinese.

---

## Sources

Questions and papers come from public IB study sites, collected and organized by an automated pipeline, for personal study and research only.

## License

MIT (see [LICENSE](LICENSE); the student package includes a copy). Bank content copyright belongs to the original authors; this project only indexes it and makes no commercial use.
