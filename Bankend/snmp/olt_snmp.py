#!/usr/bin/env python3
"""
ZTE OLT Port Monitor - Universal (C300 & C320)
Auto-detects OLT type and handles both EPON and GPON ports.
Uses IF-NAME parsing for both C300 and C320.
"""

import asyncio
import sys
import re
import telnetlib3
from typing import Dict, List, Optional
from pysnmp.hlapi.v3arch.asyncio import (
    SnmpEngine,
    CommunityData,
    UdpTransportTarget,
    ContextData,
    ObjectType,
    ObjectIdentity,
    walk_cmd,
    get_cmd
)

# Standard MIB-II OIDs
OID_IF_NAME = ".1.3.6.1.2.1.31.1.1.1.1"        # Interface Name (contains actual port name)
OID_IF_DESCR = ".1.3.6.1.2.1.2.2.1.2"          # Interface Description
OID_IF_OPER_STATUS = ".1.3.6.1.2.1.2.2.1.8"    # 1=UP, 2=DOWN
OID_IF_ALIAS = ".1.3.6.1.2.1.31.1.1.1.18"      # Interface Description/Alias

# Telnet Configuration
TELNET_PORT = 23
USERNAME = "admin"
PASSWORD = "anakin1234"
PROMPT = "ZXAN#"

# SNMP Configuration
SNMP_TIMEOUT = 60  # 60 seconds timeout
SNMP_RETRIES = 3   # Number of retries

def parse_pon_port(if_name: str) -> Optional[Dict]:
    """
    Parse PON port from interface name.
    Handles both GPON and EPON.
    Format: gpon_1/4/1 or epon_1/3/1
    """
    try:
        # Match patterns like gpon_1/1/1 or epon_1/2/3
        match = re.match(r'(gpon|epon)_(\d+)/(\d+)/(\d+)', if_name.lower())
        if not match:
            return None
        
        port_type = match.group(1)
        shelf = int(match.group(2))
        slot = int(match.group(3))
        port = int(match.group(4))
        
        return {
            "type": port_type,
            "shelf": shelf,
            "slot": slot,
            "port": port,
            "location": f"{shelf}/{slot}/{port}"
        }
    except Exception:
        return None

def safe_int(val) -> Optional[int]:
    """Safely convert value to integer."""
    try:
        return int(val)
    except (ValueError, TypeError):
        return None

async def telnet_connect(olt_ip: str, username: str = USERNAME, password: str = PASSWORD):
    """Connect to OLT via Telnet"""
    reader, writer = await telnetlib3.open_connection(
        host=olt_ip, port=TELNET_PORT, shell=None
    )

    # Login sequence
    writer.write(username + "\n")
    await asyncio.sleep(0.5)
    writer.write(password + "\n")
    await asyncio.sleep(1)

    # Wait for prompt
    while True:
        chunk = await reader.read(1024)
        if "ZXAN>" in chunk or PROMPT in chunk or "ZXAN#" in chunk:
            break

    # Disable paging
    writer.write("terminal length 0\n")
    await asyncio.sleep(1)
    return reader, writer

async def send_command(reader, writer, command):
    """Send command and read output until prompt"""
    writer.write(command + "\n")
    await asyncio.sleep(0.5)
    data = ""
    for _ in range(100):  # Increased for longer commands
        chunk = await reader.read(1024)
        if chunk:
            data += chunk
        if PROMPT in data or "ZXAN>" in data or "ZXAN#" in data:
            break
        await asyncio.sleep(0.2)
    # Clean echoes
    lines = data.splitlines()
    lines = [line for line in lines if line.strip() and command not in line and PROMPT not in line]
    return "\n".join(lines)

