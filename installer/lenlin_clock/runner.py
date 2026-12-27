"""Every external command goes through a Runner, so tests can use a pretend clock."""
from __future__ import annotations

import os
import signal
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Result:
    code: int
    out: str


class CommandFailed(Exception):
    def __init__(self, args, result: Result):
        self.args_ = [str(a) for a in args]
        self.result = result
        super().__init__(f"command failed ({result.code}): {' '.join(self.args_)}\n{result.out.strip()}")


def hidden(args, hide) -> list:
    """The arguments as they may be written down: each secret in `hide` is ***."""
    shown = [str(a) for a in args]
    for secret in filter(None, hide):
        shown = [a.replace(secret, "***") for a in shown]
    return shown


class RealRunner:
    """Runs a command and writes it, its exit code and output to the run log (redacted).
    log_output=False keeps the output out of it, `hide` the secrets in the arguments."""

    def __init__(self, logger=None):
        self.logger = logger

    def run(self, args, *, check=True, timeout=60, env=None, log_output=True, hide=(), save=None, feed=None) -> Result:
        """save: a file for the output, which is not text then. feed: a file for the command to read."""
        if save or feed:
            with open(save or os.devnull, "wb") as out, open(feed or os.devnull, "rb") as into:
                return self._run(args, check, timeout, env, log_output, hide, into, out if save else None)
        return self._run(args, check, timeout, env, log_output, hide, subprocess.DEVNULL, None)

    def _run(self, args, check, timeout, env, log_output, hide, into, save) -> Result:
        argv = [str(a) for a in args]
        shown = hidden(argv, hide)
        if self.logger:
            self.logger.info("$ %s", " ".join(shown))
        # A process group of its own: Ctrl-C in the terminal reaches only this tool, which asks
        # first, and never a fastboot in the middle of a write.
        extra = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if sys.platform.startswith("win")
                 else {"start_new_session": True})
        p = subprocess.Popen(argv, stdout=save or subprocess.PIPE, stderr=subprocess.PIPE if save else subprocess.STDOUT,
                             stdin=into, env=env, **extra)
        try:
            out, said = p.communicate(timeout=timeout)
            out = said if save else out
        except BaseException as e:
            stop(p)
            if self.logger:
                self.logger.info("stopped: %s", type(e).__name__)
            if isinstance(e, subprocess.TimeoutExpired):
                raise subprocess.TimeoutExpired(shown, timeout) from None
            raise
        result = Result(p.returncode, hidden([out.decode("utf-8", "replace")], hide)[0])
        if self.logger:
            self.logger.info("exit %d\n%s", result.code,
                             result.out.strip()[-4000:] if log_output else "(output not logged)")
        if check and result.code != 0:
            raise CommandFailed(shown, result if log_output else Result(result.code, "(output not logged)"))
        return result


    def spawn(self, args, *, out_file, cwd=None, env=None):
        """Start a long command, its output going to out_file. finished() puts that in the run log."""
        argv = [str(a) for a in args]
        if self.logger:
            self.logger.info("$ %s", " ".join(argv))
        extra = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if sys.platform.startswith("win")
                 else {"start_new_session": True})
        f = open(out_file, "wb")
        p = subprocess.Popen(argv, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, cwd=cwd, env=env, **extra)
        p.out_file = f
        return p

    def finished(self, proc) -> str:
        proc.out_file.close()
        text = Path(proc.out_file.name).read_bytes().decode("utf-8", "replace")
        if self.logger:
            # A progress bar is one long line, drawn over itself.
            lines = [line.rsplit("\r", 1)[-1] for line in text.splitlines()]
            self.logger.info("exit %s\n%s", proc.returncode, "\n".join(lines)[-30000:])
        return text


def stop(proc) -> None:
    """Stop a command and everything it started: uv's child goes on when only uv is stopped."""
    if not isinstance(proc, subprocess.Popen):      # a test's stand-in: its number may be another program's
        proc.kill()
        return
    try:
        if proc.poll() is None:
            if sys.platform.startswith("win"):
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=30)
            else:
                os.killpg(proc.pid, signal.SIGKILL)
        proc.communicate(timeout=10)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass


def platform_id() -> str:
    if sys.platform.startswith("win"):
        return "windows"
    return "darwin" if sys.platform == "darwin" else "linux"


def platform_arch() -> str:
    """Such as linux-x86_64, darwin-arm64, windows-x86_64 (Windows on ARM runs x86_64 programs)."""
    import platform
    if platform_id() == "windows":
        return "windows-x86_64"
    m = platform.machine().lower()
    arch = {"amd64": "x86_64", "x64": "x86_64", "arm64": "aarch64"}.get(m, m)
    if platform_id() == "darwin" and arch == "aarch64":
        arch = "arm64"
    return f"{platform_id()}-{arch}"


@dataclass
class Tools:
    adb: Path
    fastboot: Path

    @classmethod
    def locate(cls, cache: Path) -> "Tools":
        """Google's platform-tools, as downloads.fetch('platform-tools-<os>') unpacks them."""
        d = Path(cache) / f"platform-tools-{platform_id()}" / "platform-tools"
        exe = ".exe" if platform_id() == "windows" else ""
        return cls(adb=d / f"adb{exe}", fastboot=d / f"fastboot{exe}")
