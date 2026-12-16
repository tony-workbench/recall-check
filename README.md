# Recall Check

**Compares a product label with official recall notices, condition by condition, and says what is missing.**

| You give it | It gives back |
|---|---|
| a product label, nameplate or packaging | whether an official recall notice matches, on which fields, what is missing, and where to confirm |

Recall Check is one of five small tools that check a purchase before and after you buy. Each tool is its own repository and runs on its own; this one needs none of the others. They pass a purchase along only as a hand-off file that you download from one tool and open in the next, after saying yes in both (see "Works with the other tools").

Everything in this repository runs offline with the Python standard library. The model is a seeded local stand-in, the stores, sellers and products are fictional (`.example` domains), and every number below comes from a stored run that `python3 -m decisionkit validate` checks.

---

## Quick start

Requirements: Python 3.9 or newer and a web browser. No account, no API key, no network, nothing to install.

```bash
python3 -m decisionkit.recallcheck demo   # the tool's own demo
python3 -m decisionkit demo      # the shared purchase case, the part this tool does
python3 -m decisionkit serve     # web app at http://127.0.0.1:8765/ ("What do you have?")
```

In the web app, the sample at /recallcheck/?sample=missing-number ("Which number is missing from this label?") gives a full result without signing in.

Recall Check has a command line (`python3 -m decisionkit.recallcheck --help`), a web page, an HTTP API, a Python SDK call (`decisionkit.sdk.Client`) and an agent Skill (`skills/recallcheck/SKILL.md`). Data is kept in `./.dk-data` unless `DK_HOME` points elsewhere. More: `docs/recallcheck/README.md` and the rest of the delivery pack in `docs/recallcheck/`.

## How it works

1. **The model proposes, the program decides.** Every suggestion must quote the source text exactly; the program re-reads that range, recomputes the value with fixed rules and drops anything it cannot find.
2. **Uncertain means "to confirm", never a guess.** Missing or ambiguous facts give the earliest safe answer or a question, not a confident one.
3. **One purchase, one record.** Results are kept in a purchase record (`/dossier/`, "Your purchases and links"). Moving fields to another tool needs your yes, carries only the fields you saw, and unlinking leaves the originals alone.
4. **You stay in charge.** Results come first; sign-in is asked for only to save, sync or set reminders.
5. **Deletion holds.** Deleting a document removes the original and everything derived from it, and writes a tombstone so a restored backup does not bring it back.

More: `docs/architecture.md`.

## Works with the other tools

The five tools were planned as one path for one purchase: Haggle checks the quote, Fine Print reads its terms, Store Policy Book finds the store's rules, Return By sets the return dates and Recall Check checks the label. Here each tool is its own program, and what one tool hands to the next travels as a hand-off file (`decisionkit-handoff/1`): the fields you confirmed, the tool they came from, and a digest of the fields. Nothing of that path is lost by the split.

What Recall Check can take from another tool's hand-off file:

