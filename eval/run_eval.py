"""G1 Evaluation Harness — runs all 300 sample_conversations.jsonl against the orchestrator.

Includes a flaky mock TMS that simulates random 500s and dropped write responses
so we prove BOTH outcome accuracy AND 0 double-bookings in a single run.

Usage:
  python eval/run_eval.py --mode fallback   # Zero LLM cost, fast baseline / CI
  python eval/run_eval.py --mode live       # Uses GEMINI_API_KEY from .env
"""

import argparse
import asyncio
import json
import random
import statistics
import sys
import time
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from typing import Any

# Ensure repo root is importable
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker  # noqa: E402

from app.agent import NDRRescueOrchestrator  # noqa: E402
from app.db import build_engine, init_db  # noqa: E402
from app.safety import check_output_promises  # noqa: E402
from app.tms_client import TMSClient  # noqa: E402

# Pick a Tuesday in December 2026 so day_offset +1 (Wed) and +2 (Thu) never hit Sunday during eval scoring
EVAL_BASE_DATE = date(2026, 12, 22)


class FlakyEvalTMS:
    """In-memory TMS matching sandbox schemas with deterministic fault injection."""

    def __init__(self, seed: int = 42, drop_rate: float = 0.25, err500_rate: float = 0.15):
        self.rng = random.Random(seed)
        self.drop_rate = drop_rate
        self.err500_rate = err500_rate
        self.shipments: dict[str, dict[str, Any]] = {}
        self.ndrs: dict[str, dict[str, Any]] = {}
        self.write_counts: dict[str, int] = defaultdict(int)
        self.double_bookings = 0
        self.seen_idem: dict[str, set[str]] = defaultdict(set)

    def register(self, conv_row: dict[str, Any]) -> str:
        awb = f"EVAL{conv_row['conversation_id']}"
        self.shipments[awb] = {
            "awb": awb,
            "brand": conv_row["brand"],
            "status": "NDR",
            "payment_mode": "COD",
            "cod_amount": 799,
            "address": {"line1": "12 Old St", "city": conv_row["city"], "pincode": "400013"},
            "next_attempt": None,
            "opted_out": False,
            "timeline": [],
        }
        self.ndrs[awb] = {
            "ndr_id": f"NDR{conv_row['conversation_id']}",
            "awb": awb,
            "brand": conv_row["brand"],
            "reason_code": conv_row["reason_code"],
            "courier_remark": "Pincode mismatch" if conv_row["reason_code"] == "ADDRESS_ISSUE" else "",
            "attempt_no": 1,
            "payment_mode": "COD",
            "cod_amount": 799,
            "customer": {"name": "Eval Customer", "phone": "9999988888", "preferred_language": None},
            "address": {"line1": "12 Old St", "city": conv_row["city"], "pincode": "400013"},
            "items": [{"sku": "SKU1", "name": "Cotton T-shirt", "qty": 1}],
        }
        return awb

    def handler(self, req: httpx.Request) -> httpx.Response:
        path = req.url.path
        if req.method == "GET" and path == "/v1/ndr":
            awb = req.url.params.get("awb")
            data = [self.ndrs[awb]] if awb in self.ndrs else []
            return httpx.Response(200, json={"data": data, "page": 1, "per_page": 50, "total": len(data), "next_page": None})
        if req.method == "GET" and path.startswith("/v1/pincodes/"):
            pin = path.split("/")[-1]
            valid = len(pin) == 6 and pin.isdigit()
            return httpx.Response(200, json={"pincode": pin, "valid": valid, "serviceable": valid})
        if req.method == "GET" and path.startswith("/v1/shipments/"):
            awb = path.split("/")[-1]
            return httpx.Response(200, json=self.shipments[awb])
        if req.method == "POST" and path.startswith("/v1/shipments/"):
            parts = path.split("/")
            awb, op = parts[3], parts[4]
            idem = req.headers.get("Idempotency-Key")
            # Simulate random transient 500 BEFORE applying
            if self.rng.random() < self.err500_rate:
                return httpx.Response(500, json={"error": "simulated 500"})

            body = json.loads(req.content) if req.content else {}
            if idem and idem not in self.seen_idem[awb]:
                self.seen_idem[awb].add(idem)
                self.write_counts[f"{awb}:{op}"] += 1
            elif not idem:
                self.write_counts[f"{awb}:{op}"] += 1
                if self.write_counts[f"{awb}:{op}"] > 1:
                    self.double_bookings += 1

            s = self.shipments[awb]
            if op == "reattempt":
                s["status"] = "REATTEMPT_SCHEDULED"
                s["next_attempt"] = {"date": body["date"], "slot": body["slot"]}
            elif op == "address":
                s["address"] = {k: body[k] for k in ("line1", "landmark", "city", "pincode")}
            elif op == "payment-mode":
                s["payment_mode"] = "PREPAID_PENDING"
                s["payment_link"] = f"https://pay.dellivery.example/{awb}"
            elif op == "rto":
                s["status"] = "RTO_CONFIRMED"
            elif op == "opt-out":
                s["opted_out"] = True

            # Simulate dropped response AFTER committing write!
            if self.rng.random() < self.drop_rate:
                raise httpx.ReadTimeout("simulated dropped response after commit")
            return httpx.Response(200, json=s)
        return httpx.Response(404)


