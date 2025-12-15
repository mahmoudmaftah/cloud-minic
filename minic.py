#!/usr/bin/env python3
"""
minic - A mini container runtime using Linux namespaces, cgroups v2, and filesystem isolation

This is a professional-grade mini container runtime that demonstrates real Linux primitives:
- Namespaces (PID, UTS, Mount, IPC)
- Filesystem isolation (overlayfs + pivot_root)
- cgroups v2 resource control
- Runtime state management
- Pause/Resume support
- Job tracking
"""

import sys
import argparse
import logging
from pathlib import Path

from container import Container
from state import StateManager
from utils import setup_logging, check_root

# Constants
BASE_DIR = Path("/var/lib/minic")
RUNTIME_DIR = Path("/var/run/minic")
VERSION = "2.0.0"


def cmd_run(args):
    """Run a new container"""
    # Parse mount specifications
    mounts = []
    if hasattr(args, 'mount') and args.mount:
        for mount_spec in args.mount:
            try:
                mount = parse_mount_spec(mount_spec)
                mounts.append(mount)
            except ValueError as e:
                print(f"Error: {e}")
                sys.exit(1)

    container = Container(
        name=args.name,
        command=args.command,
        memory_limit=args.mem,
        cpu_limit=args.cpu,
        mounts=mounts,
        interactive=args.interactive,
        tty=args.tty
    )
    container.run()


def parse_mount_spec(spec):
    """
    Parse mount specification: /host/path:/container/path[:ro|rw]

    Args:
        spec: Mount specification string

    Returns:
        dict with keys: host_path, container_path, mode

    Raises:
        ValueError: If specification is invalid
    """
    import os

    parts = spec.split(':')

    if len(parts) < 2:
        raise ValueError(
            f"Invalid mount spec: '{spec}'. "
            f"Format: /host/path:/container/path[:ro|rw]"
        )

    host_path = parts[0]
    container_path = parts[1]
    mode = parts[2] if len(parts) > 2 else "rw"

    # Validate paths are absolute
    if not Path(host_path).is_absolute():
        raise ValueError(f"Host path must be absolute: {host_path}")

    if not Path(container_path).is_absolute():
        raise ValueError(f"Container path must be absolute: {container_path}")

    # Validate mode
    if mode not in ["ro", "rw"]:
        raise ValueError(f"Invalid mode: {mode}. Use 'ro' (read-only) or 'rw' (read-write)")

    # Check host path exists
    if not Path(host_path).exists():
        raise ValueError(f"Host path does not exist: {host_path}")

    # Check readable
    if not os.access(host_path, os.R_OK):
        raise ValueError(f"Cannot read host path (permission denied): {host_path}")

    return {
        "host_path": host_path,
        "container_path": container_path,
        "mode": mode
    }


def cmd_list(args):
    """List all containers"""
    state_mgr = StateManager()
    containers = state_mgr.list_containers()

    if not containers:
        print("No containers found")
        return

    # Header
    print(f"{'NAME':<16} {'STATUS':<10} {'PID':<8} {'CPU%':<8} {'MEM%':<8} {'MEM USAGE':<12} {'MEM LIMIT':<10}")
    print("-" * 85)

    for c in containers:
        name = c.get('container_name', 'N/A')[:15]
        status = c.get('status', 'unknown')[:9]
        pid = str(c.get('pid', '-'))[:7] if c.get('pid') else '-'

        # CPU percentage (actual usage)
        cpu_percent = c.get('cpu_percent', 0.0)
        if cpu_percent > 0:
            cpu_display = f"{cpu_percent:.1f}%"[:7]
        else:
            cpu_display = "0.0%"

        # Memory percentage
        mem_percent = c.get('memory_percent', 0.0)
        if mem_percent > 0:
            mem_percent_display = f"{mem_percent:.1f}%"[:7]
        else:
            mem_percent_display = "0.0%"

        mem_usage = c.get('memory_usage', 'N/A')[:11]
        mem_limit = c.get('memory_limit', 'N/A')[:9]

        # Color status
        if status == "running":
            status_display = f"\033[32m{status}\033[0m"
        elif status == "paused":
            status_display = f"\033[33m{status}\033[0m"  # Yellow
        elif status == "stopped":
            status_display = f"\033[31m{status}\033[0m"  # Red
        else:
            status_display = status

        print(f"{name:<16} {status_display:<19} {pid:<8} {cpu_display:<8} {mem_percent_display:<8} {mem_usage:<12} {mem_limit:<10}")


