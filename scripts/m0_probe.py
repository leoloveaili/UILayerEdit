"""Run an explicitly budgeted M0 case through the same W01 workflow."""
import argparse
import json
from pathlib import Path
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.contract import IMAGE_LIMIT, normalized_image
from backend.providers import ArkProvider
from backend.workflow import Workflow, Conflict


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--budget-fen", type=int, required=True)
    parser.add_argument("--notes", default="")
    parser.add_argument("--produce", action="store_true", help="Generate and review the scoped plan")
    arguments = parser.parse_args()
    provider = ArkProvider.from_env()
    if not provider:
        parser.exit(2, "真实模型未配置，本次未发出模型请求。\n")
    if arguments.image.stat().st_size > IMAGE_LIMIT:
        parser.error("输入超过 16 MB")
    if not provider.analysis_cost <= arguments.budget_fen <= 100_000:
        parser.error("预算必须覆盖分析授权且不超过 100000 分")
    image, shape = normalized_image(arguments.image.read_bytes())
    workflow = Workflow(arguments.output, provider)
    project = workflow.create_project("M0 真实模型实测")
    started = perf_counter()
    key = workflow.create(project["id"], arguments.image.stem, arguments.notes, "professional",
                          arguments.budget_fen, image, shape)
    workflow.analyze(key)
    state = workflow.get(key)
    if arguments.produce and state["status"] == "awaiting_confirmation":
        try:
            required = state["reserved"] + state["planned"] * (provider.image_cost + provider.review_cost)
            if required > arguments.budget_fen:
                raise Conflict("实测任务的显式预算不足以生产当前计划。")
            workflow.approve(key)
            workflow.produce(key)
        except Conflict as error:
            print(str(error), file=sys.stderr)
    state = workflow.get(key)
    print(json.dumps({"run": key, "state": state["status"], "elapsedSeconds": round(perf_counter()-started, 2),
                      "planned": state["planned"], "completed": state["completed"], "reservedFen": state["reserved"],
                      "providerUsage": [row.get("usage") for row in state["attempts"] if row.get("usage")],
                      "record": str(workflow.directory(key) / "state.json")}, ensure_ascii=False, indent=2))
    return 0 if state["status"] == ("completed" if arguments.produce else "awaiting_confirmation") else 1


if __name__ == "__main__":
    raise SystemExit(main())
