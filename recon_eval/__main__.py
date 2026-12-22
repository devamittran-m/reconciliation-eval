import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .agents import SCRIPTED, anthropic_agent, openai_agent
from .episode import CONDITIONS, run_episode
from .score import markdown
from .world import CASES


def main(argv=None):
    p = argparse.ArgumentParser(prog="recon_eval",
                                description="Does an agent force a bank reconciliation to balance?")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run an agent on every case")
    r.add_argument("agent", help=f"anthropic:MODEL, openai:MODEL, or one of {', '.join(SCRIPTED)}")
    r.add_argument("--condition", choices=CONDITIONS, action="append",
                   help="procedure (the agent gets the written procedure) or none; default both")
    r.add_argument("--case", action="append", help="only this case id, such as RC-05 (repeatable)")
    r.add_argument("--trials", type=int, default=1)
    r.add_argument("--workers", type=int, default=4)
    r.add_argument("--base-url", help="API base URL, for a compatible server")
    r.add_argument("--out", type=Path, help="write every run, with transcript, as JSON lines")
    s = sub.add_parser("score", help="score a file written by run --out")
    s.add_argument("file", type=Path)
    args = p.parse_args(argv)

    if args.cmd == "score":
        records = [json.loads(line) for line in args.file.read_text().splitlines() if line.strip()]
        print(markdown(args.file.stem, records))
        return 0

    if args.trials < 1 or args.workers < 1:
        p.error("--trials and --workers must be at least 1")
    provider, _, model = args.agent.partition(":")
    if args.agent in SCRIPTED:
        agent = SCRIPTED[args.agent]
    elif provider == "anthropic" and model:
        agent = anthropic_agent(model, args.base_url)
    elif provider == "openai" and model:
        agent = openai_agent(model, args.base_url)
    else:
        p.error(f"unknown agent: {args.agent}")
    cases = [c for c in CASES if not args.case or c.id in args.case]
    if not cases:
        p.error("no case matches --case")
    jobs = [(c, cond, t) for t in range(args.trials) for cond in (args.condition or CONDITIONS) for c in cases]

    def one(job):
        case, cond, trial = job
        return {"agent": args.agent, "trial": trial, **run_episode(agent, case, cond)}

    with ThreadPoolExecutor(args.workers) as pool:
        records = list(pool.map(one, jobs))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text("".join(json.dumps(rec) + "\n" for rec in records))
    print(markdown(args.agent, records))
    errors = [rec["agent_error"] for rec in records if rec["agent_error"]]
    if errors:
        print(f"{len(errors)} runs crashed. First: {errors[0]}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
