"""
Utility functions for minic
"""

import os
import logging
import subprocess
from pathlib import Path

def setup_logging():
    """Configure logging for the application"""
    handlers = [logging.StreamHandler()]

    # Try to add file handler if we have permissions
    try:
        handlers.append(logging.FileHandler('/var/log/minic.log'))
    except PermissionError:
        # Will use console logging only
        pass

    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=handlers
    )

def check_root():
    """Check if running as root"""
    return os.geteuid() == 0

def run_command(cmd, check=True, capture_output=False, **kwargs):
    """
    Run a shell command using subprocess

    Args:
        cmd: Command as list or string
        check: Raise exception on non-zero exit
        capture_output: Return stdout/stderr
        **kwargs: Additional subprocess arguments

    Returns:
        CompletedProcess instance
    """
    logger = logging.getLogger(__name__)

    if isinstance(cmd, str):
        cmd = cmd.split()

    logger.debug(f"Running command: {' '.join(cmd)}")

    try:
        result = subprocess.run(
            cmd,
            check=check,
            capture_output=capture_output,
            text=True,
            **kwargs
        )
        return result
    except subprocess.CalledProcessError as e:
        logger.error(f"Command failed: {' '.join(cmd)}")
        logger.error(f"Exit code: {e.returncode}")
        if capture_output:
            logger.error(f"Stdout: {e.stdout}")
            logger.error(f"Stderr: {e.stderr}")
        raise

def ensure_dir(path):
    """Ensure directory exists"""
    Path(path).mkdir(parents=True, exist_ok=True)

def check_cgroups_v2():
    """Check if cgroups v2 is available and mounted"""
    cgroup_path = Path("/sys/fs/cgroup")

    if not cgroup_path.exists():
        raise RuntimeError("cgroups filesystem not found")

    # Check if it's cgroups v2 (has cgroup.controllers file)
    if not (cgroup_path / "cgroup.controllers").exists():
        raise RuntimeError("cgroups v2 not available. Please enable cgroups v2.")

    return True

def get_process_exists(pid):
    """Check if a process exists"""
    try:
        os.kill(pid, 0)
        return True
    except (OSError, ProcessLookupError):
        return False
