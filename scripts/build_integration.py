"""Build a source distribution containing only the headless runtime and its handoff."""
import argparse
import json
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.integration import VERSION, integration_router, integration_schema


def build(output):
    output.parent.mkdir(parents=True, exist_ok=True)
    paths = [ROOT / "Dockerfile", ROOT / ".dockerignore", ROOT / "backend" / "m2.sql",
             ROOT / "backend" / "requirements.txt"]
    paths.extend(ROOT / name for name in ("LICENSE", "NOTICE", "THIRD_PARTY_NOTICES.md") if (ROOT / name).is_file())
    paths.extend((ROOT / "backend").glob("*.py"))
    for directory in ("skills/game-ui-to-ugui", "integration"):
        paths.extend(path for path in (ROOT / directory).rglob("*")
                     if path.is_file() and path.suffix.lower() in {".md", ".json", ".py", ".ps1", ".otf", ".txt",
                                                                  ".cs", ".asmdef", ".png", ".yaml", ".yml", ".env"}
                     and (path.suffix != ".env" or path.name == "config.example.env")
                     and "__pycache__" not in path.parts)
    routes = integration_router(None, lambda: None).routes
    with ZipFile(output, "w", ZIP_DEFLATED) as zip_file:
        for path in sorted(paths):
            zip_file.write(path, path.relative_to(ROOT).as_posix())
        zip_file.writestr("contracts/openapi.json",
                          json.dumps(integration_schema(routes), ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / f"gameui-integration-{VERSION}.zip")
    args = parser.parse_args()
    build(args.output)
    print(args.output.resolve())


if __name__ == "__main__":
    main()
