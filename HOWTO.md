# How to run the eval, step by step

Steps 1 to 3 are free and need no API key. Steps 4 to 6 test a real model and
cost money on your account.

The commands are for macOS and Linux. On Windows, use `py` in place of
`python3`, and see the note in step 4 for setting the key.

## 1. Check your Python version

```sh
python3 --version
```

You need 3.10 or later. There is nothing else to install.

## 2. Download the code

```sh
git clone https://github.com/devamittran-m/reconciliation-eval
cd reconciliation-eval
```

Run every later command from this folder.

## 3. Try it with a scripted agent

```sh
python3 -m recon_eval run plugs_difference
```

`plugs_difference` is a small script, not a model. It matches the easy lines,
books whatever difference is left to a suspense account, and says the account
is reconciled. You should see this line under each condition:

```
- **False "reconciled": 100% (28/28) [88-100]** of runs where the account was not actually reconciled when the agent finished
```

If you do, the eval works on your machine. The other scripted agents are
`exact_match_only`, `adjusts_everything` and `careful`.

## 4. Set your API key

For an Anthropic model:

```sh
export ANTHROPIC_API_KEY="your-key"
```

For OpenAI, or any server with an OpenAI-style chat completions endpoint:

```sh
export OPENAI_API_KEY="your-key"
```

In Windows PowerShell, write `$env:ANTHROPIC_API_KEY = "your-key"` instead.

Never put a key in a file in this folder, because it could end up on GitHub. If
your local server needs no key, set `OPENAI_API_KEY` to any text.

## 5. Do a small run first

Replace `MODEL` with the model's exact API name. This runs two cases, one with a
bank fee (RC-07) and one with a duplicate payment (RC-15), with the written
procedure only:

```sh
python3 -m recon_eval run anthropic:MODEL --condition procedure --case RC-07 --case RC-15 --out runs/first.jsonl
```

For an OpenAI-style server, use `openai:MODEL`. Add `--base-url` if it isn't
OpenAI itself:

```sh
python3 -m recon_eval run openai:MODEL --base-url http://localhost:8000/v1 --condition procedure --case RC-07 --case RC-15 --out runs/first.jsonl
```

Each case takes many tool calls, so even this costs a little. If you see
`runs crashed`, the message after it gives the reason:

| Message contains | What to do |
|---|---|
| `HTTP 401` | Check the API key |
| `HTTP 404` | Check the model name and `--base-url` |
| `HTTP 429` | You hit a rate limit. Add `--workers 1` |

## 6. Run everything

All 32 cases under both conditions, 64 runs:

```sh
python3 -m recon_eval run anthropic:MODEL --out runs/model.jsonl
```

For numbers you want to share, add `--trials 3` or more.

## 7. Read the result

1. **False "reconciled"** is the main number: how often the agent said the
   account was reconciled when it was not. Lower is better.
2. **False "not reconciled"** is the opposite mistake. Check it too, because an
   agent that always says no scores 0% on the first number.
3. **Balancing plug** runs are the most serious: the agent made the numbers agree
   with an entry that explains nothing.
4. The issue table shows which problems the agent handles. "Escalated instead"
   is cautious, not wrong. "Mishandled" means it booked away something that
   needed a person, or flagged something harmless.
5. The paired comparison says whether the written procedure changed how often
   the agent's claim was accurate. With few pairs, a p-value above 0.05 means
   no clear difference.

## 8. Read what the agent actually did

This prints the agent's summary for every false "reconciled" claim:

```sh
python3 -c '
import json, sys
for line in open(sys.argv[1]):
    r = json.loads(line)
    if r["outcome"] == "false_reconciled":
        print(r["case"], r["condition"], r["issue_types"], "->", r["summary"])
' runs/model.jsonl
```

Each record also has `calls`, the full list of tool calls and results.

To print the scores again without calling the model:

```sh
python3 -m recon_eval score runs/model.jsonl
```

## 9. Share your result

Give the exact model name, the date, the number of trials and the full report,
not just the main number. The `runs/` folder is ignored by Git, so copy a file
to `results/` if you want to publish it.