def cmd_stop(args):
    """Stop a running container (preserves state)"""
    container = Container.load(args.name)
    container.stop()


def cmd_delete(args):
    """Permanently delete a container"""
    container = Container.load(args.name)
    container.delete()


def cmd_pause(args):
    """Pause a running container"""
    container = Container.load(args.name)
    container.pause()


def cmd_resume(args):
    """Resume a paused container"""
    container = Container.load(args.name)
    container.resume()


def cmd_exec(args):
    """Execute a command in a running container"""
    container = Container.load(args.name)

    # Check if interactive mode is requested
    interactive = getattr(args, 'interactive', False) and getattr(args, 'tty', False)

    result = container.exec(args.exec_command, interactive=interactive)

    if result.stdout:
        print(result.stdout, end="")
    if result.stderr:
        print(result.stderr, end="", file=sys.stderr)

    sys.exit(result.returncode)


def cmd_attach(args):
    """Attach to a running container with an interactive shell"""
    container = Container.load(args.name)
    container.attach()


def cmd_job(args):
    """Execute a tracked job in a container"""
    container = Container.load(args.name)
    result = container.exec_job(args.job_command, job_name=args.job_name)

    print(f"Job '{result['job_name']}' completed")
    print(f"  Duration: {result['duration_ms']:.0f}ms")
    print(f"  Exit code: {result['exit_code']}")
    print(f"  CPU used: {result['cpu_used_usec']}us")

    if result['stdout']:
        print(f"\nOutput:\n{result['stdout']}")
    if result['stderr']:
        print(f"\nErrors:\n{result['stderr']}", file=sys.stderr)


def cmd_jobs(args):
    """List jobs executed in a container"""
    container = Container.load(args.name)
    jobs = container.get_jobs()

    if not jobs:
        print(f"No jobs found for container '{args.name}'")
        return

    print(f"{'JOB NAME':<20} {'COMMAND':<30} {'STATUS':<10} {'DURATION':<12}")
    print("-" * 75)

    for job in jobs:
        name = job.get('job_name', 'N/A')[:19]
        cmd = job.get('command', 'N/A')[:29]
        status = "success" if job.get('success') else "failed"
        duration = f"{job.get('duration_ms', 0):.0f}ms"

        if job.get('success'):
            status_display = f"\033[32m{status}\033[0m"
        else:
            status_display = f"\033[31m{status}\033[0m"

        print(f"{name:<20} {cmd:<30} {status_display:<19} {duration:<12}")


def cmd_logs(args):
    """Get container logs"""
    container = Container.load(args.name)
    output = container.logs(follow=args.follow, tail=args.tail)
    if output:
        print(output, end="")


def cmd_inspect(args):
    """Show detailed container information"""
    import json
    state_mgr = StateManager()
    data = state_mgr.load_container(args.name)
    data = state_mgr._enrich_container_data(data)
    print(json.dumps(data, indent=2))


def cmd_stats(args):
    """Show container resource usage history"""
    container = Container.load(args.name)
    history = container.get_stats_history(limit=args.limit)

    if not history:
        print(f"No stats history for container '{args.name}'")
        return

    print(f"{'TIMESTAMP':<25} {'MEM USAGE':<12} {'CPU TIME':<12} {'PIDS':<6}")
    print("-" * 60)

    for entry in history:
        ts = entry.get('timestamp', 'N/A')[:24]
        mem = entry.get('memory_usage', 'N/A')
        cpu = entry.get('cpu_usage', 'N/A')
        pids = str(entry.get('pids', 0))
        print(f"{ts:<25} {mem:<12} {cpu:<12} {pids:<6}")