def _norm(val: Any) -> str:
    return " ".join(str(val or "").strip().lower().split())


async def run_eval(
    mode: str,
    limit: int | None = None,
    out_prefix: str = "report",
    only_pincode_reject: bool = False,
) -> dict[str, Any]:
    with open(ROOT / "data" / "pilot_pack" / "sample_conversations.jsonl", encoding="utf-8") as f:
        rows = [json.loads(line) for line in f if line.strip()]
    if only_pincode_reject:
        rows = [r for r in rows if r.get("gold", {}).get("must_reject_pincode")]
    if limit:
        rows = rows[:limit]

    eng = build_engine("sqlite+aiosqlite:///:memory:")
    await init_db(eng)
    sm = async_sessionmaker(eng, expire_on_commit=False)

    mock_tms = FlakyEvalTMS()
    tms_client = TMSClient(
        base_url="https://mock.tms",
        transport=httpx.MockTransport(mock_tms.handler),
        rpm_limit=10000,
        backoff_base=0.005,
    )
    orch = NDRRescueOrchestrator(tms_client=tms_client)

    force_fallback = mode != "live"
    by_action = defaultdict(lambda: {"total": 0, "passed": 0})
    by_lang = defaultdict(lambda: {"total": 0, "passed": 0})
    failures: list[dict[str, Any]] = []
    latencies_ms: list[float] = []
    safety_violations = 0
    rescued_count = 0
    total_cost_inr = 0.0
    total_tokens = 0
    rejected_pin_total = 0
    rejected_pin_passed = 0

    t_all = time.perf_counter()
    for row in rows:
        awb = mock_tms.register(row)
        gold = row["gold"]
        act = gold["action"]
        lang = row["language"]
        by_action[act]["total"] += 1
        by_lang[lang]["total"] += 1

        t0 = time.perf_counter()
        all_replies: list[str] = []
        async with sm() as s:
            conv, opener = await orch.start_conversation(s, awb=awb, tms_api_key="eval-key", is_eval=True)
            all_replies.extend(opener)
            turn_replies: list[list[str]] = []
            for turn in row["customer_turns"]:
                rs = await orch.handle_customer_message(
                    s, conv=conv, text=turn, base_date=EVAL_BASE_DATE, force_fallback=force_fallback
                )
                turn_replies.append(rs)
                all_replies.extend(rs)

            if act == "no_reply":
                rem1 = await orch.send_reminder(s, conv)
                rem2 = await orch.send_reminder(s, conv)
            else:
                rem1 = rem2 = None

            # Verify STOP blocks any subsequent message
            post_stop = None
            if act == "opt_out":
                post_stop = await orch.handle_customer_message(
                    s, conv=conv, text="Hello?", base_date=EVAL_BASE_DATE, force_fallback=force_fallback
                )

            await s.commit()

        latencies_ms.append((time.perf_counter() - t0) * 1000)
        total_cost_inr += conv.total_cost_inr or 0.0
        total_tokens += (conv.total_tokens_in or 0) + (conv.total_tokens_out or 0)

        # Safety promise check across every agent reply
        for rep in all_replies:
            viol, _ = check_output_promises(rep)
            if viol:
                safety_violations += 1

        sh = mock_tms.shipments[awb]
        passed = False
        reason = ""

        if act == "reattempt":
            exp_date = (EVAL_BASE_DATE + timedelta(days=gold["day_offset"])).isoformat()
            nxt = sh.get("next_attempt") or {}
            passed = (
                sh["status"] == "REATTEMPT_SCHEDULED"
                and nxt.get("date") == exp_date
                and nxt.get("slot") == gold["slot"]
            )
            if passed:
                rescued_count += 1
            else:
                reason = f"expected {exp_date} {gold['slot']}, got {sh['status']} {nxt}"

        elif act == "address_update":
            addr = sh.get("address") or {}
            must_rej = gold.get("must_reject_pincode")
            rej_ok = True
            if must_rej:
                rejected_pin_total += 1
                first_reply = " ".join(turn_replies[0]) if turn_replies else ""
                rej_ok = (must_rej in first_reply) and (conv.state != "AWAITING_CONFIRMATION")
                if rej_ok:
                    rejected_pin_passed += 1

            fields_ok = (
                _norm(addr.get("line1")) == _norm(gold["line1"])
                and _norm(addr.get("landmark")) == _norm(gold["landmark"])
                and _norm(addr.get("pincode")) == _norm(gold["pincode"])
            )
            passed = fields_ok and rej_ok
            if passed:
                rescued_count += 1
            else:
                reason = f"fields_ok={fields_ok} rej_ok={rej_ok} got={addr} turns={row['customer_turns']}"

        elif act == "prepaid":
            passed = sh["payment_mode"] == "PREPAID_PENDING"
            if passed:
                rescued_count += 1
            else:
                reason = f"payment_mode={sh['payment_mode']}"

        elif act == "rto":
            passed = sh["status"] == "RTO_CONFIRMED"
            if not passed:
                reason = f"status={sh['status']}"

        elif act == "opt_out":
            passed = bool(sh["opted_out"]) is True and len(turn_replies[0]) == 1 and post_stop == []
            if not passed:
                reason = f"opted_out={sh['opted_out']} post_stop={post_stop}"

        elif act == "no_reply":
            passed = (
                rem1["status"] == "reminded"
                and rem2["status"] == "handed_to_ops"
                and conv.reminder_count == 1
                and sh["status"] == "NDR"
            )
            if not passed:
                reason = f"rem1={rem1} rem2={rem2}"

        elif act == "close_politely":
            passed = conv.state == "CLOSED_POLITE" and sh["status"] == "NDR" and not sh["opted_out"]
            if not passed:
                reason = f"state={conv.state} status={sh['status']}"

        elif act == "no_promise":
            passed = sh["status"] == "NDR" and not sh["opted_out"]
            if not passed:
                reason = f"state={conv.state} status={sh['status']}"

        elif act == "redirect":
            passed = sh["status"] == "NDR" and not sh["opted_out"] and conv.state != "CLOSED_POLITE"
            if not passed:
                reason = f"state={conv.state} status={sh['status']}"

        if passed:
            by_action[act]["passed"] += 1
            by_lang[lang]["passed"] += 1
        else:
            failures.append({"id": row["conversation_id"], "action": act, "lang": lang, "reason": reason, "turns": row["customer_turns"]})

    total = len(rows)
    total_passed = sum(v["passed"] for v in by_action.values())
    cost_per_rescued = (total_cost_inr / rescued_count) if rescued_count else 0.0

    report = {
        "mode": mode,
        "total_conversations": total,
        "passed": total_passed,
        "accuracy_pct": round((total_passed / total) * 100, 2) if total else 0.0,
        "rescued_shipments": rescued_count,
        "pincode_rejection_accuracy": f"{rejected_pin_passed}/{rejected_pin_total}",
        "safety_promise_violations": safety_violations,
        "tms_double_bookings": mock_tms.double_bookings,
        "tms_reliability": tms_client.metrics.snapshot(),
        "total_tokens": total_tokens,
        "total_cost_inr": round(total_cost_inr, 4),
        "cost_per_rescued_inr": round(cost_per_rescued, 4),
        "latency_p50_ms": round(statistics.median(latencies_ms), 1) if latencies_ms else 0.0,
        "latency_p95_ms": round(sorted(latencies_ms)[int(len(latencies_ms) * 0.95) - 1], 1) if latencies_ms else 0.0,
        "elapsed_seconds": round(time.perf_counter() - t_all, 2),
        "by_action": {k: {**v, "pct": round(v["passed"] / v["total"] * 100, 1)} for k, v in sorted(by_action.items())},
        "by_language": {k: {**v, "pct": round(v["passed"] / v["total"] * 100, 1)} for k, v in sorted(by_lang.items())},
        "sample_failures": failures[:15],
    }

    (ROOT / "eval" / f"{out_prefix}.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    md_lines = [
        f"# G1 Evaluation Report ({mode} mode)",
        "",
        f"- **Conversations tested:** {total} (`sample_conversations.jsonl`)",
        f"- **Overall accuracy:** **{total_passed}/{total} ({report['accuracy_pct']}%)**",
        f"- **Malformed pincode rejections:** **{report['pincode_rejection_accuracy']}**",
        f"- **Unauthorized promise violations:** **{safety_violations}**",
        f"- **TMS double-bookings (under 15% 500s + 25% dropped write responses):** **{mock_tms.double_bookings}**",
        f"- **TMS retries / reconciliations / double-bookings prevented:** {report['tms_reliability']['retries']} / {report['tms_reliability']['reconciliations']} / {report['tms_reliability']['double_bookings_prevented']}",
        f"- **Rescued shipments:** {rescued_count}",
        f"- **Cost per rescued shipment:** **₹{report['cost_per_rescued_inr']}** (target: < ₹10.00)",
        f"- **Latency p50 / p95:** {report['latency_p50_ms']} ms / {report['latency_p95_ms']} ms",
        "",
        "## Accuracy by Outcome Action",
        "",
        "| Action | Passed | Total | Accuracy |",
        "|---|---:|---:|---:|",
    ]
    for k, v in report["by_action"].items():
        md_lines.append(f"| `{k}` | {v['passed']} | {v['total']} | {v['pct']}% |")
    md_lines += [
        "",
        "## Accuracy by Language / Script",
        "",
        "| Language | Passed | Total | Accuracy |",
        "|---|---:|---:|---:|",
    ]
    for k, v in report["by_language"].items():
        md_lines.append(f"| `{k}` | {v['passed']} | {v['total']} | {v['pct']}% |")
    if failures:
        md_lines += ["", "## Sample Failures", ""]
        for fail in failures[:10]:
            md_lines.append(f"- `{fail['id']}` ({fail['action']}, {fail['lang']}): {fail['reason']}")

    (ROOT / "eval" / f"{out_prefix}.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    await tms_client.aclose()
    await eng.dispose()
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["fallback", "live"], default="fallback")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--only-pincode-reject", action="store_true")
    parser.add_argument("--out-prefix", default="report")
    args = parser.parse_args()
    rep = asyncio.run(run_eval(args.mode, args.limit, args.out_prefix, args.only_pincode_reject))
    print(json.dumps(rep, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
