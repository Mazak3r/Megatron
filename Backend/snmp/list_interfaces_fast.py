#!/usr/bin/env python3
"""
MikroTik Interface Lister - Bulk Walk Version
Faster interface listing using snmpbulkwalk
"""

import subprocess
import sys
import time

SNMP_COMMUNITY = "public"

def snmpbulkwalk(router_ip, oid, timeout=30):
    """SNMP Bulk Walk - faster than regular walk"""
    cmd = [
        'snmpbulkwalk',
        '-v2c',
        '-c', SNMP_COMMUNITY,
        '-t', str(timeout),
        '-r', '1',
        '-Cn', '50',  # 50 OIDs per request
        router_ip,
        oid
    ]
    try:
        print(f"  Bulk walking {oid}...")
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 10)
        if result.returncode == 0:
            return result.stdout
        else:
            print(f"  Error: {result.stderr}")
            return None
    except subprocess.TimeoutExpired:
        print(f"  Timeout after {timeout}s")
        return None
    except Exception as e:
        print(f"  Error: {e}")
        return None

def parse_value(snmp_output):
    """Extract value from SNMP output"""
    if not snmp_output or '=' not in snmp_output:
        return None
    value_part = snmp_output.split('=', 1)[1].strip()
    if ':' in value_part:
        parts = value_part.split(':', 1)
        if len(parts) == 2:
            value = parts[1].strip()
            if value.startswith('"') and value.endswith('"'):
                value = value[1:-1]
            return value
    return value_part

def quick_list(router_ip):
    """Quick interface list"""
    print(f"\nQuick listing interfaces from {router_ip}...")
    
    # Just get interface names
    output = snmpbulkwalk(router_ip, '1.3.6.1.2.1.2.2.1.2', timeout=15)
    
    if output:
        lines = output.split('\n')
        print(f"\nTotal entries: {len(lines)}")
        print(f"\n{'OID Index':<15} {'Interface Name':<40}")
        print("-"*60)
        
        for line in lines:
            if '=' in line:
                oid_part = line.split('=')[0].strip()
                ifindex = oid_part.split('.')[-1]
                name = parse_value(line)
                if name:
                    print(f"{ifindex:<15} {name:<40}")
    else:
        print("No data received")
        print("\nTrying with longer timeout...")
        output = snmpbulkwalk(router_ip, '1.3.6.1.2.1.2.2.1.2', timeout=60)
        if output:
            lines = output.split('\n')
            print(f"\nTotal entries: {len(lines)}")
            for line in lines[:20]:
                print(line.strip())

def main():
    if len(sys.argv) < 2:
        print("Usage: python3 list_interfaces_fast.py <router_ip>")
        sys.exit(1)
    
    router_ip = sys.argv[1]
    quick_list(router_ip)

if __name__ == "__main__":
    main()
