# minic - Mini Container Runtime

A professional-grade mini container runtime written in Python that demonstrates real Linux container primitives. This project implements core containerization concepts similar to Docker/LXC at a smaller scale.

## Features

- **Namespace Isolation**: PID, UTS, Mount, IPC namespaces using `unshare`
- **Filesystem Isolation**: OverlayFS with Alpine Linux rootfs + `pivot_root`
- **Resource Control**: cgroups v2 for CPU and memory limits
- **Runtime State Management**: JSON-based container metadata
- **Web Dashboard**: Real-time monitoring interface with Flask
- **Container Lifecycle**: Run, stop, exec, logs, inspect commands

## Architecture

```
minic/
├── minic.py           # CLI entry point
├── container.py       # Container orchestration
├── cgroups.py         # cgroups v1/v2 management
├── filesystem.py      # OverlayFS and rootfs setup
├── state.py           # JSON state management
├── utils.py           # Helper utilities
├── web_dashboard.py   # Flask web interface
└── validate.sh        # System validation script
```

## System Requirements

- **OS**: Ubuntu 22.04+ (or any Linux with kernel 5.x+)
- **Python**: 3.10+
- **Privileges**: Root access (sudo)
- **Kernel Features**:
  - Namespaces (PID, UTS, Mount, IPC)
  - cgroups v2
  - OverlayFS

## Quick Start

### 1. Validate System

```bash
./validate.sh
```

### 2. Run Your First Container

```bash
# Start a container with 256MB memory and 30% CPU limit
sudo python3 minic.py run --name mycontainer --mem 256 --cpu 30

# The container runs Alpine Linux with /bin/sh
```

### 3. List Containers

```bash
sudo python3 minic.py list
```

Output:
```
NAME                 STATUS     PID        CPU%     MEM LIMIT    MEM USAGE    CPU TIME
------------------------------------------------------------------------------
mycontainer          running    12345      30%      256MB        2.5MB        0.15s
```

### 4. Stop Container

```bash
sudo python3 minic.py stop mycontainer
```

## CLI Commands

### run - Create and start a container

```bash
sudo python3 minic.py run --name <name> [--mem <MB>] [--cpu <%>] [command]
```

Options:
- `--name`: Container name (required, alphanumeric/hyphens)
- `--mem`: Memory limit in MB (default: 512)
- `--cpu`: CPU limit as percentage (default: 50)
- `command`: Command to run (default: /bin/sh)

Examples:
```bash
# Interactive container
sudo python3 minic.py run --name web --mem 512 --cpu 50

# Run a specific command
sudo python3 minic.py run --name worker --mem 128 "echo hello && sleep 60"
```

### list / ps - List all containers

```bash
sudo python3 minic.py list
sudo python3 minic.py ps    # alias
```

### stop - Stop a running container

```bash
sudo python3 minic.py stop <name>
```

### exec - Execute command in running container

```bash
sudo python3 minic.py exec <name> "<command>"
```

Examples:
```bash
# Check OS release
sudo python3 minic.py exec mycontainer "cat /etc/os-release"

# List processes
sudo python3 minic.py exec mycontainer "ps aux"
```

### logs - View container logs

```bash
sudo python3 minic.py logs <name>
sudo python3 minic.py logs -f <name>      # Follow logs (tail -f)
sudo python3 minic.py logs --tail 50 <name>  # Last 50 lines
```

### inspect - Show container details

```bash
sudo python3 minic.py inspect <name>
```

Returns JSON with full container metadata.

### cleanup - Remove stale containers

```bash
sudo python3 minic.py cleanup        # Interactive
sudo python3 minic.py cleanup -f     # Force cleanup
```

### help - Show help

```bash
sudo python3 minic.py help
```

## Web Dashboard

The web dashboard provides a visual interface for monitoring and managing containers.

### Start Dashboard

```bash
# Install Flask first (if not installed)
pip3 install flask

# Start the dashboard
sudo python3 web_dashboard.py
```

Then open http://localhost:8080 in your browser.

### Dashboard Features

- **Real-time Stats**: Auto-refreshing container statistics every 5 seconds
- **Container List**: View all containers with status, resource usage
- **Create Container**: Web form to launch new containers
- **Stop/Remove**: One-click container management
- **Logs Viewer**: View container logs in the browser

### API Endpoints