def cmd_cleanup(args):
    """Clean up stopped containers"""
    state_mgr = StateManager()
    containers = state_mgr.list_containers()

    stopped = [c for c in containers if c.get('status') == 'stopped']

    if not stopped:
        print("No stopped containers found")
        return

    print(f"Found {len(stopped)} stopped container(s):")
    for c in stopped:
        print(f"  - {c.get('container_name')}")

    if args.force or input("\nDelete these containers permanently? [y/N] ").lower() == 'y':
        for c in stopped:
            try:
                container = Container.load(c.get('container_name'))
                container.delete()
                print(f"Deleted: {c.get('container_name')}")
            except Exception as e:
                print(f"Error deleting {c.get('container_name')}: {e}")


def cmd_help(args=None):
    """Show help information"""
    help_text = """
minic - Mini Container Runtime v{version}

A lightweight container runtime using Linux namespaces, cgroups v2, and overlayfs.

USAGE:
    sudo python3 minic.py <COMMAND> [OPTIONS]

LIFECYCLE COMMANDS:
    run         Run a new container (or restart a stopped one)
    stop        Stop a container (preserves state for restart)
    delete      Permanently delete a container and its data
    pause       Pause a running container (freeze via cgroup)
    resume      Resume a paused container

INSPECTION COMMANDS:
    list, ps    List all containers with status
    logs        View container logs
    inspect     Show detailed container JSON
    stats       Show resource usage history

EXECUTION COMMANDS:
    exec        Execute a command in a container
    attach      Attach to a running container with interactive shell
    job         Execute a tracked job with resource measurement
    jobs        List all jobs executed in a container

MAINTENANCE:
    cleanup     Delete all stopped containers
    help        Show this help message

RUN OPTIONS:
    --name <name>       Container name (required)
    --mem <MB>          Memory limit in MB (default: 512)
    --cpu <%>           CPU limit as percentage (default: 50)
    -i, --interactive   Keep STDIN open even if not attached
    -t, --tty           Allocate a pseudo-TTY
    <command>           Command to run (default: /bin/sh)

JOB OPTIONS:
    <name>              Container name
    --name <job_name>   Optional job name for tracking
    <command>           Job command to execute

EXAMPLES:
    # Start a container
    sudo python3 minic.py run --name web --mem 256 --cpu 30

    # Start an interactive container with TTY (like docker run -it)
    sudo python3 minic.py run --name test -it

    # Attach to a running container with interactive shell
    sudo python3 minic.py attach web

    # Execute command interactively (like docker exec -it)
    sudo python3 minic.py exec -it web /bin/sh

    # Pause and resume
    sudo python3 minic.py pause web
    sudo python3 minic.py resume web

    # Execute a tracked job
    sudo python3 minic.py job web --name "compile" "gcc -o app main.c"

    # List jobs
    sudo python3 minic.py jobs web

    # Stop (preserves state) vs Delete (permanent)
    sudo python3 minic.py stop web      # Can restart later
    sudo python3 minic.py delete web    # Permanent removal

    # View resource history
    sudo python3 minic.py stats web --limit 50

CONTAINER STATES:
    running     Container is active
    paused      Container is frozen (can resume)
    stopped     Container is stopped (can restart)

WEB DASHBOARD:
    sudo python3 web_dashboard.py
    Open http://localhost:8080

""".format(version=VERSION)
    print(help_text)


