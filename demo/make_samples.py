"""Create the controlled demo environment in demo/sample-files (all content is original, generated here).

    cd backend
    uv run python ../demo/make_samples.py              # (re)create sample files
    uv run python ../demo/make_samples.py --downloads  # also copy two demo PDFs into your Downloads folder

Running it again resets the folder to a clean state (only files inside demo/sample-files are removed).
"""

from __future__ import annotations

import argparse
import csv
import os
import shutil
import time
from pathlib import Path

import docx
from fpdf import FPDF
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
OUT = HERE / "sample-files"

REPORT = {
    "title": "Q3 Field Report - Solar Microgrid Pilot",
    "paras": [
        "This report covers the third quarter of the solar microgrid pilot in three rural schools. "
        "The goal of the pilot is to keep classrooms powered during grid outages and to cut diesel use.",
        "Results. Average daily outage time at the schools fell from 3.1 hours to 0.4 hours. Diesel "
        "generator runtime dropped by 72 percent compared with the same quarter last year. Battery "
        "health stayed above 96 percent of rated capacity.",
        "Problems. One inverter failed in August after a lightning strike and was replaced within four "
        "days. Dust on the panels reduced output by about 9 percent in September; a monthly cleaning "
        "schedule has now been agreed with school staff.",
        "Costs. Total operating cost for the quarter was 4,850 USD, 18 percent under budget, mainly "
        "because of lower fuel purchases.",
        "Next steps. Add remote monitoring to all three sites, train two local technicians per school, "
        "and prepare a proposal to extend the pilot to five more schools in spring.",
    ],
}

MEETING = """Weekly team sync - notes

Attendees: Dana, Malik, Sofia, Jun

1. Website relaunch moves to 12 December. Design review on Thursday.
2. Malik to send the updated budget sheet by Friday.
3. Customer survey: 214 responses so far; top request is a dark mode.
4. Sofia raised the risk that the payment provider changes its API in January.

Action items
- Dana: book the usability test room.
- Jun: draft the release notes.
- Everyone: review the onboarding checklist.
"""

IDEAS = """# Product ideas backlog

- Offline mode for the mobile app
- Voice notes that turn into to-do items
- Weekly digest e-mail with the three most important changes
- Shared shopping lists with live updates
"""


def pdf(path: Path, title: str, paras: list[str]) -> None:
    doc = FPDF()
    doc.add_page()
    doc.set_font("Helvetica", "B", 16)
    doc.multi_cell(0, 9, title)
    doc.ln(3)
    doc.set_font("Helvetica", size=11)
    for p in paras:
        doc.multi_cell(0, 6, p)
        doc.ln(2)
    doc.output(str(path))


def word(path: Path, title: str, paras: list[str]) -> None:
    d = docx.Document()
    d.add_heading(title, level=1)
    for p in paras:
        d.add_paragraph(p)
    d.save(str(path))


def image(path: Path, color: tuple[int, int, int], label: str) -> None:
    img = Image.new("RGB", (640, 400), color)
    ImageDraw.Draw(img).text((24, 24), label, fill=(255, 255, 255))
    img.save(path)


def build() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)

    pdf(OUT / "q3-field-report.pdf", REPORT["title"], REPORT["paras"])
    pdf(OUT / "invoice-2026-114.pdf", "Invoice 2026-114",
        ["Bill to: Northwind Studio", "Website maintenance, October: 1,200 USD",
         "Hosting, October: 85 USD", "Total due by 30 November: 1,285 USD"])
    word(OUT / "project-proposal.docx", "Proposal: Community Repair Cafe",
         ["We propose a monthly repair cafe where volunteers help neighbours fix electronics, "
          "clothes and bikes instead of throwing them away.",
          "Budget for the first six months is 2,400 USD for tools, room rent and snacks.",
          "Success will be measured by the number of items repaired and kilograms of waste avoided."])
    (OUT / "meeting-notes.txt").write_text(MEETING, encoding="utf-8")
    (OUT / "ideas.md").write_text(IDEAS, encoding="utf-8")
    (OUT / "draft-old-1.txt").write_text("Old draft, superseded by the proposal.\n", encoding="utf-8")
    (OUT / "draft-old-2.txt").write_text("Another outdated draft.\n", encoding="utf-8")
    with (OUT / "budget-2026.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerows([["Item", "Q1", "Q2", "Q3", "Q4"], ["Hosting", 255, 255, 270, 270],
                     ["Design", 1200, 800, 0, 400], ["Marketing", 500, 650, 700, 900]])
    image(OUT / "team-photo.png", (59, 130, 246), "team photo (placeholder)")
    image(OUT / "logo-draft.jpg", (236, 72, 153), "logo draft")

    # Spread modification times so "most recent" questions have a clear answer.
    now = time.time()
    for i, p in enumerate(sorted(OUT.iterdir())):
        os.utime(p, (now - 86400 * (i + 1), now - 86400 * (i + 1)))
    os.utime(OUT / "q3-field-report.pdf", (now - 600, now - 600))
    print(f"Created {len(list(OUT.iterdir()))} files in {OUT}")


def to_downloads() -> None:
    from win32com.shell import shell, shellcon  # type: ignore[import-not-found]

    dl = Path(shell.SHGetKnownFolderPath(shellcon.FOLDERID_Downloads))
    for name in ("invoice-2026-114.pdf", "q3-field-report.pdf"):
        shutil.copy2(OUT / name, dl / f"jorvis-demo-{name}")
        os.utime(dl / f"jorvis-demo-{name}")  # newest file in Downloads
        time.sleep(1.1)
    print(f"Copied 2 demo PDFs into {dl} (prefixed 'jorvis-demo-')")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--downloads", action="store_true", help="also copy demo PDFs to Downloads")
    args = ap.parse_args()
    build()
    if args.downloads:
        to_downloads()
