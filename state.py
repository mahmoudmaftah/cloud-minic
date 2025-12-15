"""
State management for containers using JSON metadata

Handles container runtime state persistence and querying.
"""

import json
import logging
import os
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional, Any

from utils import ensure_dir, get_process_exists

RUNTIME_DIR = Path("/var/run/minic/containers")


class StateManager:
    """Manages container runtime state using JSON files"""

    def __init__(self):
        self.logger = logging.getLogger(__name__)
        ensure_dir(RUNTIME_DIR)

    def save_container(self, container_data: Dict[str, Any]):
        """
        Save container metadata to JSON file.

        Args:
            container_data: Dictionary with container metadata
        """
        name = container_data["container_name"]
        state_file = RUNTIME_DIR / f"{name}.json"

        self.logger.info(f"Saving container state: {name}")

        # Add timestamp
        container_data["last_updated"] = datetime.now().isoformat()

        with open(state_file, "w") as f:
            json.dump(container_data, f, indent=2)

        self.logger.debug(f"State saved to {state_file}")

    def load_container(self, name: str) -> Dict[str, Any]:
        """
        Load container metadata from JSON file.

        Args:
            name: Container name

        Returns:
            Dictionary with container metadata

        Raises:
            FileNotFoundError: If container doesn't exist
        """
        state_file = RUNTIME_DIR / f"{name}.json"

        if not state_file.exists():
            raise FileNotFoundError(f"Container '{name}' not found")

        with open(state_file, "r") as f:
            return json.load(f)

    def update_container(self, name: str, updates: Dict[str, Any]):
        """
        Update specific fields of container state.

        Args:
            name: Container name
            updates: Dictionary of fields to update
        """
        data = self.load_container(name)
        data.update(updates)
        self.save_container(data)

    def delete_container(self, name: str):
        """
        Delete container metadata.

        Args:
            name: Container name
        """
        state_file = RUNTIME_DIR / f"{name}.json"

        if state_file.exists():
            state_file.unlink()
            self.logger.info(f"Deleted container state: {name}")

    def list_containers(self) -> List[Dict[str, Any]]:
        """
        List all containers with their current stats.

        Returns:
            List of container metadata dictionaries with live stats
        """
        containers = []

        for state_file in RUNTIME_DIR.glob("*.json"):
            try:
                with open(state_file, "r") as f:
                    data = json.load(f)

                # Enrich with live data
                data = self._enrich_container_data(data)
                containers.append(data)

            except json.JSONDecodeError as e:
                self.logger.warning(f"Invalid JSON in {state_file}: {e}")
            except Exception as e:
                self.logger.warning(f"Error loading container state {state_file}: {e}")

        # Sort by creation time (newest first)
        containers.sort(
            key=lambda x: x.get("creation_time", ""),
            reverse=True
        )

        return containers

    def _enrich_container_data(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Enrich container data with live stats.

        Args:
            data: Base container data

        Returns:
            Enriched data with live process and cgroup stats
        """
        pid = data.get("pid")
        name = data.get("container_name", "unknown")
        stored_status = data.get("status", "unknown")

        # Check if process is still running - but respect paused/stopped states
        if pid and get_process_exists(pid):
            # Process exists - could be running or paused
            if stored_status == "paused":
                data["status"] = "paused"
            else:
                data["status"] = "running"
        else:
            # Process not running
            if stored_status in ["stopped", "paused"]:
                data["status"] = "stopped"
            else:
                data["status"] = "stopped"

        # Get cgroup stats
        cgroup_path = data.get("cgroup_path")
        if cgroup_path and Path(cgroup_path).exists():
            data["memory_usage"] = self._get_memory_usage(cgroup_path)
            data["cpu_usage"] = self._get_cpu_usage(cgroup_path)
            data["cpu_usage_usec"] = self._get_cpu_usage_usec(cgroup_path)
            data["pids_count"] = self._get_pids_count(cgroup_path)
            data["memory_max"] = self._get_memory_max(cgroup_path)
            data["memory_percent"] = self._get_memory_percent(cgroup_path)
            data["oom_kill_count"] = self._get_oom_kill_count(cgroup_path)
            data["cpu_percent"] = self._calculate_cpu_percent(data)
        else:
            data["memory_usage"] = "N/A"
            data["cpu_usage"] = "N/A"
            data["cpu_usage_usec"] = 0
            data["pids_count"] = 0
            data["memory_max"] = "N/A"
            data["memory_percent"] = 0
            data["oom_kill_count"] = 0
            data["cpu_percent"] = 0.0

        return data

    def _get_memory_usage(self, cgroup_path: str) -> str:
        """Get current memory usage from cgroup v2 (memory.current)"""
        path = Path(cgroup_path)

        try:
            memory_current = path / "memory.current"
            if memory_current.exists():
                with open(memory_current, "r") as f:
                    bytes_used = int(f.read().strip())
                    mb_used = bytes_used / (1024 * 1024)
                    return f"{mb_used:.1f}MB"
        except Exception as e:
            self.logger.debug(f"Error reading memory usage: {e}")

        return "N/A"

    def _get_cpu_usage(self, cgroup_path: str) -> str:
        """Get CPU usage statistics from cgroup v2 (cpu.stat) - total time"""
        path = Path(cgroup_path)

        try:
            cpu_stat = path / "cpu.stat"
            if cpu_stat.exists():
                with open(cpu_stat, "r") as f:
                    for line in f:
                        if line.startswith("usage_usec"):
                            usec = int(line.split()[1])
                            sec = usec / 1_000_000
                            return f"{sec:.2f}s"
        except Exception as e:
            self.logger.debug(f"Error reading CPU usage: {e}")

        return "N/A"

    def _get_cpu_usage_usec(self, cgroup_path: str) -> int:
        """Get raw CPU usage in microseconds"""
        path = Path(cgroup_path)

        try:
            cpu_stat = path / "cpu.stat"
            if cpu_stat.exists():
                with open(cpu_stat, "r") as f:
                    for line in f:
                        if line.startswith("usage_usec"):
                            return int(line.split()[1])
        except Exception as e:
            self.logger.debug(f"Error reading CPU usage usec: {e}")

        return 0

    def _get_pids_count(self, cgroup_path: str) -> int:
        """Get current number of PIDs in the cgroup"""
        path = Path(cgroup_path)

        try:
            # cgroups v2
            pids_current = path / "pids.current"
            if pids_current.exists():
                with open(pids_current, "r") as f:
                    return int(f.read().strip())

            # Count from cgroup.procs
            procs_file = path / "cgroup.procs"
            if procs_file.exists():
                with open(procs_file, "r") as f:
                    pids = [p for p in f.read().strip().split("\n") if p]
                    return len(pids)

        except Exception as e:
            self.logger.debug(f"Error reading PIDs count: {e}")

        return 0

    def _get_memory_max(self, cgroup_path: str) -> str:
        """Get memory limit from cgroup v2 (memory.max)"""
        path = Path(cgroup_path)

        try:
            memory_max = path / "memory.max"
            if memory_max.exists():
                with open(memory_max, "r") as f:
                    value = f.read().strip()
                    if value == "max":
                        return "unlimited"
                    bytes_max = int(value)
                    mb_max = bytes_max / (1024 * 1024)
                    return f"{mb_max:.0f}MB"
        except Exception as e:
            self.logger.debug(f"Error reading memory max: {e}")

        return "N/A"

    def _get_memory_percent(self, cgroup_path: str) -> float:
        """Get memory usage as percentage of limit"""
        path = Path(cgroup_path)

        try:
            memory_current = path / "memory.current"
            memory_max = path / "memory.max"

            if memory_current.exists() and memory_max.exists():
                with open(memory_current, "r") as f:
                    current = int(f.read().strip())
                with open(memory_max, "r") as f:
                    value = f.read().strip()
                    if value == "max":
                        return 0.0
                    max_val = int(value)
                    if max_val > 0:
                        return (current / max_val) * 100
        except Exception as e:
            self.logger.debug(f"Error calculating memory percent: {e}")

        return 0.0

    def _get_oom_kill_count(self, cgroup_path: str) -> int:
        """Get OOM kill count from cgroup v2 (memory.events)"""
        path = Path(cgroup_path)

        try:
            memory_events = path / "memory.events"
            if memory_events.exists():
                with open(memory_events, "r") as f:
                    for line in f:
                        if line.startswith("oom_kill"):
                            return int(line.split()[1])
        except Exception as e:
            self.logger.debug(f"Error reading OOM kill count: {e}")

        return 0

    def _calculate_cpu_percent(self, data: Dict[str, Any], sample_duration: float = 0.1) -> float:
        """
        Calculate instantaneous CPU usage by measuring the delta over a short interval.
        
        Args:
            data: Container data containing 'cgroup_path' and initial 'cpu_usage_usec'
            sample_duration: Time in seconds to wait between samples (default 0.1s)
        """
        import time
        
        try:
            # 1. Get the path and the first reading (already collected in data)
            cgroup_path = data.get("cgroup_path")
            usage_start = data.get("cpu_usage_usec", 0)
            
            if not cgroup_path or usage_start == 0:
                return 0.0

            # 2. Sleep for a tiny interval (sampling window)
            time.sleep(sample_duration)
            
            # 3. Take the second reading
            # We reuse the existing helper method _get_cpu_usage_usec
            usage_end = self._get_cpu_usage_usec(cgroup_path)
            
            # 4. Calculate Deltas
            delta_usage = usage_end - usage_start
            delta_time_usec = sample_duration * 1_000_000
            
            # 5. Calculate Percentage
            # (CPU Time Used / Wall Clock Time) * 100
            if delta_time_usec > 0:
                cpu_percent = (delta_usage / delta_time_usec) * 100
            else:
                cpu_percent = 0.0

            # Cap at reasonable max (e.g. number of cores * 100) or just 999.9 for UI
            return max(0.0, min(cpu_percent, 999.9))

        except Exception as e:
            self.logger.debug(f"Error calculating CPU percent: {e}")
            return 0.0

    def container_exists(self, name: str) -> bool:
        """Check if container exists"""
        state_file = RUNTIME_DIR / f"{name}.json"
        return state_file.exists()

    def get_container_names(self) -> List[str]:
        """Get list of all container names"""
        return [
            f.stem for f in RUNTIME_DIR.glob("*.json")
        ]

    def cleanup_stale_containers(self) -> List[str]:
        """
        Find and optionally cleanup containers whose processes are dead.

        Returns:
            List of stale container names
        """
        stale = []

        for state_file in RUNTIME_DIR.glob("*.json"):
            try:
                with open(state_file, "r") as f:
                    data = json.load(f)

                pid = data.get("pid")
                if pid and not get_process_exists(pid):
                    stale.append(data.get("container_name", state_file.stem))

            except Exception as e:
                self.logger.warning(f"Error checking container {state_file}: {e}")

        return stale
