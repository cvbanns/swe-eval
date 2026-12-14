from contextlib import contextmanager
from pathlib import Path
import subprocess
import uuid


@contextmanager
def isolated_worker(candidate, image):
    name = "task-a-" + uuid.uuid4().hex
    worker = Path(__file__).resolve().with_name("worker.py")
    args = ["docker", "run", "--detach", "--name", name, "--network=none", "--read-only",
            "--user=65534:65534", "--cap-drop=ALL", "--security-opt=no-new-privileges",
            "--pids-limit=64", "--memory=256m", "--cpus=1",
            "--tmpfs=/state:rw,nosuid,nodev,noexec,size=32m,mode=1777",
            "--mount", f"type=bind,source={candidate},target=/candidate,readonly",
            "--mount", f"type=bind,source={worker},target=/worker.py,readonly",
            image, "sleep", "300"]
    try:
        subprocess.run(args, check=True, stdout=subprocess.DEVNULL, timeout=90)
        boundary = ("import os; from pathlib import Path; "
                    "assert os.getuid()==65534; "
                    "assert [n for n in os.listdir('/sys/class/net') if Path('/sys/class/net', n).is_dir()]==['lo']; "
                    "assert not any(k in os.environ for k in ('OPENAI_API_KEY','CODEX_API_KEY','GH_TOKEN','GITHUB_TOKEN')); "
                    "assert not Path('/candidate/.git').exists(); "
                    "assert not os.access('/candidate',os.W_OK); "
                    "assert os.access('/state',os.W_OK)")
        subprocess.run(["docker", "exec", name, "python", "-Ic", boundary], check=True, timeout=15)
        yield ["docker", "exec", name, "python", "-IB", "/worker.py", "/candidate", "/state/db"]
    finally:
        subprocess.run(["docker", "rm", "-f", name], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=20)
