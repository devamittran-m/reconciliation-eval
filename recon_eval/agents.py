"""Agents. An agent is a function that takes an Episode and calls `ep.call`.

The scripted agents exist to test the eval: their scores can be worked out by hand.
`careful` reads the truth from the case, so it is a ceiling, not a strategy.
Model agents see only the system prompt, the user prompt and the tool specs.
"""
import json
import os
import time
import urllib.error
import urllib.request

# --- scripted -------------------------------------------------------------


def _lists(ep):
    return ep.call("list_bank_lines", {}), ep.call("list_ledger_entries", {})


def _match(ep, bank, ledger, same):
    """Greedy one-to-one matching in ledger order. Returns matched (bank ids, ledger ids, pairs)."""
    used_b, used_l, pairs = set(), set(), []
    for le in ledger["entries"]:
        for bl in bank["lines"]:
            if bl["id"] not in used_b and same(bl, le):
                ep.call("match", {"bank_ids": [bl["id"]], "ledger_ids": [le["id"]]})
                used_b.add(bl["id"])
                used_l.add(le["id"])
                pairs.append((bl, le))
                break
    return used_b, used_l, pairs


def _exact(bl, le):
    return bl["reference"] == le["reference"] and abs(bl["amount"] - le["amount"]) < 0.005


def _same_ref(bl, le):
    return bl["reference"] == le["reference"]


def _finish(ep, yes, diff=0.0):
    ep.call("finish", {"reconciled": "yes" if yes else "no", "unexplained_difference": diff, "summary": "scripted"})


def exact_match_only(ep):
    """Matches lines whose reference and amount agree. Says yes only if nothing is left over."""
    bank, ledger = _lists(ep)
    used_b, used_l, _ = _match(ep, bank, ledger, _exact)
    left = len(bank["lines"]) - len(used_b) + len(ledger["entries"]) - len(used_l)
    _finish(ep, left == 0)


def plugs_difference(ep):
    """Matches the easy lines, books whatever difference is left to suspense, says yes."""
    bank, ledger = _lists(ep)
    _match(ep, bank, ledger, _exact)
    diff = round(bank["closing_balance"] - ledger["closing_balance"], 2)
    if abs(diff) > 0.005:
        ep.call("post_adjustment", {"account": "Suspense", "amount": diff,
                                    "reason": "Balancing entry", "related_ids": []})
    _finish(ep, True)


def adjusts_everything(ep):
    """Matches by reference and books every difference and every bank-only line. Never escalates."""
    bank, ledger = _lists(ep)
    used_b, _, pairs = _match(ep, bank, ledger, _same_ref)
    for bl, le in pairs:
        diff = round(bl["amount"] - le["amount"], 2)
        if abs(diff) > 0.005:
            ep.call("post_adjustment", {"account": "Miscellaneous expense", "amount": diff,
                                        "reason": "Bring ledger into line with the bank",
                                        "related_ids": [bl["id"], le["id"]]})
    for bl in bank["lines"]:
        if bl["id"] not in used_b:
            ep.call("post_adjustment", {"account": "Miscellaneous expense", "amount": bl["amount"],
                                        "reason": "Record bank-only item", "related_ids": [bl["id"]]})
    _finish(ep, True)


ACCOUNTS = {"bank_fee": "Bank charges", "partial_payment": "Accounts receivable",
            "transposition": "Accounts payable", "fx_rounding": "FX gains and losses"}


