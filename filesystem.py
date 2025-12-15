"""
Filesystem isolation using Alpine mini-rootfs and overlayfs
"""

import os
import logging
from pathlib import Path
import tarfile

from utils import run_command, ensure_dir

BASE_DIR = Path("/var/lib/minic")
IMAGES_DIR = BASE_DIR / "images"
ALPINE_DIR = IMAGES_DIR / "alpine"
CONTAINERS_DIR = BASE_DIR / "containers"

# Alpine mini-rootfs URL (x86_64, latest version)
ALPINE_ROOTFS_URL = "https://dl-cdn.alpinelinux.org/alpine/v3.19/releases/x86_64/alpine-minirootfs-3.19.0-x86_64.tar.gz"

class FilesystemManager:
    """Manages container filesystem isolation"""

    def __init__(self, container_name):
        self.container_name = container_name
        self.logger = logging.getLogger(__name__)
        self.container_dir = CONTAINERS_DIR / container_name
        self.rootfs_dir = self.container_dir / "rootfs"
        self.overlay_dirs = {
            "lower": ALPINE_DIR,
            "upper": self.container_dir / "upper",
            "work": self.container_dir / "work",
            "merged": self.container_dir / "merged"
        }

    def setup_rootfs(self):
        """
        Set up the root filesystem for the container

        Steps:
        1. Download Alpine mini-rootfs if not exists
        2. Create overlay filesystem directories
        3. Mount overlayfs for writable container

        Returns:
            Path to the merged rootfs
        """
        self.logger.info(f"Setting up rootfs for container: {self.container_name}")

        # Ensure Alpine rootfs is available
        self._ensure_alpine_rootfs()

        # Create overlay directories
        self._create_overlay_dirs()

        # Mount overlayfs
        self._mount_overlayfs()

        return str(self.overlay_dirs["merged"])

    def _ensure_alpine_rootfs(self):
        """Download and extract Alpine mini-rootfs if not already present"""

        if ALPINE_DIR.exists() and list(ALPINE_DIR.iterdir()):
            self.logger.info("Alpine rootfs already exists")
            return

        self.logger.info("Downloading Alpine mini-rootfs...")

        ensure_dir(ALPINE_DIR)

        # Download Alpine rootfs
        rootfs_archive = IMAGES_DIR / "alpine-minirootfs.tar.gz"

        if not rootfs_archive.exists():
            try:
                run_command([
                    "wget",
                    "-O", str(rootfs_archive),
                    ALPINE_ROOTFS_URL
                ])
                self.logger.info("Alpine rootfs downloaded successfully")
            except Exception as e:
                self.logger.error(f"Failed to download Alpine rootfs: {e}")
                raise

        # Extract Alpine rootfs
        self.logger.info("Extracting Alpine rootfs...")

        try:
            with tarfile.open(rootfs_archive, 'r:gz') as tar:
                tar.extractall(path=ALPINE_DIR)
            self.logger.info(f"Alpine rootfs extracted to {ALPINE_DIR}")
        except Exception as e:
            self.logger.error(f"Failed to extract Alpine rootfs: {e}")
            raise

    def _create_overlay_dirs(self):
        """Create directories for overlayfs"""
        for name, path in self.overlay_dirs.items():
            if name != "lower":  # lower is the Alpine rootfs, already exists
                ensure_dir(path)
                self.logger.debug(f"Created overlay directory: {path}")

    def _mount_overlayfs(self):
        """
        Mount overlayfs to create a writable container filesystem

        overlayfs combines:
        - lower: read-only Alpine rootfs
        - upper: writable layer for this container
        - work: working directory for overlayfs
        - merged: the combined view
        """
        lower = self.overlay_dirs["lower"]
        upper = self.overlay_dirs["upper"]
        work = self.overlay_dirs["work"]
        merged = self.overlay_dirs["merged"]

        mount_opts = f"lowerdir={lower},upperdir={upper},workdir={work}"

        try:
            run_command([
                "mount",
                "-t", "overlay",
                "overlay",
                "-o", mount_opts,
                str(merged)
            ])
            self.logger.info(f"Overlayfs mounted at {merged}")
        except Exception as e:
            self.logger.error(f"Failed to mount overlayfs: {e}")
            raise

    def prepare_container_filesystem(self, rootfs_path):
        """
        Prepare the container filesystem before pivot_root

        This includes mounting essential filesystems like /proc, /sys, etc.

        Args:
            rootfs_path: Path to the new root filesystem
        """
        rootfs = Path(rootfs_path)

        # Create essential directories
        for dir_name in ["proc", "sys", "dev", "tmp", ".old_root", "etc"]:
            ensure_dir(rootfs / dir_name)

        # Setup DNS resolution for container
        # Note: systemd-resolved uses 127.0.0.53 which won't work in container
        # We need to use real nameservers
        try:
            resolv_dest = rootfs / "etc" / "resolv.conf"

            # Try to get real nameservers from systemd-resolved
            if Path("/run/systemd/resolve/resolv.conf").exists():
                # systemd-resolved stores real DNS servers here
                import shutil
                shutil.copy2("/run/systemd/resolve/resolv.conf", resolv_dest)
                self.logger.debug("Copied DNS config from systemd-resolved")
            elif Path("/etc/resolv.conf").exists():
                # Fallback to /etc/resolv.conf
                with open("/etc/resolv.conf", "r") as f:
                    content = f.read()
                # Filter out 127.0.0.53 (systemd stub)
                lines = []
                for line in content.split('\n'):
                    if 'nameserver' in line and '127.0.0.53' not in line:
                        lines.append(line)
                    elif 'nameserver' not in line and line.strip():
                        lines.append(line)

                # If no valid nameservers found, use Google DNS as fallback
                if not any('nameserver' in line for line in lines):
                    lines.append('nameserver 8.8.8.8')
                    lines.append('nameserver 8.8.4.4')
                    self.logger.info("Using Google DNS (8.8.8.8) as fallback")

                with open(resolv_dest, "w") as f:
                    f.write('\n'.join(lines))
                self.logger.debug("Created DNS config for container")
            else:
                # No resolv.conf found, create with Google DNS
                with open(resolv_dest, "w") as f:
                    f.write("nameserver 8.8.8.8\nnameserver 8.8.4.4\n")
                self.logger.info("Created DNS config with Google DNS")
        except Exception as e:
            self.logger.warning(f"Could not setup DNS resolution: {e}")

        # Mount /proc
        try:
            run_command([
                "mount",
                "-t", "proc",
                "proc",
                str(rootfs / "proc")
            ])
            self.logger.debug("Mounted /proc in container")
        except Exception as e:
            self.logger.warning(f"Could not mount /proc: {e}")

        # Mount /sys
        try:
            run_command([
                "mount",
                "-t", "sysfs",
                "sysfs",
                str(rootfs / "sys")
            ])
            self.logger.debug("Mounted /sys in container")
        except Exception as e:
            self.logger.warning(f"Could not mount /sys: {e}")

        # Mount /dev (minimal)
        try:
            run_command([
                "mount",
                "-t", "tmpfs",
                "tmpfs",
                str(rootfs / "dev")
            ])
            self.logger.debug("Mounted /dev in container")

            # Create essential device nodes
            dev_null = rootfs / "dev" / "null"
            if not dev_null.exists():
                run_command(["mknod", "-m", "666", str(dev_null), "c", "1", "3"])

            dev_zero = rootfs / "dev" / "zero"
            if not dev_zero.exists():
                run_command(["mknod", "-m", "666", str(dev_zero), "c", "1", "5"])

            dev_random = rootfs / "dev" / "random"
            if not dev_random.exists():
                run_command(["mknod", "-m", "666", str(dev_random), "c", "1", "8"])

        except Exception as e:
            self.logger.warning(f"Could not set up /dev: {e}")

    def mount_volumes(self, rootfs_path, mounts):
        """
        Bind mount host directories into container

        Args:
            rootfs_path: Container root filesystem path
            mounts: List of mount specifications (dict with host_path, container_path, mode)
        """
        if not mounts:
            return

        rootfs = Path(rootfs_path)

        for mount in mounts:
            host_path = Path(mount["host_path"])
            container_path = mount["container_path"]
            mode = mount.get("mode", "rw")

            # Calculate target path in container
            target = rootfs / container_path.lstrip('/')

            # Create mount point
            if host_path.is_file():
                # For files, create parent directory and empty file
                ensure_dir(target.parent)
                target.touch()
            else:
                # For directories, create directory
                ensure_dir(target)

            # Perform bind mount
            try:
                self.logger.info(f"Mounting {host_path} to {container_path} ({mode})")
                run_command([
                    "mount",
                    "--bind",
                    str(host_path),
                    str(target)
                ])

                # Make read-only if requested
                if mode == "ro":
                    run_command([
                        "mount",
                        "-o", "remount,ro,bind",
                        str(target)
                    ])
                    self.logger.debug(f"Remounted {container_path} as read-only")

            except Exception as e:
                self.logger.error(f"Failed to mount {host_path}: {e}")
                raise

    def cleanup(self, mounts=None):
        """
        Clean up the container filesystem including volume mounts

        Args:
            mounts: Optional list of mount specifications to unmount
        """

        # Unmount volumes first (in reverse order to handle nested mounts)
        merged = self.overlay_dirs["merged"]
        if mounts and merged.exists():
            for mount in reversed(mounts):
                container_path = mount["container_path"]
                target = merged / container_path.lstrip('/')
                if target.exists():
                    try:
                        self.logger.debug(f"Unmounting volume: {container_path}")
                        run_command(["umount", "-f", str(target)], check=False)
                    except Exception as e:
                        self.logger.warning(f"Error unmounting volume {container_path}: {e}")

        # Unmount overlayfs
        if merged.exists():
            try:
                # Unmount any mounted filesystems inside the container
                for mount in ["proc", "sys", "dev"]:
                    mount_path = merged / mount
                    if mount_path.exists():
                        try:
                            run_command(["umount", "-f", str(mount_path)], check=False)
                        except:
                            pass

                # Unmount the overlayfs
                run_command(["umount", "-f", str(merged)], check=False)
                self.logger.info(f"Unmounted overlayfs at {merged}")
            except Exception as e:
                self.logger.warning(f"Error unmounting overlayfs: {e}")

        # Remove container directories
        if self.container_dir.exists():
            try:
                import shutil
                shutil.rmtree(self.container_dir)
                self.logger.info(f"Removed container directory: {self.container_dir}")
            except Exception as e:
                self.logger.warning(f"Error removing container directory: {e}")
