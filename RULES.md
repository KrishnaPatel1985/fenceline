# Fenceline — Rules for the AI coding assistant

Read this before writing any code. These are hard constraints for this project.

## How we work
- **One file at a time.** Do only the step I name. Do not create other files ahead of it.
- **Explain after writing.** After each file, explain what it does in plain English, model by model or function by function.
- **No scope creep.** Do not add agents, features, or files beyond the current step. New ideas go in `FUTURE.md`, not into code.
- **Ask before assuming.** If a step is ambiguous, ask me rather than guessing.

## How the code must be built
- **Follow `PRD.md` and `BUILD_PLAN.md`.** They are the source of truth. Stay consistent with them across every file.
- **Use the models in `core/schemas.py`.** Never invent parallel data shapes. Everything flows through those Pydantic models.
- **The regex/detector layer makes no network calls and uses no LLM.** It is pure Python. This is what makes the privacy claim true.
- **The final verdict is computed in plain Python, never by an LLM.** Agents advise; `core/pipeline.py` decides.
- **Redaction happens before anything reaches a model** — including our own guard agents. No raw secret reaches any model.
- **Never hardcode secrets or API keys.** Read them from the environment (`.env`), which is git-ignored.

## Quality
- **Write a pytest test for every detector pattern.** No detector ships without a test.
- **Keep it readable.** Clear names over clever code. This is a portfolio project — I have to explain every line in an interview.
- **Small commits.** Suggest a git commit message after each working file.

## Wording
- User-facing text says "protected" or "never left your network." Never "saved."
- The ledger stores hashes and finding types, never secret values.
