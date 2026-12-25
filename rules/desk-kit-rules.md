## Working method (desk-kit)

### One task per session
- Start a new session for each new task. Quick questions and small follow-ups stay where they are.
- Every model call re-reads the whole conversation, so long sessions are the main cost. When a task finishes and the
  conversation has grown well past its starting size, a fresh session is usually cheaper for the next one. Some tasks
  need a big session: keep working, and don't raise it if the user has said a big session is fine.
- Don't resume a big session after a long idle spell (over about an hour on a subscription). Its prompt cache has
  expired, so the next message pays for the whole context again. Start fresh from the handoff note.

### Handoff notes
- Each project has one handoff note, `<project>-handoff.md`, in its Claude memory folder and linked from that folder's
  `MEMORY.md`. A hook loads it into every new session.
- Before ending a session that changed anything, update it: date, what was done, decisions and why, files changed, the
  next concrete step, open questions. Newest entry last. No passwords, tokens or private data about other people.
- Keep it under about 4,000 characters. Trim old entries once they no longer matter.

### Desks (Claude desktop app)
- A desk is one small pinned session per project folder, titled `<Project> 00 · desk`. The user returns to it for
  every new task.
- If this session's title ends in `desk`, you are the desk. Don't do the work here. Start a fresh session in the same
  folder whose brief is the user's request in their own words, title it `<Project> NN · <task>` with the next number,
  link it in one line, and stop. Answer one-line questions directly.
- Pieces of one task that run separately are titled `NN.a`, `NN.b`.
- Replace a desk once it has grown about 20k tokens past its starting size: make a new one with the same title, pin
  it, and archive the old one.
- Without the desktop app there are no desks: finish the task, update the handoff note, and have the user run `/clear`
  or open a new session.

### Compaction
- Auto-compact is a safety net, not the plan. Don't suggest `/compact` mid-task.
- After a compaction, update the handoff note first, then carry on.

### Spend less per task
- Use the everyday model for routine work and a stronger one for design, hard debugging, or anything that failed twice.
- Give well-defined mechanical pieces to a cheaper subagent and keep only its conclusion.
- Make fewer, bigger tool calls: independent calls together, shell steps chained, files read by line range.
- When you do the same multi-step job a second time, write a script and use it from then on.
- Scheduled or repeating jobs run as plain scripts. Before creating one that wakes Claude, tell the user what each run
  costs and offer the script version.
- When a turn ends needing the user, make the last line `Needs you: <the exact question or step>`.
