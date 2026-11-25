# Island text (captions) — plan

Status: **implemented** 2026-11-25 (`app/src/renderer/src/island/captions.ts`, `ReplyText.tsx`; playground defaults kept). Verified in the playground timeline and in the app with `JORVIS_UI_DEMO=1`; karaoke timing with real Gemini audio still to be checked live.

## Decisions (2026-11-25)
- Reply text: **sentence by sentence + karaoke** — only the sentence being spoken is shown; its words light up as Jorvis says them.
- User's words: **small dim line above the reply** — stays visible while Jorvis answers.
- Height: **up to 3 lines** for the reply sentence.
- Linger: **reading-time based**, and never collapse while the mouse is over the island.

## Today (why it needs a redesign)
`Captions` shows one line: the user's words while listening/thinking, otherwise the last 150 characters of the reply
with a leading "…". Long replies are unreadable, the text runs ahead of/behind the voice, every new word re-wraps
and re-triggers the island's height spring, and the user's question disappears once the reply starts.

## Layout (expanded island)
```
 [orb]  "open downloads and find the newest pdf"        ← user line: 12.5 px, 45 % white, 1 line, … at start
        The newest PDF in Downloads is the Q3 report,    ← reply sentence: 15 px, up to 3 lines
        saved yesterday.                                   spoken words 100 % white, upcoming words 35 %
                                                  [Stop]
```
| Phase | Line 1 (small, dim) | Main text |
|---|---|---|
| listening, nothing heard yet | — | "Listening…" + hint "release Ctrl+Space to send" |
| listening, speech arriving | — | the user's words live (main size, last 3 lines) |
| thinking | the user's words | "Thinking…" (shimmering) |
| speaking | the user's words | current reply sentence, karaoke |
| acting | the user's words | running step title (as now) + step list below |
| confirm / error | — | question / error (as now) |
| idle after reply | the user's words | last sentence, fully lit, until linger ends |

The separate state label ("Jorvis", "Listening…") disappears when there is real text; the orb + liquid rim already show the state.

## Karaoke timing (the hard part)
Gemini Live sends the output transcript as untimed text deltas, interleaved with 24 kHz audio chunks. No word timestamps.
Estimate per turn:
- `receivedSec` = audio queued for this turn, `playedSec` = audio actually played (Player knows its clock), `chars` = transcript received.
- Spoken position = `chars × playedSec / receivedSec` (text and audio stream together, so the ratio stays close).
  Re-estimated every frame; at turn end it snaps to the full text. Words are lit up to that character, with a short
  soft edge (the next word fades in over ~120 ms) so estimation error is invisible.
- Barge-in / Stop: freeze the lit part and fade the sentence out (what was not heard is never shown as "said").

## Sentences
- Split on `. ! ?` (+ quotes) followed by a space; keep abbreviations like "e.g." / "Dr." / numbers like "3.5" together.
- Current sentence = the one containing the spoken position. Change = old sentence slides up 6 px + blurs out (150 ms),
  new one fades in — the island height animates once per sentence, not per word.
- A sentence longer than 3 lines pages at the last comma/semicolon that fits (clause by clause).

## Linger
Collapse after `3 s + (characters of the last sentence) / 15 per s`, capped at 12 s; paused while hovering, restarted on mouse leave.

## Other text rules
- Strip markup (as now), collapse whitespace, never show URLs or file paths with slashes in captions (the model already avoids them).
- User line: 1 line, start-truncated (`…newest pdf`), so the end of what was said is visible.
- Reduced motion: no karaoke animation or slide; sentences swap with a plain fade.

## Build steps
1. **Playground first** (`app/playground/island.html`): a fake reply stream (text + simulated audio clock) to tune
   karaoke speed, soft edge, sentence transition and line height in the browser.
2. Port: `island/captions.ts` (sentence splitter + timing model, unit-tested), `Player.playedSeconds()`/turn accounting,
   `Captions` component rewrite, controller keeps per-turn `receivedSec`/`chars`, linger timer in controller.
3. Demo mode (`JORVIS_UI_DEMO=1`) streams a scripted reply with fake audio timing; record and check frames.
4. Real voice check with the e2e WAVs + a live turn.

## Risks
- Estimated timing can drift on long pauses inside a reply; mitigated by re-estimating every frame and snapping at turn end.
- Very long single sentences (lists read aloud) — handled by clause paging.
