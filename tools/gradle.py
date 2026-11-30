import os
import re
import shutil
import signal
import subprocess
from pathlib import Path

_TASK_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_-]*(?::[A-Za-z0-9_][A-Za-z0-9_-]*)*")
_OUTPUT_LIMIT = 12000


def validate_task(task):
    if not isinstance(task, str):
        raise ValueError("task must be a string")
    checked = task[1:] if task.startswith(":") else task
    if not checked or not _TASK_RE.fullmatch(checked):
        raise ValueError("task must be one Gradle task name without flags or shell syntax")
    return task


def gradle_executable(project_dir, runner):
    if runner == "wrapper":
        names = ("gradlew.bat", "gradlew") if os.name == "nt" else ("gradlew", "gradlew.bat")
        for name in names:
            candidate = Path(project_dir) / name
            if candidate.is_file():
                return [str(candidate)]
        raise ValueError("Gradle wrapper not found in project_dir")
    if runner == "system":
        executable = shutil.which("gradle")
        if not executable:
            raise ValueError("system Gradle is not installed or not on PATH")
        return [executable]
    raise ValueError('runner must be "wrapper" or "system"')


def _clip(text):
    if len(text) <= _OUTPUT_LIMIT:
        return text, False
    return text[-_OUTPUT_LIMIT:], True


def _result(task, runner, exit_code, stdout, stderr, timed_out=False, error=None):
    stdout, stdout_truncated = _clip(stdout or "")
    stderr, stderr_truncated = _clip(stderr or "")
    result = {
        "ok": exit_code == 0 and not timed_out,
        "task": task,
        "runner": runner,
        "exit_code": exit_code,
        "stdout": stdout,
        "stderr": stderr,
        "output_truncated": stdout_truncated or stderr_truncated,
        "timed_out": timed_out,
    }
    if error:
        result["error"] = error
    return result


def _kill_tree(process):
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def run_gradle(project_dir, task, runner="wrapper", timeout=900, extra_args=()):
    task = validate_task(task)
    executable = gradle_executable(project_dir, runner)
    argv = executable + ["--no-daemon", "--console=plain", *extra_args, task]
    process = subprocess.Popen(
        argv,
        cwd=str(project_dir),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        shell=False,
        start_new_session=os.name != "nt",
    )
    try:
        stdout, stderr = process.communicate(timeout=timeout)
        return _result(task, runner, process.returncode, stdout, stderr)
    except subprocess.TimeoutExpired:
        _kill_tree(process)
        stdout, stderr = process.communicate()
        return _result(task, runner, None, stdout, stderr, timed_out=True, error=f"Gradle task timed out after {timeout} seconds")


def parse_tasks(output):
    tasks = []
    for line in output.splitlines():
        match = re.match(r"^([A-Za-z0-9_][A-Za-z0-9_-]*)(?::[A-Za-z0-9_][A-Za-z0-9_-]*)? - ", line)
        if match:
            tasks.append(match.group(0).split(" - ", 1)[0])
    return tasks
