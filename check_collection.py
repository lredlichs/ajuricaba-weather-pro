"""Fail the GitHub job when collection data is incomplete or delayed."""
from pathlib import Path
import os
import sys
import pandas as pd
from collect import read_json
from weather_health import collection_issues

DATA = Path("data")


def main():
    now = pd.Timestamp.now(tz="UTC")
    issues = collection_issues(read_json(DATA/"diagnostics.json"),
                               read_json(DATA/"rain_accuracy.json"),
                               read_json(DATA/"sky_diagnostics.json"), now)
    summary = "## Monitoramento meteorológico\n" + (
        "\n".join("- ⚠️ "+x for x in issues) if issues else "Todas as fontes verificadas na última coleta.")
    print(summary)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"],"a",encoding="utf-8") as f:
            f.write(summary+"\n")
    if issues:
        for issue in issues:
            print("::error::"+issue)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
