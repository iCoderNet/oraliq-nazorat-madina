"""Topshiriq ajratish sifatini o'lchash (precision / recall / F1).

    python eval/run_eval.py --mode rule      # bazaviy qoidaviy usul (API kalit kerak emas)
    python eval/run_eval.py --mode llm       # OpenRouter orqali LLM (OPENROUTER_API_KEY kerak)

Hisoblanadi:
* Xabar darajasida: topshiriq / topshiriq emas klassifikatsiyasi (precision, recall, F1).
* Topshiriq darajasida: (ijrochilar to'plami, muddat) juftligi to'g'ri topilganlar.
* Alohida: ijrochi aniqligi va muddat aniqligi.
Barcha nisbiy sanalar 2026-12-10 10:00 (payshanba, Asia/Tashkent) ga nisbatan.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

from app.db import Database  # noqa: E402
from app.employees import Directory  # noqa: E402
from app.extractor import LLMExtractor, RuleExtractor  # noqa: E402

TZ = ZoneInfo("Asia/Tashkent")
NOW = datetime(2026, 12, 10, 10, 0, tzinfo=TZ)


def prf(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"precision": round(p, 3), "recall": round(r, 3), "f1": round(f, 3), "tp": tp, "fp": fp, "fn": fn}


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["rule", "llm"], default="rule")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    load_dotenv(ROOT / ".env")

    db = Database(":memory:")
    directory = Directory.from_yaml(db, str(ROOT / "eval/employees.yaml"))
    # "hamma" guruhi - barcha xodimlar
    for e in db.employees():
        db.ex("UPDATE employees SET groups=? WHERE id=?", (json.dumps(e.groups + ["hamma"]), e.id))

    if args.mode == "llm":
        from app.llm import OpenRouterClient

        llm = OpenRouterClient(os.environ["OPENROUTER_API_KEY"], os.getenv("LLM_MODEL", "anthropic/claude-sonnet-4.5"))
        extractor = LLMExtractor(llm, TZ)
    else:
        names = [a for e in db.employees() for a in [*e.aliases, e.full_name]]
        extractor = RuleExtractor(TZ, names)

    rows = [json.loads(l) for l in (ROOT / "eval/dataset.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    msg = {"tp": 0, "fp": 0, "fn": 0}
    task = {"tp": 0, "fp": 0, "fn": 0}
    assignee_ok = deadline_ok = matched_total = 0
    details = []

    for row in rows:
        res, _ = await extractor.extract(row["text"], NOW)
        gold = row.get("tasks", []) if row["is_task"] else []
        pred = []
        for t in res.tasks if res.is_task else []:
            keys = sorted({e.key for e in directory.resolve(t.assignees).employees})
            dl = t.deadline.strftime("%Y-%m-%d %H:%M") if t.deadline else None
            pred.append({"assignees": keys, "deadline": dl})

        if row["is_task"] and res.is_task:
            msg["tp"] += 1
        elif res.is_task:
            msg["fp"] += 1
        elif row["is_task"]:
            msg["fn"] += 1

        unmatched = list(pred)
        for g in gold:
            gk = sorted(g["assignees"])
            best = next((p for p in unmatched if p["assignees"] == gk), None) or (unmatched[0] if unmatched else None)
            if best is None:
                task["fn"] += 1
                continue
            unmatched.remove(best)
            matched_total += 1
            a_ok = best["assignees"] == gk
            d_ok = best["deadline"] == g["deadline"]
            assignee_ok += a_ok
            deadline_ok += d_ok
            if a_ok and d_ok:
                task["tp"] += 1
            else:
                task["fp"] += 1
                task["fn"] += 1
        task["fp"] += len(unmatched)
        details.append({"id": row["id"], "gold": gold, "pred": pred})

    report = {
        "mode": args.mode,
        "messages": len(rows),
        "message_level": prf(**msg),
        "task_level": prf(**task),
        "assignee_accuracy_on_matched": round(assignee_ok / matched_total, 3) if matched_total else None,
        "deadline_accuracy_on_matched": round(deadline_ok / matched_total, 3) if matched_total else None,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    out = Path(args.out or ROOT / f"eval/results_{args.mode}.json")
    out.write_text(json.dumps({**report, "details": details}, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
