"""Open a new SVM session on the regular OpenCode service."""
from pathlib import Path
import json
import os
import re
import shutil
import subprocess
import sys

def main():
    root = Path(__file__).resolve().parents[4]
    if not (root / ".opencode/plugins/splitvideo-control/index.ts").is_file():
        raise SystemExit("Missing SplitVideoMaker project plugin")
    cli = shutil.which("opencode.exe")
    if not cli:
        cli = str(Path(os.environ["APPDATA"]) / "npm/node_modules/@opencode/cli/bin/opencode.exe")
    body = dict(title="SVM", location=dict(directory=str(root)),
                model=dict(providerID="svm", id="scheduler"))
    response = subprocess.check_output([cli, "api", "POST", "/api/session", "--data", json.dumps(body)],
                                       cwd=root, encoding="utf8", timeout=45)
    session = json.loads(response)["data"]
    sid = session["id"]
    if not re.fullmatch("ses_[A-Za-z0-9]+", sid) or session["model"]["providerID"] != "svm" or session["model"]["id"] != "scheduler":
        raise SystemExit("OpenCode could not select svm/scheduler")
    if "--check" in sys.argv:
        print(sid, "svm/scheduler", session["location"]["directory"])
        return
    sys.exit(subprocess.call([cli, str(root), "--session", sid], cwd=root))

if __name__ == "__main__":
    main()
