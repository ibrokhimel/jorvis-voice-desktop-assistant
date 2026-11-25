# Demo script (3-5 minutes)

> **Automated version:** `demo/jorvis-demo.mp4` was recorded with `backend/scripts/record_demo.py`. It plays a subset of this script with synthesized voice; start the app with `JORVIS_DEV_DRIVER=1` (and optionally `JORVIS_STEP_DELAY_MS=800`) first. The script below is for a live, narrated demo.

Hold the push-to-talk key (default Ctrl+Space) while speaking; release to send. Speak naturally; exact wording may vary.

## Before recording

1. Reset the controlled environment:
   ```powershell
   cd backend; uv run python ../demo/make_samples.py
   ```
2. Start Jorvis: `powershell -ExecutionPolicy Bypass -File start.ps1`. Wait for the idle pill.
3. Use a headset or moderate speaker volume. Close unrelated windows. For step 10, start FreeCAD with the AI Bridge addon (task 01).
4. Optional: put a PDF in Downloads to show the "most recent PDF" request on real data; otherwise use the sample folder.

## Script

| # | Say | Expected | Brief requirement shown |
|---|-----|----------|-------------------------|
| 1 | "Open my Downloads folder and find the most recent PDF." (or "Look in the sample files folder and find the most recent PDF.") | Explorer opens; Jorvis names the PDF (sample set: Q3 field report) | Real desktop action, spoken response |
| 2 | "Read it and give me a short summary." | Follow-up resolved ("it"); step list shows reading; spoken summary | Context retention, follow-up |
| 3 | "Save that summary as a markdown file." | `.md` created in the allowed folder, opens in Notepad; says the name | Multi-step in one request (save + open) |
| 4 | "Organize the sample files by type." | Amber confirmation card with preview of moves | Confirmation before sensitive action |
| 5 | "Yes." (or press Yes) | Step list shows files moving, 10 of 10, done cue | Multiple actions, progress feedback |
| 6 | Reset (`make_samples.py`) or continue. Ask "Tell me what you can do with my files." and, while Jorvis is speaking, press the key and say "Actually, open the sample files folder." | Speech cuts off at once; new request is answered | Barge-in and redirect |
| 7 | "Organize the sample files by type." then, as the files start moving, say "Stop!" (or press Esc) | Cancelled mid-way (for example after 8 of 10); Jorvis says "Stopped." | Cancel an ongoing action |
| 8 | "Delete the old drafts." then "No." | Confirmation card; declined; files kept; Jorvis confirms nothing was deleted | Confirmation, decline path |
| 9 | "Open the file budget twenty thirty." | Step shows a cross; Jorvis: "I couldn't find a file named budget twenty thirty" and suggests alternatives | Handling unsuccessful actions |
| 10 | "Search the web for solid-state batteries and save the key points in a document." | Google Search grounded answer; summary saved as `.md`; opened | Web research saved to a document, multi-step |
| 11 | "Open FreeCAD and tell me which project is currently open." | Reports the active document (for example "Design"); if FreeCAD is closed, fails fast with a clear message | Cross-task FreeCAD integration (requires FreeCAD and the task-01 AI Bridge addon) |

## Notes for the presenter

- Narrate the island states as they change: listening, thinking, speaking, acting, waiting for input.
- Show the tray menu once (hotkey picker, sound cues).
- If the voice "yes" is slow (2-3 s), press the Yes button; mention it is instant.
- If a step misbehaves, the JSONL logs in `logs/` are evidence of what happened.
- Re-run the reset command between takes of steps 4-8.


## Optional segment: pull the island (added 2026-11-25)

The automated video predates this; show it live (about 40 s).

1. After a reply, let the island fold into the pill. Drag it down a little: it stretches, shows "Release to open", and reopens the last reply.
2. Drag it down further (about 150 px): "Release for panel" appears; release. The panel opens with the history.
3. Type "set a timer for 20 seconds called tea" in the field and press Enter. A timer card with a countdown appears.
4. Hover a round button: its label appears and disappears with the pointer. Press "New session": the history clears.
5. Press Esc (or flick the island up). The keyboard returns to the app you were using.