async def get_olt_info(olt_ip: str, username: str = USERNAME, password: str = PASSWORD) -> Dict:
    """
    Extract both SNMP community and OLT type in one Telnet session.
    """
    print(f"[*] Connecting to {olt_ip} via Telnet...")
    
    try:
        reader, writer = await telnet_connect(olt_ip, username, password)
        
        # Step 1: Get system-group to detect OLT type
        print("[*] Detecting OLT type...")
        system_output = await send_command(reader, writer, "show system-group")
        
        olt_type = "Unknown"
        match = re.search(r'System Description:\s*(C\d{3})', system_output, re.IGNORECASE)
        if match:
            olt_type = match.group(1).upper()
            print(f"[+] Detected OLT type: {olt_type}")
        else:
            match = re.search(r'\b(C\d{3})\b', system_output, re.IGNORECASE)
            if match:
                olt_type = match.group(1).upper()
                print(f"[+] Detected OLT type: {olt_type}")
            else:
                print(f"[!] Could not detect OLT type from system-group")
        
        # Step 2: Get SNMP community
        print("[*] Extracting SNMP community...")
        snmp_output = await send_command(reader, writer, "show snmp config")
        
        community = None
        if snmp_output:
            communities = []
            for line in snmp_output.splitlines():
                if 'community' in line.lower():
                    match = re.search(r'community\s+(\S+)', line, re.IGNORECASE)
                    if match:
                        comm = match.group(1)
                        if comm.lower() not in ['view', 'allview', 'ro', 'rw', 'snmp', 'server']:
                            communities.append(comm)
            
            if communities:
                community = communities[0]
                print(f"[+] Found SNMP community: {community}")
            else:
                print("[!] No community found in SNMP config output")
        else:
            print("[!] Empty output from SNMP config command")
        
        writer.close()
        
        return {
            "olt_type": olt_type,
            "community": community
        }
        
    except Exception as e:
        print(f"[!] Telnet error: {e}")
        return {
            "olt_type": "Unknown",
            "community": None
        }

async def get_pon_ports(olt_ip: str, community: str, snmp_port: int = 161, 
                        timeout: float = SNMP_TIMEOUT, retries: int = SNMP_RETRIES) -> List[Dict]:
    """
    Get all PON ports (GPON and EPON) from OLT using IF-NAME.
    Works for both C300 and C320.
    
    Args:
        timeout: SNMP timeout in seconds (default: 60 seconds)
        retries: Number of SNMP retries (default: 3)
    """
    snmp_engine = SnmpEngine()
    transport = await UdpTransportTarget.create((olt_ip, snmp_port), timeout=timeout, retries=retries)
    community_data = CommunityData(community, mpModel=1)
    
    pon_ports = []
    
    print(f"[*] Querying PON ports via SNMP (timeout: {timeout}s, retries: {retries})...")
    
    # Walk interface names to find PON ports
    async for errInd, errStat, _, varBinds in walk_cmd(
        snmp_engine, community_data, transport, ContextData(),
        ObjectType(ObjectIdentity(OID_IF_NAME)), lexicographicMode=False
    ):
        if errInd or errStat:
            raise Exception(f"SNMP Walk Error: {errInd or errStat}")
            
        for varBind in varBinds:
            idx_str = str(varBind[0]).split('.')[-1]
            try:
                if_idx = int(idx_str)
            except:
                continue
            
            if_name = str(varBind[1]) if varBind[1] else ""
            
            # Parse port info from name (handles both gpon and epon)
            port_info = parse_pon_port(if_name)
            if not port_info:
                continue
            
            # Query Operational Status with increased timeout
            error_indication, error_status, _, stat_binds = await get_cmd(
                snmp_engine, community_data, transport, ContextData(),
                ObjectType(ObjectIdentity(f"{OID_IF_OPER_STATUS}.{if_idx}"))
            )
            
            if error_indication or error_status:
                status = "ERROR"
            else:
                try:
                    oper_raw = int(stat_binds[0][1]) if stat_binds else None
                    status = "UP" if oper_raw == 1 else "DOWN" if oper_raw == 2 else "UNKNOWN"
                except:
                    status = "UNKNOWN"
            
            # Query Description/Alias with increased timeout
            error_indication, error_status, _, alias_binds = await get_cmd(
                snmp_engine, community_data, transport, ContextData(),
                ObjectType(ObjectIdentity(f"{OID_IF_ALIAS}.{if_idx}"))
            )
            
            if error_indication or error_status:
                description = ""
            else:
                description = str(alias_binds[0][1]).strip() if alias_binds and alias_binds[0][1] else ""
            
            # If no alias, try interface description
            if not description:
                error_indication, error_status, _, desc_binds = await get_cmd(
                    snmp_engine, community_data, transport, ContextData(),
                    ObjectType(ObjectIdentity(f"{OID_IF_DESCR}.{if_idx}"))
                )
                if not error_indication and not error_status and desc_binds:
                    description = str(desc_binds[0][1]).strip() if desc_binds[0][1] else ""
            
            pon_ports.append({
                "if_index": if_idx,
                "type": port_info["type"],
                "shelf": port_info["shelf"],
                "slot": port_info["slot"],
                "port": port_info["port"],
                "location": port_info["location"],
                "status": status,
                "description": description
            })
    
    # Sort by slot and port
    pon_ports.sort(key=lambda x: (x["slot"], x["port"]))
    
    return pon_ports

