#!/bin/bash
# Quick test script for DNS and network fixes

set -e

echo "==================================="
echo "minic DNS & Network Fix Test"
echo "==================================="
echo ""

# Colors
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo -e "${YELLOW}Step 1: Cleaning up old containers${NC}"
sudo python3 minic.py delete nettest 2>/dev/null || echo "No nettest container to delete"
sudo python3 minic.py delete nettest2 2>/dev/null || echo "No nettest2 container to delete"
echo ""

echo -e "${YELLOW}Step 2: Creating new container${NC}"
sudo python3 minic.py run --name dnstest --mem 512 --cpu 50
echo ""

echo -e "${YELLOW}Step 3: Checking DNS configuration${NC}"
echo "Container /etc/resolv.conf:"
sudo python3 minic.py exec dnstest "cat /etc/resolv.conf"
echo ""

echo -e "${YELLOW}Step 4: Testing DNS resolution${NC}"
if sudo python3 minic.py exec dnstest "nslookup google.com" > /dev/null 2>&1; then
    echo -e "${GREEN}✓ DNS resolution works!${NC}"
else
    echo -e "${RED}✗ DNS resolution failed${NC}"
    exit 1
fi
echo ""

echo -e "${YELLOW}Step 5: Testing internet connectivity${NC}"
if sudo python3 minic.py exec dnstest "wget -q -O /dev/null --timeout=10 https://www.google.com" > /dev/null 2>&1; then
    echo -e "${GREEN}✓ Internet connectivity works!${NC}"
else
    echo -e "${RED}✗ Internet connectivity failed${NC}"
    exit 1
fi
echo ""

echo -e "${YELLOW}Step 6: Testing apk update${NC}"
if sudo python3 minic.py exec dnstest "apk update" 2>&1 | grep -q "OK:"; then
    echo -e "${GREEN}✓ apk update works!${NC}"
else
    echo -e "${RED}✗ apk update failed${NC}"
    exit 1
fi
echo ""

echo -e "${YELLOW}Step 7: Installing Python${NC}"
sudo python3 minic.py exec dnstest "apk add --no-cache python3" > /dev/null 2>&1
if sudo python3 minic.py exec dnstest "python3 --version" > /dev/null 2>&1; then
    PYVER=$(sudo python3 minic.py exec dnstest "python3 --version" 2>&1)
    echo -e "${GREEN}✓ Python installed: $PYVER${NC}"
else
    echo -e "${RED}✗ Python installation failed${NC}"
    exit 1
fi
echo ""

echo -e "${YELLOW}Step 8: Installing stress-ng${NC}"
sudo python3 minic.py exec dnstest "apk add --no-cache stress-ng" > /dev/null 2>&1
if sudo python3 minic.py exec dnstest "which stress-ng" > /dev/null 2>&1; then
    echo -e "${GREEN}✓ stress-ng installed${NC}"
else
    echo -e "${RED}✗ stress-ng installation failed${NC}"
    exit 1
fi
echo ""

echo -e "${YELLOW}Step 9: Running CPU stress test${NC}"
sudo python3 minic.py job dnstest "stress-ng --cpu 2 --timeout 3s --metrics-brief" > /dev/null 2>&1
echo -e "${GREEN}✓ CPU stress test completed${NC}"
echo ""

echo -e "${YELLOW}Step 10: Cleaning up${NC}"
sudo python3 minic.py delete dnstest
echo -e "${GREEN}✓ Container deleted${NC}"
echo ""

echo "==================================="
echo -e "${GREEN}All tests passed! ✓${NC}"
echo "==================================="
echo ""
echo "Network and DNS fixes are working correctly!"
echo "You can now:"
echo "  - Install packages with 'apk add'"
echo "  - Install Python with 'apk add python3 py3-pip'"
echo "  - Install stress tools with 'apk add stress-ng'"
echo "  - Use pip, npm, wget, curl in containers"
echo ""
