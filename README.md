# IB Question Bank · Chemistry + Biology + Math AA + Physics

**English** · [中文](README_ZH.md)

An **offline question browser** for IB students: 5,689 Chemistry + 5,599 Biology + 1,510 Math AA + 5,413 Physics = **18,211 questions**. Filter by topic, paper, level and cognitive dimension; question and answer crops side by side. No internet, no install.

## Which version do you need?

This repository is the **developer source** (all four subjects). The ready-to-use packages for students are the four zips on the Releases page.

| If you want to… | Then… |
|---|---|
| **Use the question bank** (student) | Download the subject zip(s) you need from [GitHub Releases](https://github.com/Leonlee114514/ib-question-bank/releases), unzip, double-click `index.html`. **You can stop reading here.** |
| **Modify or rebuild the bank** (developer) | Clone this repository and keep reading — everything below is for you. |

---

# For students

The student packages need **no Python, no Git, no internet and no system changes**. Unzip → double-click `index.html` → click the card. That is the whole install.

Pick the subject(s) you want — each zip is self-contained and holds one subject:

| Zip | Subject | Questions | Compressed | After unzip |
|---|---|---|---|---|
| `ib-chem-student.zip` | Chemistry | 5,689 | ~0.68 GiB (735 MB) | ~0.69 GiB |
| `ib-bio-student.zip` | Biology | 5,599 | ~0.99 GiB (1.06 GB) | ~0.99 GiB |
| `ib-mathaa-student.zip` | Math AA (HL + SL) | 1,510 | ~0.16 GiB (176 MB) | ~0.17 GiB |
| `ib-physics-student.zip` | Physics | 5,413 | ~0.55 GiB (593 MB) | ~0.56 GiB |

1. Download the zip(s) you need from [Releases](https://github.com/Leonlee114514/ib-question-bank/releases).
2. Unzip into a folder. Each zip already contains a top-level folder (`IB-Qbank-Chemistry`, `IB-Qbank-Biology`, `IB-Qbank-MathAA`, `IB-Qbank-Physics`) with `index.html`, `STUDENT-GUIDE.md`, `LICENSE`, the subject folder and its `data/`.
3. Double-click `index.html` — the entry page opens; click the card to browse.

No Python, Git, server, network or system changes needed. Images are lossless WebP, so an extracted folder is roughly the same size as its zip. Keeping all four zips and all four extracted folders needs about 5 GiB free; one subject at a time needs about twice that subject's zip size.

If the browser asks about local-file access, allow it. Keep `index.html` next to the subject folder so images resolve. Each zip is single-subject; you do not need to merge them.

---

# For developers

## Repository layout

```
.
├─ index.html                      ← full entry page (4 subject cards, no study mode)
├─ 启动IB题库.bat / .command        ← dev launcher (opens the entry page only)
├─ README.md / README_ZH.md / LICENSE
├─ tools/                          ← student-edition build & packaging sources
│  ├─ build_student_edition.py     ← PNG → lossless WebP + copy data into student-edition/
│  ├─ package_student.py           ← pack 4 self-contained <2 GB zips + single-subject entries
│  └─ full-entry.html              ← full 4-subject entry page template
├─ qbank/                          ← Chemistry (explorer + data + scripts)
│  ├─ IB_CHEM_EXPLORER_V2.html
│  ├─ data/ · scripts/ · ui/
├─ Qbankbio/                       ← Biology
│  ├─ IB_BIO_EXPLORER_V2.html      ← shipped in the student zip
│  ├─ IB_BIO_STUDY_V2.html         ← study mode, source only (not packaged)
│  └─ data/ · scripts/ · ui/
├─ Qbankmathaa/                    ← Math AA
│  ├─ IB_MATHAA_EXPLORER_V2.html   ← shipped in the student zip
│  ├─ IB_MATHAA_STUDY_V2.html      ← study mode, source only (not packaged)
│  └─ data/ · scripts/ · ui/
└─ Qbankphysics/                   ← Physics
   ├─ IB_PHYSICS_EXPLORER_V2.html  ← shipped in the student zip
   ├─ IB_PHYSICS_STUDY_V2.html     ← study mode, source only (not packaged)
   └─ data/ · scripts/ · ui/
```

`student-edition/` is build output and stays untracked/ignored. Note the folder names are historical: `qbank/` holds Chemistry.

**Local browsing (dev)**: double-click `index.html` — works offline via `file://`, no Python or server needed. The one-line launchers `启动IB题库.bat` / `.command` do the same.

**Rebuild the student packages** (requires Python 3.11+ and Pillow):

```bash
python tools/build_student_edition.py    # convert & copy all 4 subjects into student-edition/
python tools/package_student.py          # pack ib-{chem,bio,mathaa,physics}-student.zip
```

- `build_student_edition.py` copies the four explorer HTMLs and converts `data/v2full` PNG crops to lossless WebP while keeping the `.png` names (browsers sniff the real format, so the HTML needs no changes). Non-image files are copied as-is. It is resumable: existing non-empty outputs are skipped.
- `package_student.py` reads `tools/full-entry.html`, strips the other cards to produce a single-subject `index.html` per zip, writes the guide and `LICENSE`, and packs `student-edition/ib-<subject>-student.zip`. Image data is stored (already compressed); HTML/JSON/CSV/MD are deflated.
- Both scripts locate the repo root from `__file__` and write only inside `student-edition/`. Do not move them out of `tools/`.

**Data pipeline**: only needed to extend the bank — Python 3.11+, crawler/PDF deps per subject `scripts/`. Images, PDFs and other large binaries live in Git LFS (`.gitattributes`), so after cloning run `git lfs pull` or you get pointer files and no images. Browsing needs none of this.

---

# Using the browser

- Search: question text, topic, paper name; `/` focuses the search box.
- Filters: topic / chapter, source, session, paper, HL/SL, question type, cognitive level.
- Question and worked-solution images side by side.
- Theme: top-right button or `T` toggles light/dark.
- Progress: "done / not done" uses browser localStorage and is never uploaded.

---

# FAQ

**Do I need internet / Python / Git?** No — not for browsing or the student packages. Only regenerating data needs Python.

**Why four zips instead of one?** GitHub caps a release asset at 2 GB, and each zip is built self-contained for one subject. Total is ~2.4 GiB compressed across all four.

**Why is the zip so large, and why doesn't it shrink after unzip?** The zips carry thousands of question/answer image crops already stored as lossless WebP. They are packed without further compression, so the extracted folder is roughly the zip size.

**Which zip has study / practice mode?** None. The student zips ship explorer mode only. `IB_BIO_STUDY_V2.html`, `IB_MATHAA_STUDY_V2.html` and `IB_PHYSICS_STUDY_V2.html` exist in the developer source under their subject folders but are not packaged.

**An image is missing?** A few questions have no answer crop (labeled "无答案图"). If all images break, you probably copied the HTML without its `data/` folder.

**Does progress sync?** No — it stays in the local browser and is lost when the cache is cleared.

**Phone / iPad?** It opens, but the interface is designed for desktop; filters are cramped on small screens.

**Chinese questions?** Original IB English wording; topic tags are Chinese.

---

## Sources

Questions and papers come from public IB study sites, collected and organized by an automated pipeline, for personal study and research only.

## License

MIT (see [LICENSE](LICENSE); each student zip includes a copy). Bank content copyright belongs to the original authors; this project only indexes it and makes no commercial use.
