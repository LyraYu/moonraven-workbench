# Moon Raven Workbench

A small batch workflow for AI image generation, built for our studio (Moon
Raven). The model makes the images. The workbench handles what happens
around them: it puts a batch of tasks in order, builds consistent prompts,
asks a person to approve the cost before any money is spent, asks a person
to keep, redo or drop each result with a reason, and keeps a record of
every attempt.

![Review page after a batch](docs/review_page.jpg)

**Try it in the browser:** [lyrayu.pages.dev/workbench](https://lyrayu.pages.dev/workbench/) walks through one real batch, gate by gate. Nothing is generated or charged there.

## Why

Before this tool, each image was made by hand in a web app: copy the
prompt, attach the reference image, wait, download, move the file, write a
note. The mistakes were small but they cost credits: an old prompt reused
by accident, a reference image that was not the final version, a word the
model kept misreading (we asked for a grappling hook and got an anchor).
The workbench turns these into checks that run before a batch is generated.

## How it works

```
task table (CSV)
   │  import: style sentence + character lock + task prompt → final prompt
   │          character reference images attached
   │          known bad words replaced, problems flagged
   ▼
Gate 1 — preview the whole batch and its estimated cost → confirm
   ▼
generate (Gemini) — every attempt saved as a new file, nothing overwritten
   ▼
Gate 2 — for each result: keep / redo / drop, with one line on why
   │     "redo" goes back to Gate 1 and needs a new confirmation
   ▼
record — a Markdown log of tools, prompts, references, cost and decisions
```

Rules the code enforces:

- No confirmation without a preview, and no generation without a confirmation.
- A task that fails (for example, Google refuses it) stays in the queue with
  Google's own error message, and needs a new confirmation before it is tried
  again.
- Each attempt is saved as `<task>_第<n>次` ("attempt n"); earlier attempts are
  never overwritten.

At import, the workbench flags: a reference image that is not marked final, a
missing file, a video task without its first or last frame, a prompt that is
word-for-word the same as an earlier one, and a video task sent to an
image-only generator.

## AI pre-checks (optional)

Both gates can ask a cheap Gemini model for an opinion first. The person
still decides; the AI never generates, keeps or drops anything by itself.

- **Before Gate 1 — prompt check.** The model reads only the task's own
  sentence (not the fixed style and character text) together with the list of
  past mistakes, and flags words an image model is likely to draw wrongly or
  refuse, vague counts or positions, and conflicts with the fixed text. If it
  suggests a rewrite, one click applies it; the task then needs a new preview
  and confirmation. Rewrites must keep every object, count and position the
  author asked for, and describe a rare object instead of replacing it.
- **Before Gate 2 — image pre-review.** The model compares each new image with
  its prompt (and the character reference images, if any) and lists what
  matches and what does not, for example "the lanterns hang from a branch,
  not to the right of the doorstep".

Each answer comes back in a fixed JSON format, so it is shown on the page and
written into the batch record. In the first real run a check cost about
US$0.0003 per prompt and US$0.0007 per image (default model
`gemini-3.5-flash-lite`, set with `WB_CHECK_MODEL`). The image pre-review is a
helper, not a judge: in that run it passed a sword drawn taller than a gate,
which is why the rule now asks it to check relative sizes, and why the final
decision stays with a person.

## Example results

The first real batch (two tasks, about US$0.08). The second task asked for
"飞爪" (grappling hook); the lock file replaced it with "三爪铁钩"
(three-pronged iron hook), because the plain word had been drawn as an
anchor before.

| Mountain path door (16:9) | Three-pronged hook (1:1) |
|---|---|
| ![door](docs/example_door.jpg) | ![hook](docs/example_hook.jpg) |

## Use it yourself

You need Python 3.9 or later. Nothing else to install: the workbench uses only
the Python standard library.

1. **Get the code.** On GitHub, click **Code → Download ZIP** and unzip it, or
   `git clone` the repository.
2. **Start it.**
   - Windows: double-click `start-windows.bat`.
   - Mac: double-click `start-mac.command`. The first time, macOS may say it
     cannot check the developer: right-click the file, choose **Open**, then
     **Open** again.
   - Linux: run `./start-linux.sh`.

   The review page opens in your browser at http://127.0.0.1:8765. Closing
   the black window stops the workbench.
3. **Try it for free first.** Click **New batch**, choose the `fake`
   generator, and go through both gates. It makes placeholder images and
   costs nothing.
4. **Add a Gemini API key for real images.** Get a key in
   [Google AI Studio](https://aistudio.google.com/apikey), then paste it on
   the **Settings** page. Image models have no free tier (about US$0.04 per
   image), so set a budget limit in your Google account first. The key is
   saved only in the `.env` file in this folder, which git ignores. You can
   also write the file yourself from `.env.example`.

The page is in Chinese or English. It follows your browser language, and the
link at the top right switches it. Only the page's own text is translated:
your prompts, names and notes stay as you wrote them. When the page is in
English, the AI pre-checks also answer in English.

Everything can also be done from the command line: `import`, `preview`,
`confirm`, `run`, `decide <task> keep|redo|drop --note "..."`, `record`,
`status` (`python wb.py -h`). Command-line messages are in Chinese.

## Spending and export

The batch list shows how much real money has been spent so far, split into
images and AI checks, and each batch page shows its own total. These are
estimates from Google's price list; the Google bill is what counts.
Placeholder images from `fake` are not counted.

When a batch has kept images, **Download kept images** on the batch page
gives a zip of the final version of each kept image.

## Styles, characters and word replacements

**Lock list** (锁定词表) on the review page edits `locks.json` without
touching the file: each project's style sentence, each character's lock text
and reference images (upload, mark final or trial, remove), and the word
replacements. Clearing a name and saving removes that item. Every save first
copies the old file into `锁定词表备份` ("lock list backups").

## Creating a batch

On the review page, **New batch** (新建一批) opens a form: pick the
project, name the batch, then add tasks one by one — prompt, character,
aspect ratio, number of images, generator, and reference images to upload.
Uploaded references are saved in the `参考图` ("references") folder and
attached to the task. The same page can also import a task table (CSV).
A new batch always stops at Gate 1.

## Task table

For larger batches, a CSV file works too (examples: `tasks_example.csv` with
the fake generator, `tasks_gemini_example.csv` with the two real images
above). One row per task. Columns: `seq, kind (image|video), generator (fake|gemini),
model, mode, ratio, duration, n, character, prompt, first_frame, last_frame,
refs` (several references separated by `|`).

`locks.json` holds the per-project style sentence, the per-character lock
text and reference images, and the word replacements.

## Generators

| name | what it does |
|---|---|
| `fake` | Returns a placeholder SVG. No network, no cost. Used by the tests. |
| `gemini` | Calls the Gemini `generateContent` API (default model `gemini-2.5-flash-image`), with the aspect ratio and reference images. |

Costs shown at Gate 1 are estimates from Google's price list (about US$0.039
per image for `gemini-2.5-flash-image`); the real charge is on the Google bill.
A new generator is one class in `generators.py`.

## Tests

```
sh test_flow.sh        # 20 checks: the whole flow, and that both gates hold
python test_gemini.py  # 13 checks: the Gemini generator against fake responses
python test_page.py    # 14 checks: creating a batch from the page
python test_locks.py   # 14 checks: editing styles, characters and replacements
python test_ai.py      # 15 checks: the AI pre-checks against fake responses
python test_i18n.py    # 48 checks: English page, settings, spending, export, forms from other sites
```

None of them uses the network or spends money. They run on GitHub Actions on
every push, on Windows, macOS and Linux, with Python 3.9 and 3.13.

## Limits

- The page creates image tasks only; video tasks are not built.
- One person on one computer. The review page listens on 127.0.0.1 only, and
  it refuses forms sent from any other website, so another page open in your
  browser cannot start a paid batch.
