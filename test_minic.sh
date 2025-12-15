#!/bin/bash
# Test script for minic container runtime

set -e

echo "================================"
echo "Testing minic Container Runtime"
echo "================================"
echo

# Check if running as root
if [ "$EUID" -ne 0 ]; then
  echo "Error: Please run as root (sudo ./test_minic.sh)"
  exit 1
fi

echo "1. Testing help command..."
python3 minic.py help
echo

echo "2. Testing list (should show no containers)..."
python3 minic.py list
echo

echo "3. Starting test container 'test1'..."
python3 minic.py run --name test1 --mem 128 --cpu 25 /bin/sh &
sleep 3
echo

echo "4. Listing containers..."
python3 minic.py list
echo

echo "5. Checking process..."
ps aux | grep -E "unshare|minic" | grep -v grep || true
echo

echo "6. Checking cgroups (memory)..."
ls -la /sys/fs/cgroup/memory/minic/test1/ 2>/dev/null || echo "Not using cgroups v1 memory"
echo

echo "7. Checking container metadata..."
cat /var/run/minic/containers/test1.json 2>/dev/null || echo "No metadata found"
echo

echo "8. Waiting 5 seconds for container to run..."
sleep 5
echo

echo "9. Stopping container..."
python3 minic.py stop test1
echo

echo "10. Verifying cleanup (should show no containers)..."
python3 minic.py list
echo

echo "================================"
echo "Test completed successfully!"
echo "================================"
