#!/usr/bin/env python3
"""
MikroTik Interface Lister
Simple script to list all interfaces from a router via SNMP
"""

import subprocess
import sys
import time
from datetime import datetime

# ---------- CONFIGURATION ----------
SNMP_COMMUNITY = "public"
SNMP_TIMEOUT = 60  # 60 seconds timeout
# ------------------------------------

def snmp_walk(router_ip, oid, timeout=60):
    """SNMP Walk with configurable timeout"""
    cmd = [
        'snmpwalk',
        '-v2c',
        '-c', SNMP_COMMUNITY,
        '-t', str(timeout),
        '-r', '1',
        router_ip,
        oid
    ]
    try:
        print(f"  Walking {oid} (timeout: {timeout}s)...")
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

def snmp_get(router_ip, oid, timeout=60):
    """SNMP Get with configurable timeout"""
    cmd = [
        'snmpget',
        '-v2c',
        '-c', SNMP_COMMUNITY,
        '-t', str(timeout),
        '-r', '1',
        router_ip,
        oid
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 10)
        if result.returncode == 0:
            return result.stdout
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

def get_system_name(router_ip):
    """Get system name"""
    print(f"\nGetting system name...")
    output = snmp_get(router_ip, '1.3.6.1.2.1.1.5.0', timeout=10)
    name = parse_value(output)
    return name if name else "Unknown"

def list_all_interfaces(router_ip):
    """List all interfaces from router"""
    print(f"\n{'='*80}")
    print(f" LISTING ALL INTERFACES FROM {router_ip}")
    print(f"{'='*80}")
    
    # Get system name
    system_name = get_system_name(router_ip)
    print(f"System: {system_name}")
    
    # Try different methods to get interfaces
    methods = [
        {
            'name': 'Standard IF-MIB (ifDescr)',
            'oid': '1.3.6.1.2.1.2.2.1.2',
            'type': 'walk'
        },
        {
            'name': 'IF-MIB Extended (ifName)',
            'oid': '1.3.6.1.2.1.31.1.1.1.1',
            'type': 'walk'
        },
        {
            'name': 'IF-MIB Alias',
            'oid': '1.3.6.1.2.1.31.1.1.1.18',
            'type': 'walk'
        },
    ]
    
    interfaces = {}
    
    for method in methods:
        print(f"\n--- Trying: {method['name']} ---")
        
        if method['type'] == 'walk':
            output = snmp_walk(router_ip, method['oid'], timeout=30)
        else:
            output = snmp_get(router_ip, method['oid'])
        
        if not output:
            print(f"  No data from {method['name']}")
            continue
        
        lines = output.split('\n')
        print(f"  Found {len(lines)} entries")
        
        for line in lines[:10]:  # Show first 10 entries
            if line.strip():
                print(f"    {line.strip()}")
        
        # Parse interfaces
        if method['name'] == 'Standard IF-MIB (ifDescr)':
            for line in lines:
                if '=' not in line:
                    continue
                oid_part = line.split('=')[0].strip()
                ifindex = oid_part.split('.')[-1]
                name = parse_value(line)
                if name:
                    interfaces[ifindex] = {'name': name}
    
    # If we have interfaces, get details
    if interfaces:
        print(f"\n{'='*80}")
        print(f" FOUND {len(interfaces)} INTERFACES")
        print(f"{'='*80}")
        print(f"\n{'Index':<12} {'Name':<30} {'Type':<12} {'Status':<8} {'Speed':<12} {'MAC':<20} {'Comment':<20}")
        print("-"*120)
        
        for ifindex, iface in interfaces.items():
            name = iface.get('name', 'Unknown')
            
            # Get interface details
            type_output = snmp_get(router_ip, f'1.3.6.1.2.1.2.2.1.3.{ifindex}', timeout=10)
            iface_type = parse_value(type_output) or 'Unknown'
            
            status_output = snmp_get(router_ip, f'1.3.6.1.2.1.2.2.1.8.{ifindex}', timeout=10)
            status_val = parse_value(status_output) or '2'
            status = "UP" if status_val == '1' else "DOWN"
            
            speed_output = snmp_get(router_ip, f'1.3.6.1.2.1.2.2.1.5.{ifindex}', timeout=10)
            speed = parse_value(speed_output) or '0'
            
            mac_output = snmp_get(router_ip, f'1.3.6.1.2.1.2.2.1.6.{ifindex}', timeout=10)
            mac = parse_value(mac_output) or ''
            
            comment_output = snmp_get(router_ip, f'1.3.6.1.2.1.31.1.1.1.18.{ifindex}', timeout=10)
            comment = parse_value(comment_output) or ''
            
            # Format speed
            try:
                speed_val = int(speed)
                if speed_val == 0:
                    speed_str = "Auto"
                elif speed_val >= 10**9:
                    speed_str = f"{speed_val/10**9:.1f} Gbps"
                elif speed_val >= 10**6:
                    speed_str = f"{speed_val/10**6:.0f} Mbps"
                else:
                    speed_str = f"{speed_val/10**3:.0f} Kbps"
            except:
                speed_str = speed
            
            # Map type number to name
            type_map = {
                '6': 'Ethernet',
                '7': 'Ethernet',
                '23': 'PPP',
                '24': 'Loopback',
                '53': 'VLAN',
                '135': 'L2TP',
                '136': 'VLAN',
                '161': 'Ethernet',
            }
            type_name = type_map.get(iface_type, f'Type-{iface_type}')
            
            print(f"{ifindex:<12} {name:<30} {type_name:<12} {status:<8} {speed_str:<12} {mac:<20} {comment:<20}")
    else:
        print("\n✗ No interfaces found")
        print("\nTrying alternative approach...")
        
        # Try to walk specific OIDs
        print("\nTesting individual OIDs...")
        test_oids = [
            ('1.3.6.1.2.1.2.2.1.2.1', 'Interface 1 name'),
            ('1.3.6.1.2.1.2.2.1.2.2', 'Interface 2 name'),
            ('1.3.6.1.2.1.2.2.1.2.3', 'Interface 3 name'),
            ('1.3.6.1.2.1.2.2.1.2.56', 'Interface 56 name (ether1)'),
        ]
        
        for oid, desc in test_oids:
            output = snmp_get(router_ip, oid, timeout=10)
            if output:
                print(f"  {desc}: {output.strip()}")
            else:
                print(f"  {desc}: No response")

def main():
    """Main entry point"""
    if len(sys.argv) < 2:
        print("Usage: python3 list_interfaces.py <router_ip>")
        print("Example: python3 list_interfaces.py 192.168.36.1")
        sys.exit(1)
    
    router_ip = sys.argv[1]
    
    print("="*80)
    print(" MIKROTIK INTERFACE LISTER")
    print("="*80)
    print(f" Router: {router_ip}")
    print(f" Community: {SNMP_COMMUNITY}")
    print("="*80)
    
    try:
        list_all_interfaces(router_ip)
    except KeyboardInterrupt:
        print("\n\n[EXIT] Stopped by user")
    except Exception as e:
        print(f"\n[ERROR] {e}")

if __name__ == "__main__":
    main()
