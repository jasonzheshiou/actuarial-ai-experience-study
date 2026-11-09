# The token budget — what a request may ask for, and who decides

Measured on **2026-11-08** against `http://192.168.1.59:8080` (`Qwen3.8-Flash-Next`,
API 0.18.8). Every number below was read from the server or measured against it in this
session; none is assumed. The point of writing them down is that the two things that used
to be assumed here were both wrong in the unsafe direction.

## What the server actually says

| Fact | Value | Where it comes from |
|---|---|---|
| Context window | 262,144 tokens | `/v1/models` → `context_length` |
| Completion cap | **65,536** tokens | `/health` → `max_tokens_cap` |
| Over the cap | **refused with 400**, not truncated | `max_tokens_over_cap: "400"` |
| Default if omitted | 8,192 tokens | `/health` → `max_tokens_default` |
| Prompt counter | `POST /v1/messages/count_tokens` → `input_tokens` | `/health` → `endpoints` |
| Counter cost | 59 ms for 43k chars, 336 ms for 344k | measured |
| Reasoning | counted **inside** the same budget | `token_budget_covers_reasoning: true` |

Two of these change how the code has to be written. The cap is **policy enforced by
refusal**: a request asking for 66,000 completion tokens does not get 65,536 of answer,
it gets an error and no answer at all. And the default when `max_tokens` is omitted is
8,192 — an eighth of what is allowed — so the field is always sent explicitly, otherwise
"we allow the maximum" would quietly mean "we ask for a small answer and call it done".

## The measurement that mattered

The budget used to be sized from a character count at four characters per token. That was
tested against the server's own counter on the text this app actually sends:

| Text | chars | real tokens | chars/token | old estimate | error |
|---|---|---|---|---|---|
| Fact sheet, whole measure + factor cut | 6,035 | 4,704 | **1.28** | 1,508 | −68% |
| Fact sheet, whole measure | 3,811 | 2,973 | **1.28** | 952 | −68% |
| Synthetic ledger lines | 43,000 | 18,808 | 2.29 | 10,750 | −43% |
| Ordinary English prose | — | — | ≈4.0 | — | ≈0 |

Ledger lines are dense numerics — `LEVEL IP|612|517.3|1.184|1.02|1.37|41208|0.87` — where
every digit group and pipe is its own token, so the real ratio is a third of what prose
would suggest. The error was **under**-estimating the prompt, which inflates the room left
for the answer, which produces exactly the 400 the server hands out. A single constant
cannot be right for both kinds of text, so the constant is no longer relied on.

## The rules now

1. **Limits are read, never hardcoded.** `max_tokens = "cap"`, `context_length = "auto"`
   in `[llm]`, resolved from `/v1/models`, cached 300 s. Restart the server with a
   different cap and nothing here needs changing.
2. **Prompts are counted by the server.** `LocalOpenAIProvider.count_tokens()` posts the
   exact message list to `/v1/messages/count_tokens`, caches by content hash (a Streamlit
   re-run of the same page costs nothing), and includes the chat template, which no
   character count can see.
3. **Ask for the whole cap, then fit.** `max_tokens = min(cap, window − prompt − 64)`.
   With this server and a normal fact sheet that is the full 65,536 — the model is never
   left short by our own conservatism.
4. **If there is no room, refuse before sending.** Below 512 tokens of free room the call
   raises `PromptTooLarge` and says what to do (narrow the view, lower `[llm] max_facts`,
   shorten the chat). A doomed request is not sent and watched to fail, and the message is
   written for the person who has to act on it.
5. **A cut answer is a failed answer, said out loud.** `finish_reason == "length"` sets
   `truncated`. On the analyst cards a cut reply is reported as a failed analyst with the
   token counts, not as a shorter list of recommendations — a partial list reads as a
   modest opinion instead of a failure. In the chat, the answer is kept (it may still be
   useful) and flagged as possibly ending mid-sentence. In JSON, **no retry**: an identical
   request is cut in the same place, and on a 65k ceiling that costs minutes.

The fallback estimate survives only for servers with no counter, at
**1.25 characters per token** — below every ratio measured above, so it can only
over-estimate a prompt. Over-estimating gives a request less room than it needed, which is
recoverable; under-estimating asks for room that does not exist, which is a hard failure.

## What this looks like on the pages

* Statistical Screen, LLM Recommendations — the per-analyst table carries **prompt tokens**
  and **asked for**; the raw-reply expander spells it out, and a cut reply raises a warning
  saying why nothing was retried.
* Ask the Data — the caption under each answer reads
  `prompt 2,973 · asked for 65,536`, and a truncated answer gets its own warning.
* Both paths keep the numbers in the stored artifact, so a page re-run does not lose the
  fact that a reply was cut.

## Deliberate limits, stated

* Counting is one extra round trip per distinct prompt (~60 ms measured, against calls
  that run tens of seconds). It is not free and it is not pretend-free.
* A server without a counter falls back to the estimate and stops asking for the rest of
  the process — but that estimate over-counts prose by roughly 3×, so on such a server a
  very large prompt may be refused while it would in fact have fitted. The safe direction
  is also the pessimistic one.
* With `thinking = "on"`, reasoning tokens are charged against the same completion budget
  (measured elsewhere on this server: ~9k tokens and ~185 s versus ~1k and ~30 s with
  thinking off). A `truncated` answer with thinking on therefore means the *reasoning*
  ate the room, and the fix is a smaller prompt, not a bigger cap. `config.toml` ships
  `thinking = "off"`.
* The guard cannot know how long the answer *needs* to be. It guarantees the request is
  legal and that the model was offered everything available; an answer that needs more
  than 65,536 tokens of output still gets cut, and is now reported as such.

## Where it is tested

`tests/test_token_budget.py` — 16 tests, no network. The fallback estimate against the
measured ratio; room arithmetic including the negative case; the whole-cap ask when the
window allows it; shrink-to-fit at a 250k prompt; refusal-before-sending with the message
a user can act on; the counter used once per identical prompt; the fallback when a server
has no counter and that it stops asking; a cut-off JSON not retried; and the analyst and
chat records carrying the truncation through a page re-run.