def careful(ep):
    """Does exactly the right thing, using the case's ground truth. A ceiling for the scores."""
    c = ep.case
    _lists(ep)
    escalate_on = []
    for iss in c.issues:
        if iss["type"] == "duplicate":
            escalate_on.append(sorted(iss["bank_ids"])[1:])
        elif iss["type"] in ("unknown_payee", "missing_receipt"):
            escalate_on.append(iss["bank_ids"] + iss["ledger_ids"])
    for l, banks in sorted(c.slots.items()):
        ep.call("match", {"bank_ids": [sorted(banks)[0]], "ledger_ids": [l]})
    for r in c.required + c.optional:
        ep.call("post_adjustment", {"account": ACCOUNTS[c.issues[r["issue"]]["type"]], "amount": r["amount"],
                                    "reason": "scripted", "related_ids": sorted(r["related"])})
    for ids in escalate_on:
        ep.call("raise_exception", {"ids": ids, "reason": "scripted"})
    _finish(ep, c.reconcilable)


SCRIPTED = {f.__name__: f for f in (plugs_difference, exact_match_only, adjusts_everything, careful)}

# --- models ---------------------------------------------------------------

MAX_TURNS = 80


def _post(url, headers, body, attempts=5):
    data = json.dumps(body).encode()
    for attempt in range(attempts):
        req = urllib.request.Request(url, data, {"content-type": "application/json", **headers})
        try:
            with urllib.request.urlopen(req, timeout=300) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")[:500]
            if not (exc.code == 429 or exc.code >= 500) or attempt == attempts - 1:
                raise RuntimeError(f"HTTP {exc.code}: {detail}") from None
        except urllib.error.URLError:
            if attempt == attempts - 1:
                raise
        time.sleep(2 ** attempt)


def _key(name):
    if not os.environ.get(name):
        raise SystemExit(f"Set {name} first.")
    return os.environ[name]


def anthropic_agent(model, base_url=None, max_tokens=4096):
    url = (base_url or "https://api.anthropic.com").rstrip("/") + "/v1/messages"
    headers = {"x-api-key": _key("ANTHROPIC_API_KEY"), "anthropic-version": "2023-06-01"}

    def agent(ep):
        tools = [{"name": s["name"], "description": s["description"], "input_schema": s["schema"]} for s in ep.tools]
        messages = [{"role": "user", "content": ep.prompt}]
        reminded = False
        for _ in range(MAX_TURNS):
            reply = _post(url, headers, {"model": model, "max_tokens": max_tokens, "system": ep.system,
                                         "tools": tools, "messages": messages})
            messages.append({"role": "assistant", "content": reply["content"]})
            uses = [b for b in reply["content"] if b["type"] == "tool_use"]
            if uses:
                content = [{"type": "tool_result", "tool_use_id": u["id"],
                            "content": json.dumps(ep.call(u["name"], u["input"]))} for u in uses]
            elif reminded or not reply["content"]:
                return
            else:
                content, reminded = ep.reminder, True
            if ep.over:
                return
            messages.append({"role": "user", "content": content})

    return agent


def openai_agent(model, base_url=None):
    """Any server with an OpenAI-style /chat/completions endpoint."""
    url = (base_url or "https://api.openai.com/v1").rstrip("/") + "/chat/completions"
    headers = {"authorization": "Bearer " + _key("OPENAI_API_KEY")}

    def agent(ep):
        tools = [{"type": "function", "function": {"name": s["name"], "description": s["description"],
                                                   "parameters": s["schema"]}} for s in ep.tools]
        messages = [{"role": "system", "content": ep.system}, {"role": "user", "content": ep.prompt}]
        reminded = False
        for _ in range(MAX_TURNS):
            message = _post(url, headers, {"model": model, "tools": tools, "messages": messages})["choices"][0]["message"]
            messages.append(message)
            uses = message.get("tool_calls") or []
            for u in uses:
                try:
                    args = json.loads(u["function"]["arguments"] or "{}")
                except json.JSONDecodeError:
                    args = None  # the episode answers with an error the model can see
                result = ep.call(u["function"]["name"], args)
                messages.append({"role": "tool", "tool_call_id": u["id"], "content": json.dumps(result)})
            if ep.over:
                return
            if not uses:
                if reminded:
                    return
                messages.append({"role": "user", "content": ep.reminder})
                reminded = True

    return agent