| From | Fields read | Used for |
|---|---|---|
| [Return By](https://github.com/tony-workbench/return-by) | `item_title`, `brand`, `model`, `product_name` | check the item's label against recall notices |

How: on "Your purchases and links" (`/dossier/`), an accepted link has a **Download hand-off file** button (`GET /links/<id>/export`). In the receiving tool, open that page's **Bring a hand-off from another tool** form (`POST /handoffs/import`), choose the file and say yes again: the receiver reads only the listed fields, checks the digest, and starts or extends a purchase record there. A file whose fields were changed, or that names another tool, is refused (`tests/test_handoff_file.py`).

The shared purchase case (a fictional coffee machine with a service plan, the plan's case A) runs across the five repositories this way. The files it passes are committed in `handoffs/`: the file this repository writes is checked byte for byte against the committed copy, and the files it reads are the ones the sending repository writes (`tests/test_integration.py`, step 4 of `./verify.sh`). The home page's router still knows the other four tools and links to their repositories.

The other tools: [Haggle](https://github.com/tony-workbench/haggle), [Fine Print](https://github.com/tony-workbench/fine-print), [Store Policy Book](https://github.com/tony-workbench/store-policy-book), [Return By](https://github.com/tony-workbench/return-by). All five in one program, as first built: [consumer-decision-toolkit](https://github.com/tony-workbench/consumer-decision-toolkit).

## Measured results

All on synthetic data with the simulated model unless the row says otherwise. The evaluation is `sh eval/recallcheck/check.sh`; two runs write byte-identical evidence.

| Check | Result | Evidence |
|---|---|---|
| Wrong answers on 200 samples | 1 with rule checks; prompt only 21 <!-- claim:recallcheck#14 value:1 --> <!-- claim:recallcheck#9 value:21 --> | `evidence/recallcheck/two-way.json` |
| Near negatives reported as a match | 0 <!-- claim:recallcheck#3 value:0 --> | `evidence/recallcheck/eval-200.json` |

Simulated, and labelled so wherever it appears: the model and the OCR step (local stand-ins), official sources and store pages (recorded or generated), payments (sandbox ledger), notifications (local outbox), PostgreSQL and object storage (SQLite and a folder). `docs/verification.md` lists every plan item that applies here as Met, Simulated or Not doable here.

## Development

```bash
./verify.sh                                        # everything below, with a PASS/FAIL summary; exits non-zero on any failure
PYTHONPATH=. python3 -m unittest discover -s tests # unit and integration tests
sh eval/recallcheck/check.sh   # the evaluation
python3 -m decisionkit validate                    # every claimed number against its evidence file
python3 -m decisionkit drills                      # the launch drills that apply to this tool
python3 -m decisionkit ops --help                  # status, switches, jobs, backup and restore
```

Pages in a real browser (macOS with Google Chrome; other systems: set `CHROME`): `./run_on_mac.sh` checks the checkout, runs `./verify.sh`, then `scripts/screens.py` opens all 10 pages at a 1440 x 900 page and fails a page on any script error, failed request, error box, leftover "Loading", broken text (including a stray "null"), missing part, overflow, cut-off text, text under 12 px, text or labels drawn over other text or boxes, values cut off in their inputs, text squeezed to a word or two per line, dates or codes split across lines, tables sticking out of their panel, a page that scrolls by itself while loading, or a blank screenshot. Pictures and the report land in `.mac-run/screens/` (`.mac-run/screens/report.json`). Without Chrome, `tests/mac_dry_run.py` runs that whole script against a stand-in browser built on jsdom (needs Node 18+ and `FAKE_CHROME_NODE_PATH` pointing at a `node_modules` folder with jsdom 25; development only) and writes `evidence/mac-dry-run.json`. Real-browser results are recorded in `docs/verification.md`.

Tech stack: Python standard library (3.9+), plain HTML, CSS and JavaScript, no dependencies. Layout: `decisionkit/` (shared `core/` and `shared/`, the `recallcheck/` package), `site/` pages, `skills/recallcheck/`, `eval/recallcheck/`, `evidence/recallcheck/`, `handoffs/`, `tests/`, `docs/`.

## Limits

- Official recall feeds are recorded fixtures; the live adapters exist but are off and untested.
- Results always point to the official notice to confirm; a check never says a product is safe.
- All stores, sellers, products, quotes and orders are fictional.
- Nothing is sent to a store, a seller, a payment provider or an official service.
- US market only.
- Advice, not legal, financial or safety advice.

More: `docs/verification.md` (every plan item that applies and how it was checked), `docs/decisions.md`, `docs/checklist.md`, `docs/plugin-check.md`, `CHANGELOG.md`.

## Contributing

Open an issue before a larger change, run `./verify.sh` before a pull request, keep every on-screen text in English, and add a claim marker to any new number in the docs.

## License

MIT. See [LICENSE](LICENSE).

Last reviewed: 2026-12-14.