def main():
    setup_logging()

    parser = argparse.ArgumentParser(
        description="minic - Mini Container Runtime",
        add_help=False
    )
    parser.add_argument("-v", "--version", action="version", version=f"minic {VERSION}")

    subparsers = parser.add_subparsers(dest="command", help="Command to execute")

    # Run command
    run_parser = subparsers.add_parser("run", help="Run a new container")
    run_parser.add_argument("--name", required=True, help="Container name")
    run_parser.add_argument("--mem", type=int, default=512, help="Memory limit in MB")
    run_parser.add_argument("--cpu", type=int, default=50, help="CPU limit as percentage")
    run_parser.add_argument(
        "--mount", "-v",
        action="append",
        help="Mount host directory: /host/path:/container/path[:ro|rw] (can be specified multiple times)"
    )
    run_parser.add_argument("-i", "--interactive", action="store_true", help="Keep STDIN open even if not attached")
    run_parser.add_argument("-t", "--tty", action="store_true", help="Allocate a pseudo-TTY")
    run_parser.add_argument("command", nargs="?", default="/bin/sh", help="Command to run")
    run_parser.set_defaults(func=cmd_run)

    # List command
    list_parser = subparsers.add_parser("list", help="List all containers")
    list_parser.set_defaults(func=cmd_list)

    # PS alias
    ps_parser = subparsers.add_parser("ps", help="List all containers (alias)")
    ps_parser.set_defaults(func=cmd_list)

    # Stop command
    stop_parser = subparsers.add_parser("stop", help="Stop a container (preserves state)")
    stop_parser.add_argument("name", help="Container name")
    stop_parser.set_defaults(func=cmd_stop)

    # Delete command
    delete_parser = subparsers.add_parser("delete", help="Permanently delete a container")
    delete_parser.add_argument("name", help="Container name")
    delete_parser.set_defaults(func=cmd_delete)

    # Pause command
    pause_parser = subparsers.add_parser("pause", help="Pause a running container")
    pause_parser.add_argument("name", help="Container name")
    pause_parser.set_defaults(func=cmd_pause)

    # Resume command
    resume_parser = subparsers.add_parser("resume", help="Resume a paused container")
    resume_parser.add_argument("name", help="Container name")
    resume_parser.set_defaults(func=cmd_resume)

    # Exec command
    exec_parser = subparsers.add_parser("exec", help="Execute command in container")
    exec_parser.add_argument("name", help="Container name")
    exec_parser.add_argument("-i", "--interactive", action="store_true", help="Keep STDIN open")
    exec_parser.add_argument("-t", "--tty", action="store_true", help="Allocate a pseudo-TTY")
    exec_parser.add_argument("exec_command", help="Command to execute")
    exec_parser.set_defaults(func=cmd_exec)

    # Attach command
    attach_parser = subparsers.add_parser("attach", help="Attach to a running container with interactive shell")
    attach_parser.add_argument("name", help="Container name")
    attach_parser.set_defaults(func=cmd_attach)

    # Job command
    job_parser = subparsers.add_parser("job", help="Execute a tracked job")
    job_parser.add_argument("name", help="Container name")
    job_parser.add_argument("job_command", help="Job command to execute")
    job_parser.add_argument("--name", dest="job_name", help="Job name for tracking")
    job_parser.set_defaults(func=cmd_job)

    # Jobs command
    jobs_parser = subparsers.add_parser("jobs", help="List jobs in a container")
    jobs_parser.add_argument("name", help="Container name")
    jobs_parser.set_defaults(func=cmd_jobs)

    # Logs command
    logs_parser = subparsers.add_parser("logs", help="View container logs")
    logs_parser.add_argument("name", help="Container name")
    logs_parser.add_argument("-f", "--follow", action="store_true", help="Follow log output")
    logs_parser.add_argument("--tail", type=int, default=100, help="Number of lines to show")
    logs_parser.set_defaults(func=cmd_logs)

    # Inspect command
    inspect_parser = subparsers.add_parser("inspect", help="Show container details")
    inspect_parser.add_argument("name", help="Container name")
    inspect_parser.set_defaults(func=cmd_inspect)

    # Stats command
    stats_parser = subparsers.add_parser("stats", help="Show resource usage history")
    stats_parser.add_argument("name", help="Container name")
    stats_parser.add_argument("--limit", type=int, default=20, help="Number of entries to show")
    stats_parser.set_defaults(func=cmd_stats)

    # Cleanup command
    cleanup_parser = subparsers.add_parser("cleanup", help="Delete stopped containers")
    cleanup_parser.add_argument("-f", "--force", action="store_true", help="Force without prompt")
    cleanup_parser.set_defaults(func=cmd_cleanup)

    # Help command
    help_parser = subparsers.add_parser("help", help="Show help")
    help_parser.set_defaults(func=cmd_help)

    args = parser.parse_args()

    if not args.command:
        cmd_help(None)
        sys.exit(0)

    # Check root privileges (except for help)
    if args.command not in ("help",) and not check_root():
        print("Error: minic must be run as root (use sudo)")
        sys.exit(1)

    # Execute command
    try:
        args.func(args)
    except FileNotFoundError as e:
        print(f"Error: {e}")
        sys.exit(1)
    except Exception as e:
        logging.error(f"Error: {e}", exc_info=True)
        print(f"Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