async def get_olt_ports(olt_ip: str, username: str = USERNAME, password: str = PASSWORD) -> Dict:
    """
    Get PON ports from any ZTE OLT. Auto-detects type and extracts community.
    """
    # Step 1: Get OLT info (type and community) in one Telnet session
    olt_info = await get_olt_info(olt_ip, username, password)
    
    olt_type = olt_info["olt_type"]
    community = olt_info["community"]
    
    if not community:
        raise Exception("Could not extract SNMP community")
    
    # Step 2: Get PON ports using IF-NAME (works for both C300 and C320)
    print(f"\n[*] Querying PON ports via SNMP for {olt_type}...")
    ports = await get_pon_ports(olt_ip, community)
    
    return {
        "olt_ip": olt_ip,
        "olt_type": olt_type,
        "community": community,
        "ports": ports
    }

def format_ports_output(result: Dict, filter_type: Optional[str] = None) -> str:
    """Format ports as text output with optional type filtering."""
    ports = result["ports"]
    
    if filter_type:
        ports = [p for p in ports if p["type"] == filter_type.lower()]
    
    if not ports:
        return f"No {filter_type.upper() if filter_type else 'PON'} ports found."
    
    lines = []
    lines.append(f"OLT IP: {result['olt_ip']}")
    lines.append(f"OLT Type: {result['olt_type']}")
    lines.append("-" * 70)
    lines.append(f"{'SLOT/PORT':<10} | {'TYPE':<6} | {'STATUS':<6} | DESCRIPTION")
    lines.append("-" * 70)
    
    for port_info in ports:
        slot_port = f"{port_info['slot']}/{port_info['port']}"
        port_type = port_info['type'].upper()
        status = port_info['status']
        description = port_info['description'] or "--"
        lines.append(f"{slot_port:<10} | {port_type:<6} | {status:<6} | {description}")
    
    return "\n".join(lines)

async def main():
    """Main function for command-line usage."""
    if len(sys.argv) < 2:
        print("Usage: python olt_snmp.py <OLT_IP> [USERNAME] [PASSWORD] [--type gpon|epon|all]")
        print("Examples:")
        print("  python olt_snmp.py 10.99.99.992")
        print("  python olt_snmp.py 10.99.99.992 admin admin123")
        print("  python olt_snmp.py 10.99.99.992 --type gpon")
        print("  python olt_snmp.py 10.99.99.992 --type epon")
        print("  python olt_snmp.py 10.99.99.992 --type all")
        sys.exit(1)
    
    olt_ip = sys.argv[1]
    
    # Parse arguments more flexibly
    username = USERNAME
    password = PASSWORD
    filter_type = None
    
    i = 2
    while i < len(sys.argv):
        if sys.argv[i] == "--type":
            if i + 1 < len(sys.argv):
                filter_type = sys.argv[i + 1].lower()
                if filter_type == "all":
                    filter_type = None
                i += 2
            else:
                i += 1
        elif i == 2 and len(sys.argv) > 3:
            # Positional username and password
            username = sys.argv[2]
            password = sys.argv[3]
            i += 2
        else:
            i += 1
    
    try:
        # Get OLT ports
        result = await get_olt_ports(olt_ip, username, password)
        
        # Print results
        print()
        print(format_ports_output(result, filter_type))
        
        # Summary
        ports = result["ports"]
        if filter_type:
            ports = [p for p in ports if p["type"] == filter_type]
        
        up_count = sum(1 for p in ports if p['status'] == 'UP')
        down_count = sum(1 for p in ports if p['status'] == 'DOWN')
        
        gpon_count = sum(1 for p in ports if p['type'] == 'gpon')
        epon_count = sum(1 for p in ports if p['type'] == 'epon')
        
        print(f"\n[*] Summary: {len(ports)} total ports ({gpon_count} GPON, {epon_count} EPON)")
        print(f"    {up_count} UP, {down_count} DOWN")
        
    except KeyboardInterrupt:
        print("\nInterrupted by user")
        sys.exit(1)
    except Exception as e:
        print(f"Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    asyncio.run(main())
