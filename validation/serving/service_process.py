"""Lifecycle helper for a generated serving process."""

from __future__ import annotations

import shlex
import subprocess
import time
from pathlib import Path

from .http_checks import request


class ServiceProcess:
    def __init__(
        self,
        command: list[str],
        *,
        cwd: Path,
        log_path: Path,
        host: str,
        port: int,
        env_script: Path | None = None,
    ) -> None:
        self.command = command
        self.cwd = cwd
        self.log_path = log_path
        self.host = host
        self.port = port
        self.env_script = env_script
        self.process: subprocess.Popen[bytes] | None = None
        self._log_handle = None

    def _argv(self) -> list[str]:
        if self.env_script is None:
            return self.command
        shell_command = (
            f"source {shlex.quote(str(self.env_script))} && "
            f"exec {shlex.join(self.command)}"
        )
        return ["bash", "-c", shell_command]

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def start(self) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._log_handle = self.log_path.open("wb")
        self.process = subprocess.Popen(
            self._argv(),
            cwd=self.cwd,
            stdout=self._log_handle,
            stderr=subprocess.STDOUT,
        )

    def wait_ready(self, health_path: str, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.process is not None and self.process.poll() is not None:
                return False
            response = request(self.base_url, health_path, timeout=2)
            if response.status == 200:
                return True
            time.sleep(0.5)
        return False

    def stop(self, timeout: float) -> int | None:
        if self.process is None:
            if self._log_handle is not None:
                self._log_handle.close()
                self._log_handle = None
            return None
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=timeout)
        return_code = self.process.returncode
        if self._log_handle is not None:
            self._log_handle.close()
            self._log_handle = None
        return return_code
