#!/usr/bin/env python3
"""
ZTE C320 OLT Port Monitor
Uses telnet to extract SNMP community, then walks SNMP to get port status.
C320 uses IF-NAME directly (e.g., gpon_1/1/1) instead of complex index decoding.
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

def parse_c320_port(if_name: str) -> Optional[Dict]:
    """
    Parse C320 interface name to get port info.
    Format: gpon_1/1/1 or gei_1/4/1
    
    Returns:
        Dictionary with port details or None if not a PON port
    """
    try:
        # Match patterns like gpon_1/1/1 or epon_1/2/3
        match = re.match(r'(gpon|epon|gei)_(\d+)/(\d+)/(\d+)', if_name.lower())
        if not match:
            return None
        
        port_type = match.group(1)
        shelf = int(match.group(2))
        slot = int(match.group(3))
        port = int(match.group(4))
        
        # Filter for PON ports only (exclude GEI uplink ports)
        if port_type in ['gpon', 'epon']:
            return {
                "type": port_type,
                "shelf": shelf,
                "slot": slot,
                "port": port,
                "location": f"{shelf}/{slot}/{port}"
            }
        
        return None
        
    except Exception:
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
    for _ in range(50):
        chunk = await reader.read(1024)
        if chunk:
            data += chunk
        if PROMPT in data or "ZXAN>" in data or "ZXAN#" in data:
            break
        await asyncio.sleep(0.1)
    # Clean echoes
    lines = data.splitlines()
    lines = [line for line in lines if line.strip() and command not in line and PROMPT not in line]
    return "\n".join(lines)

async def extract_snmp_community(olt_ip: str, username: str = USERNAME, password: str = PASSWORD) -> Optional[str]:
    """Extract SNMP community string from OLT via Telnet."""
    try:
        reader, writer = await telnet_connect(olt_ip, username, password)
        snmp_output = await send_command(reader, writer, "show snmp config")
        writer.close()
        
        if not snmp_output:
            return None
        
        # Parse community strings
        communities = []
        for line in snmp_output.splitlines():
            if 'community' in line.lower():
                match = re.search(r'community\s+(\S+)', line, re.IGNORECASE)
                if match:
                    community = match.group(1)
                    if community.lower() not in ['view', 'allview', 'ro', 'rw', 'snmp', 'server']:
                        communities.append(community)
        
        return communities[0] if communities else None
            
    except Exception as e:
        print(f"Telnet error: {e}")
        return None

async def get_c320_pon_ports(olt_ip: str, community: str, snmp_port: int = 161, 
                             timeout: float = 3.0, retries: int = 2) -> List[Dict]:
    """
    Get all PON ports from C320 OLT.
    C320 uses IF-NAME for port identification (e.g., gpon_1/1/1).
    """
    snmp_engine = SnmpEngine()
    transport = await UdpTransportTarget.create((olt_ip, snmp_port), timeout=timeout, retries=retries)
    community_data = CommunityData(community, mpModel=1)
    
    pon_ports = []
    
    # Walk interface names to find PON ports
    async for errInd, errStat, _, varBinds in walk_cmd(
        snmp_engine, community_data, transport, ContextData(),
        ObjectType(ObjectIdentity(OID_IF_NAME)), lexicographicMode=False
    ):
        if errInd or errStat:
            raise Exception(f"SNMP Walk Error: {errInd or errStat}")
            
        for varBind in varBinds:
            # Extract interface index from OID
            idx_str = str(varBind[0]).split('.')[-1]
            try:
                if_idx = int(idx_str)
            except:
                continue
            
            # Get interface name
            if_name = str(varBind[1]) if varBind[1] else ""
            
            # Parse port info from name
            port_info = parse_c320_port(if_name)
            if not port_info:
                continue
            
            # Query Operational Status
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
            
            # Query Description/Alias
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

async def get_c320_ports(olt_ip: str, username: str = USERNAME, password: str = PASSWORD) -> List[Dict]:
    """
    Get PON ports from C320 OLT.
    Extracts SNMP community via Telnet, then queries via SNMP.
    """
    # Extract SNMP community via Telnet
    community = await extract_snmp_community(olt_ip, username, password)
    
    if not community:
        raise Exception("Could not extract SNMP community")
    
    # Query PON ports via SNMP
    ports = await get_c320_pon_ports(olt_ip, community)
    
    return ports

def format_ports_output(ports: List[Dict]) -> str:
    """Format ports as text output."""
    if not ports:
        return "No PON ports found."
    
    lines = []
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
        print("Usage: python c320_olt.py <OLT_IP> [USERNAME] [PASSWORD]")
        print("Example: python c320_olt.py 192.168.34.12")
        print("         python c320_olt.py 192.168.34.12 admin admin123")
        sys.exit(1)
    
    olt_ip = sys.argv[1]
    username = sys.argv[2] if len(sys.argv) > 2 else USERNAME
    password = sys.argv[3] if len(sys.argv) > 3 else PASSWORD
    
    try:
        print(f"[*] Querying C320 OLT at {olt_ip}...")
        print()
        
        # Get ports
        ports = await get_c320_ports(olt_ip, username, password)
        
        # Print results
        print(format_ports_output(ports))
        
        # Summary
        up_count = sum(1 for p in ports if p['status'] == 'UP')
        down_count = sum(1 for p in ports if p['status'] == 'DOWN')
        
        print(f"\n[*] Summary: {len(ports)} total ports, {up_count} UP, {down_count} DOWN")
        
    except KeyboardInterrupt:
        print("\nInterrupted by user")
        sys.exit(1)
    except Exception as e:
        print(f"Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    asyncio.run(main())
