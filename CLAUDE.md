# Task 2 — Real-Time Voice-Controlled Desktop Assistant

@../_brief/COMMON.md

## Objective
Build a functional voice-first assistant that interacts with a desktop environment and performs actions from spoken instructions. Show natural, responsive, action-oriented voice interaction — **not just a chatbot with voice input**.

## Expected functionality
- Natural voice-based interaction.
- Understanding of spoken instructions.
- Spoken responses.
- Execution of real actions within a desktop environment.
- Multiple related actions from a single instruction.
- Retention of relevant conversational context.
- Understanding of follow-up instructions.
- Interrupting the assistant while it is speaking or working.
- Cancelling or redirecting ongoing actions.
- Handling of unsuccessful actions.
- User confirmation before sensitive or irreversible operations.

## Example requests
- "Open the Downloads folder and find the most recent PDF."
- "Read this document and prepare a short summary."
- "Create a new folder and organize these sample files."
- "Find information about this topic and save the results in a document."
- "Open FreeCAD and tell me which project is currently open."
- "Stop the current task and do something else."

## UI/UX expectations
- Voice interaction experience is the focus.
- The user must clearly see when the assistant is **listening, thinking, speaking, performing an action, or waiting for input**.
- Consider responsiveness, interruptions (barge-in), visual feedback, transitions and how much manual interaction is required.

## Required demonstration
- Several real desktop actions performed by voice.
- At least one **multi-step** request.
- At least one **interruption or change of instruction**.
- Use a controlled environment and sample files (keep them in `demo/sample-files/`).

## Cross-task notes
- FreeCAD example can reuse the FreeCAD MCP server from `../01-freecad-mcp`.
