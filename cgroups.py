"""
Cgroups v2 management for resource control

Uses the cgroups v2 unified hierarchy for CPU, memory, and PIDs control.
On Ubuntu 22.04+, cgroups v2 is at /sys/fs/cgroup directly.
On hybrid systems, v2 is at /sys/fs/cgroup/unified.
"""

import os
import logging
import signal
import time
from pathlib import Path
from typing import Tuple

from utils import ensure_dir


class CgroupManager:
    """Manages cgroups v2 for container resource control"""

    def __init__(self, container_name: str):
        self.container_name = container_name
        self.logger = logging.getLogger(__name__)
        self.base_path = self._detect_cgroup_v2_path()
        self.cgroup_path = self.base_path / "minic" / container_name

    def _detect_cgroup_v2_path(self) -> Path:
        """
        Detect the cgroups v2 mount point.

        On modern systems (Ubuntu 22.04+, Fedora 31+), cgroups v2 is at /sys/fs/cgroup
        On hybrid systems, v2 may be at /sys/fs/cgroup/unified

        Returns:
            Path to cgroups v2 base

        Raises:
            RuntimeError: If cgroups v2 is not available
        """
        # Check for cgroups v2 at standard location (modern unified hierarchy)
        cgroup_v2_base = Path("/sys/fs/cgroup")
        if (cgroup_v2_base / "cgroup.controllers").exists():
            self.logger.debug("Detected cgroups v2 at /sys/fs/cgroup")
            return cgroup_v2_base

        # Check for cgroups v2 at unified location (hybrid mode)
        cgroup_v2_unified = Path("/sys/fs/cgroup/unified")
        if cgroup_v2_unified.exists() and (cgroup_v2_unified / "cgroup.controllers").exists():
            self.logger.debug("Detected cgroups v2 at /sys/fs/cgroup/unified (hybrid)")
            return cgroup_v2_unified

        raise RuntimeError(
            "cgroups v2 not available. "
            "Please ensure your system has cgroups v2 enabled. "
            "Check /sys/fs/cgroup/cgroup.controllers or /sys/fs/cgroup/unified/cgroup.controllers"
        )

    def create(self, memory_limit_mb: int = 512, cpu_limit_percent: int = 50) -> str:
        """
        Create and configure cgroup for the container.

        Args:
            memory_limit_mb: Memory limit in megabytes
            cpu_limit_percent: CPU limit as percentage (0-100)

        Returns:
            Path to the created cgroup
        """
        self.logger.info(f"Creating cgroup v2: {self.cgroup_path}")

        # First, ensure controllers are enabled at parent level
        minic_base = self.base_path / "minic"

        # Enable controllers at root level (if possible)
        self._enable_controllers_at_path(self.base_path)

        # Create minic base directory
        ensure_dir(minic_base)

        # Enable controllers at minic level for child cgroups
        self._enable_controllers_at_path(minic_base)

        # Create container-specific cgroup
        ensure_dir(self.cgroup_path)

        # Configure memory limit
        self._set_memory_limit(memory_limit_mb)

        # Configure CPU limit
        self._set_cpu_limit(cpu_limit_percent)

        # Set PIDs limit to prevent fork bombs
        self._set_pids_limit(1024)

        self.logger.info(f"Cgroup v2 configured: {self.cgroup_path}")
        return str(self.cgroup_path)

    def _enable_controllers_at_path(self, path: Path):
        """Enable necessary controllers at a cgroup path"""
        subtree_control = path / "cgroup.subtree_control"

        if not subtree_control.exists():
            return

        try:
            # Read available controllers
            controllers_file = path / "cgroup.controllers"
            if controllers_file.exists():
                with open(controllers_file, "r") as f:
                    available = set(f.read().strip().split())
            else:
                available = {"cpu", "memory", "pids", "io"}

            # Read currently enabled controllers
            with open(subtree_control, "r") as f:
                enabled = set(f.read().strip().split())

            # Enable controllers that are available but not enabled
            needed = {"cpu", "memory", "pids"} & available
            to_enable = needed - enabled

            if to_enable:
                enable_str = " ".join(f"+{c}" for c in to_enable)
                with open(subtree_control, "w") as f:
                    f.write(enable_str)
                self.logger.debug(f"Enabled controllers at {path}: {to_enable}")

        except PermissionError:
            self.logger.warning(f"Cannot enable controllers at {path} - may need systemd delegation")
        except Exception as e:
            self.logger.debug(f"Controller enablement at {path}: {e}")

    def _set_memory_limit(self, limit_mb: int):
        """
        Set memory limit using memory.max

        Args:
            limit_mb: Memory limit in megabytes
        """
        limit_bytes = limit_mb * 1024 * 1024
        memory_file = self.cgroup_path / "memory.max"

        try:
            with open(memory_file, "w") as f:
                f.write(str(limit_bytes))
            self.logger.debug(f"Memory limit set to {limit_mb}MB ({limit_bytes} bytes)")
        except FileNotFoundError:
            self.logger.warning("memory controller not available - skipping memory limit")
        except Exception as e:
            self.logger.error(f"Failed to set memory limit: {e}")
            raise

    def _set_cpu_limit(self, limit_percent: int):
        """
        Set CPU limit using cpu.max (quota period format)

        cpu.max format: "$MAX $PERIOD"
        - MAX: maximum time in microseconds the cgroup can use per period
        - PERIOD: the period length in microseconds (default 100000 = 100ms)

        Example: "50000 100000" means 50% CPU (50ms out of 100ms)

        Args:
            limit_percent: CPU limit as percentage (0-100)
        """
        period = 100000  # 100ms in microseconds
        quota = int((limit_percent / 100) * period)

        cpu_max = self.cgroup_path / "cpu.max"
        try:
            with open(cpu_max, "w") as f:
                f.write(f"{quota} {period}")
            self.logger.debug(f"CPU limit set to {limit_percent}% ({quota}/{period} usec)")
        except FileNotFoundError:
            self.logger.warning("cpu controller not available - skipping CPU limit")
        except Exception as e:
            self.logger.error(f"Failed to set CPU limit: {e}")
            raise

        # Optionally set cpu.weight for relative priority
        try:
            cpu_weight = self.cgroup_path / "cpu.weight"
            if cpu_weight.exists():
                # cpu.weight ranges from 1-10000, default is 100
                weight = max(1, min(10000, int(limit_percent * 100)))
                with open(cpu_weight, "w") as f:
                    f.write(str(weight))
                self.logger.debug(f"CPU weight set to {weight}")
        except Exception as e:
            self.logger.debug(f"Could not set CPU weight: {e}")

    def _set_pids_limit(self, max_pids: int):
        """
        Set maximum number of PIDs using pids.max

        Args:
            max_pids: Maximum number of processes
        """
        pids_file = self.cgroup_path / "pids.max"
        try:
            with open(pids_file, "w") as f:
                f.write(str(max_pids))
            self.logger.debug(f"PIDs limit set to {max_pids}")
        except FileNotFoundError:
            self.logger.debug("pids controller not available")
        except Exception as e:
            self.logger.debug(f"Could not set PIDs limit: {e}")

    def add_process(self, pid: int):
        """
        Add a process to the cgroup by writing to cgroup.procs

        Args:
            pid: Process ID to add
        """
        procs_file = self.cgroup_path / "cgroup.procs"

        try:
            with open(procs_file, "w") as f:
                f.write(str(pid))
            self.logger.debug(f"Added PID {pid} to {procs_file}")
        except Exception as e:
            self.logger.warning(f"Failed to add process to cgroup: {e}")

        self.logger.info(f"Process {pid} added to cgroup {self.container_name}")

    def get_stats(self) -> dict:
        """
        Get current resource usage statistics from cgroup v2 files

        Returns:
            Dictionary with memory_usage_bytes, memory_limit_bytes,
            cpu_usage_usec, and pids_current
        """
        stats = {
            "memory_usage_bytes": 0,
            "memory_limit_bytes": 0,
            "cpu_usage_usec": 0,
            "pids_current": 0
        }

        # Memory stats from memory.current and memory.max
        try:
            memory_current = self.cgroup_path / "memory.current"
            if memory_current.exists():
                with open(memory_current, "r") as f:
                    stats["memory_usage_bytes"] = int(f.read().strip())

            memory_max = self.cgroup_path / "memory.max"
            if memory_max.exists():
                with open(memory_max, "r") as f:
                    val = f.read().strip()
                    stats["memory_limit_bytes"] = int(val) if val != "max" else 0
        except Exception as e:
            self.logger.debug(f"Error reading memory stats: {e}")

        # CPU stats from cpu.stat (usage_usec field)
        try:
            cpu_stat = self.cgroup_path / "cpu.stat"
            if cpu_stat.exists():
                with open(cpu_stat, "r") as f:
                    for line in f:
                        if line.startswith("usage_usec"):
                            stats["cpu_usage_usec"] = int(line.split()[1])
                            break
        except Exception as e:
            self.logger.debug(f"Error reading CPU stats: {e}")

        # PIDs stats from pids.current
        try:
            pids_current = self.cgroup_path / "pids.current"
            if pids_current.exists():
                with open(pids_current, "r") as f:
                    stats["pids_current"] = int(f.read().strip())
        except Exception as e:
            self.logger.debug(f"Error reading PIDs stats: {e}")

        return stats

    def destroy(self):
        """Remove the cgroup directory after killing all processes"""
        if not self.cgroup_path.exists():
            self.logger.debug(f"Cgroup {self.cgroup_path} does not exist")
            return

        try:
            # Kill any remaining processes first
            cgroup_procs = self.cgroup_path / "cgroup.procs"
            if cgroup_procs.exists():
                with open(cgroup_procs, "r") as f:
                    pids = f.read().strip().split('\n')
                    for pid in pids:
                        if pid:
                            try:
                                os.kill(int(pid), signal.SIGKILL)
                                self.logger.debug(f"Killed PID {pid}")
                            except (ProcessLookupError, ValueError):
                                pass

            # Wait briefly for processes to die
            time.sleep(0.2)

            # Remove the cgroup directory
            self.cgroup_path.rmdir()
            self.logger.debug(f"Removed cgroup: {self.cgroup_path}")

        except OSError as e:
            if "Device or resource busy" in str(e):
                self.logger.warning(f"Cgroup {self.cgroup_path} still has processes, waiting...")
                time.sleep(1)
                try:
                    self.cgroup_path.rmdir()
                except Exception:
                    self.logger.warning(f"Could not remove cgroup after retry: {self.cgroup_path}")
            else:
                self.logger.warning(f"Failed to destroy cgroup {self.cgroup_path}: {e}")
        except Exception as e:
            self.logger.warning(f"Failed to destroy cgroup {self.cgroup_path}: {e}")

        self.logger.info(f"Cgroup destroyed for container: {self.container_name}")

    def get_path(self) -> str:
        """Get the cgroup path"""
        return str(self.cgroup_path)