The dashboard exposes a REST API:

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/containers` | GET | List all containers |
| `/api/containers` | POST | Create new container |
| `/api/containers/<name>` | GET | Get container details |
| `/api/containers/<name>` | DELETE | Remove container |
| `/api/containers/<name>/stop` | POST | Stop container |
| `/api/containers/<name>/logs` | GET | Get container logs |
| `/api/containers/<name>/exec` | POST | Execute command |
| `/api/stats` | GET | Get system statistics |

## Technical Details

### Namespace Isolation

minic uses `unshare` to create isolated namespaces:

- **PID namespace** (`--pid`): Container processes see isolated PID space (init is PID 1)
- **UTS namespace** (`--uts`): Container has its own hostname
- **Mount namespace** (`--mount`): Isolated mount points
- **IPC namespace** (`--ipc`): Isolated inter-process communication

### Filesystem Isolation

1. **Base Image**: Downloads Alpine Linux mini-rootfs (~3MB)
2. **OverlayFS**: Creates writable layer on top of read-only base
3. **pivot_root**: Switches root filesystem to container's rootfs
4. **Essential Mounts**: /proc, /sys, /dev mounted inside container

Directory structure:
```
/var/lib/minic/
├── images/
│   └── alpine/           # Base Alpine rootfs (read-only)
└── containers/
    └── <container>/
        ├── upper/        # Writable layer (container changes)
        ├── work/         # OverlayFS workdir
        └── merged/       # Combined view (container rootfs)
```

### cgroups v2 Resource Control

Uses the cgroups v2 unified hierarchy for resource control:

**Control Files** (at `/sys/fs/cgroup/minic/<container_name>/`):
- `memory.max`: Memory limit in bytes
- `memory.current`: Current memory usage
- `cpu.max`: CPU quota/period (e.g., "50000 100000" for 50%)
- `cpu.weight`: CPU weight for scheduling (1-10000)
- `cpu.stat`: CPU usage statistics (usage_usec)
- `pids.max`: Maximum number of processes
- `pids.current`: Current number of processes
- `cgroup.procs`: List of PIDs in the cgroup

### State Management

Container state stored as JSON in `/var/run/minic/containers/<name>.json`:

```json
{
  "container_name": "mycontainer",
  "pid": 12345,
  "status": "running",
  "creation_time": "2024-01-15T10:30:00",
  "memory_limit": "256MB",
  "cpu_limit": "30%",
  "hostname": "mycontainer",
  "rootfs_path": "/var/lib/minic/containers/mycontainer/merged",
  "cgroup_path": "/sys/fs/cgroup/minic/mycontainer",
  "command": "/bin/sh",
  "log_file": "/var/run/minic/logs/mycontainer.log"
}
```

## Troubleshooting

### "Permission denied"

minic requires root privileges. Always run with `sudo`.

### "cgroups v2 not available" or "controller not found"

Ensure cgroups v2 is enabled and controllers are available:
```bash
# Check if cgroups v2 is available
ls /sys/fs/cgroup/cgroup.controllers

# If not at /sys/fs/cgroup, check hybrid location
ls /sys/fs/cgroup/unified/cgroup.controllers

# Enable controllers if needed (as root)
echo "+cpu +memory +pids" > /sys/fs/cgroup/cgroup.subtree_control
```

If cgroups v2 is not available, enable it by adding to kernel boot parameters:
```
systemd.unified_cgroup_hierarchy=1
```

On systemd systems, you may need delegation. Create `/etc/systemd/system/user@.service.d/delegate.conf`:
```ini
[Service]
Delegate=cpu memory pids
```
Then: `sudo systemctl daemon-reload`

### "Container already exists"

Stop and clean up the existing container:
```bash
sudo python3 minic.py stop <name>
# Or force cleanup
sudo python3 minic.py cleanup -f
```

### "Failed to download Alpine rootfs"

Check network connectivity:
```bash
wget https://dl-cdn.alpinelinux.org/alpine/v3.19/releases/x86_64/alpine-minirootfs-3.19.0-x86_64.tar.gz
```

### Container exits immediately

Check the container logs:
```bash
sudo python3 minic.py logs <name>
```

### Manual cleanup

If a container is stuck:
```bash
# Find and kill the process
ps aux | grep unshare
kill -9 <pid>

# Remove state files
sudo rm -rf /var/lib/minic/containers/<name>
sudo rm -f /var/run/minic/containers/<name>.json
sudo rm -f /var/run/minic/logs/<name>.log

# Remove cgroup (if exists)
sudo rmdir /sys/fs/cgroup/minic/<name>
```

### Web dashboard not starting

Install Flask:
```bash
pip3 install flask
```

## Comparison with Docker

| Feature | minic | Docker |
|---------|-------|--------|
| Namespaces | PID, UTS, Mount, IPC | All (+ User, Net, Cgroup) |
| Filesystem | OverlayFS | Multiple drivers |
| Resource Control | cgroups v2 | cgroups v2 |
| Networking | Host only | Bridge, overlay, etc. |
| Image Format | Alpine rootfs | OCI images |
| Registry | None | Docker Hub, etc. |
| Security | Basic | Seccomp, AppArmor, etc. |

## Future Improvements

Potential enhancements for this project:
- Network namespace with virtual bridges (veth pairs)
- User namespace mapping for rootless containers
- Seccomp filtering for system call restrictions
- Image layering and caching
- Container networking with NAT
- Volume mounts
- Resource usage graphs in dashboard

## License

Educational project demonstrating Linux container primitives.
