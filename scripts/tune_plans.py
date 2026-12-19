"""對已經排好的行程做程式微調，並更新手帳、地圖首頁和規劃行程頁，不花訂閱額度

執行方式（在專案根目錄）：
    python3 scripts/tune_plans.py                        # 全部的行程
    python3 scripts/tune_plans.py 2027-02-18-porto       # 只改這幾份

使用者決定過或手動改過的行程不動
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from make_journal import JOURNAL_DIR, journal_of, rebuild_atlas, sync_journal  # noqa: E402
from planner.plan_page import load_plan, tune_plan, write_plan_page  # noqa: E402


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("ids", nargs="*", help="行程的 id，不給就是全部")
    args = parser.parse_args()

    changed = 0
    for plan_id in args.ids or sorted(p.stem for p in (JOURNAL_DIR / "plans").glob("*.json")):
        if load_plan(JOURNAL_DIR, plan_id) is None:
            print(f"{plan_id}：找不到這份行程")
            continue
        journal = journal_of(plan_id)  # look it up before the stops change
        record, reason = tune_plan(JOURNAL_DIR, plan_id)
        if record is None:
            print(f"{plan_id}：{reason}")
            continue
        sync_journal(plan_id, journal)
        changed += 1
        print(f"{plan_id}：{'、'.join(record['tuned'])}")
    rebuild_atlas()
    write_plan_page(JOURNAL_DIR)
    print(f"改了 {changed} 份")


if __name__ == "__main__":
    main()
