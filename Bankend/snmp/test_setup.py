#!/usr/bin/env python3
"""
Test script to verify all dependencies are installed correctly
"""

import sys
import subprocess

def test_python():
    print(f"Python version: {sys.version}")
    print(f"Python path: {sys.executable}")

def test_snmp_tools():
    """Test if SNMP tools are available"""
    tools = ['snmpwalk', 'snmpget', 'snmpbulkwalk']
    print("\nSNMP Tools:")
    for tool in tools:
        result = subprocess.run(['which', tool], capture_output=True, text=True)
        if result.returncode == 0:
            print(f"  ✓ {tool}: {result.stdout.strip()}")
        else:
            print(f"  ✗ {tool}: Not found")

def test_python_packages():
    """Test if Python packages are installed"""
    packages = [
        ('pysnmp', 'SNMP library'),
        ('routeros_api', 'MikroTik API'),
        ('paramiko', 'SSH library'),
        ('tabulate', 'Table formatting'),
        ('colorama', 'Colored output'),
    ]
    
    print("\nPython Packages:")
    for package, description in packages:
        try:
            __import__(package)
            print(f"  ✓ {package} ({description})")
        except ImportError:
            print(f"  ✗ {package} ({description}) - NOT INSTALLED")

def test_network_connectivity():
    """Test basic network connectivity"""
    import os
    router_ip = os.environ.get('ROUTER_IP', '10.99.99.99')
    
    print(f"\nNetwork Connectivity to {router_ip}:")
    
    # Test ping
    result = subprocess.run(['ping', '-c', '1', '-W', '2', router_ip], 
                          capture_output=True, text=True)
    if result.returncode == 0:
        print(f"  ✓ Ping successful")
    else:
        print(f"  ✗ Ping failed")
    
    # Test SNMP port
    import socket
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(3)
    try:
        sock.sendto(b'', (router_ip, 161))
        sock.recvfrom(1024)
        print(f"  ✓ SNMP port 161 reachable")
    except:
        print(f"  ✗ SNMP port 161 not reachable")
    finally:
        sock.close()

def test_snmp_query():
    """Test actual SNMP query"""
    router_ip = '10.99.99.99'
    community = 'public'
    
    print(f"\nSNMP Query Test:")
    cmd = ['snmpwalk', '-v2c', '-c', community, router_ip, '1.3.6.1.2.1.1.5.0']
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
    
    if result.returncode == 0 and result.stdout:
        print(f"  ✓ SNMP query successful")
        print(f"  Response: {result.stdout.strip()}")
    else:
        print(f"  ✗ SNMP query failed")
        if result.stderr:
            print(f"  Error: {result.stderr.strip()}")

def main():
    print("="*60)
    print(" MIKROTIK MONITORING SETUP TEST")
    print("="*60)
    
    test_python()
    test_snmp_tools()
    test_python_packages()
    test_network_connectivity()
    test_snmp_query()
    
    print("\n" + "="*60)
    print(" Setup test complete")
    print("="*60)

if __name__ == "__main__":
    main()
