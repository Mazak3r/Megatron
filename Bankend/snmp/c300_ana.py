#!/usr/bin/env python3
"""
ZTE C300 OLT Analyzer - Diagnostic Tool
Shows raw SNMP data to verify port decoding is correct.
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
OID_IF_NAME = ".1.3.6.1.2.1.31.1.1.1.1"        # Interface Name
OID_IF_DESCR = ".1.3.6.1.2.1.2.2.1.2"          # Interface Description
OID_IF_OPER_STATUS = ".1.3.6.1.2.1.2.2.1.8"    # 1=UP, 2=DOWN
OID_IF_ALIAS = ".1.3.6.1.2.1.31.1.1.1.18"      # Interface Description/Alias

# Telnet Configuration
TELNET_PORT = 23
USERNAME = "admin"
PASSWORD = "anakin1234"
PROMPT = "ZXAN#"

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
    print(f"[*] Connecting to {olt_ip} via Telnet...")
    
    try:
        reader, writer = await telnet_connect(olt_ip, username, password)
        snmp_output = await send_command(reader, writer, "show snmp config")
        writer.close()
        
        if not snmp_output:
            return None
        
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

async def get_all_interfaces(olt_ip: str, community: str):
    """Walk ALL interfaces and show complete raw data."""
    snmp_engine = SnmpEngine()
    transport = await UdpTransportTarget.create((olt_ip, 161), timeout=3.0, retries=2)
    community_data = CommunityData(community, mpModel=1)
    
    print(f"\n[*] Walking ALL interfaces on {olt_ip}...")
    print("="*140)
    print(f"{'IF-INDEX':<12} | {'IF-NAME':<25} | {'IF-DESCR':<25} | {'STATUS':<8} | {'ALIAS'}")
    print("="*140)
    
    interfaces = []
    
    # Walk interface names
    async for errInd, errStat, _, varBinds in walk_cmd(
        snmp_engine, community_data, transport, ContextData(),
        ObjectType(ObjectIdentity(OID_IF_NAME)), lexicographicMode=False
    ):
        if errInd or errStat:
            print(f"SNMP Walk Error: {errInd or errStat}")
            return interfaces
            
        for varBind in varBinds:
            idx_str = str(varBind[0]).split('.')[-1]
            try:
                if_idx = int(idx_str)
            except:
                continue
            
            if_name = str(varBind[1]) if varBind[1] else ""
            
            # Get description
            error_indication, error_status, _, desc_binds = await get_cmd(
                snmp_engine, community_data, transport, ContextData(),
                ObjectType(ObjectIdentity(f"{OID_IF_DESCR}.{if_idx}"))
            )
            desc = str(desc_binds[0][1]) if desc_binds and desc_binds[0][1] else ""
            
            # Get status
            error_indication, error_status, _, status_binds = await get_cmd(
                snmp_engine, community_data, transport, ContextData(),
                ObjectType(ObjectIdentity(f"{OID_IF_OPER_STATUS}.{if_idx}"))
            )
            status = "UP" if status_binds and status_binds[0][1] == 1 else "DOWN"
            
            # Get alias
            error_indication, error_status, _, alias_binds = await get_cmd(
                snmp_engine, community_data, transport, ContextData(),
                ObjectType(ObjectIdentity(f"{OID_IF_ALIAS}.{if_idx}"))
            )
            alias = str(alias_binds[0][1]).strip() if alias_binds and alias_binds[0][1] else ""
            
            print(f"{if_idx:<12} | {if_name:<25} | {desc:<25} | {status:<8} | {alias}")
            
            interfaces.append({
                "if_index": if_idx,
                "if_name": if_name,
                "if_descr": desc,
                "status": status,
                "alias": alias
            })
    
    print("="*140)
    print(f"Total interfaces: {len(interfaces)}")
    
    return interfaces

async def analyze_patterns(interfaces: List[Dict]):
    """Analyze interface index patterns."""
    if not interfaces:
        return
    
    print("\n" + "="*80)
    print("INTERFACE INDEX ANALYSIS")
    print("="*80)
    
    # Sort by index
    interfaces.sort(key=lambda x: x["if_index"])
    
    # Show index range
    min_idx = interfaces[0]["if_index"]
    max_idx = interfaces[-1]["if_index"]
    print(f"Index range: {min_idx} - {max_idx}")
    print(f"Total interfaces: {len(interfaces)}")
    
    # Identify potential PON ports
    print("\n" + "-"*80)
    print("POTENTIAL PON PORTS (gpon/epon in name):")
    print("-"*80)
    
    pon_ports = []
    non_pon = []
    
    for iface in interfaces:
        combined = f"{iface['if_name']} {iface['if_descr']}".lower()
        if 'gpon' in combined or 'epon' in combined or 'pon' in combined:
            pon_ports.append(iface)
        else:
            non_pon.append(iface)
    
    print(f"PON ports: {len(pon_ports)}")
    print(f"Non-PON ports: {len(non_pon)}")
    
    # Show PON ports
    if pon_ports:
        print("\nPON Ports:")
        for iface in pon_ports[:20]:  # Show first 20
            print(f"  {iface['if_index']}: {iface['if_name']} - {iface['if_descr']}")
        if len(pon_ports) > 20:
            print(f"  ... and {len(pon_ports) - 20} more")
    
    # Show non-PON ports
    if non_pon:
        print("\nNon-PON Ports:")
        for iface in non_pon:
            print(f"  {iface['if_index']}: {iface['if_name']} - {iface['if_descr']}")
    
    # Analyze index differences
    print("\n" + "-"*80)
    print("INDEX PATTERN ANALYSIS:")
    print("-"*80)
    
    # Group consecutive indices
    groups = []
    current_group = [interfaces[0]]
    
    for i in range(1, len(interfaces)):
        if interfaces[i]["if_index"] - interfaces[i-1]["if_index"] == 1:
            current_group.append(interfaces[i])
        else:
            groups.append(current_group)
            current_group = [interfaces[i]]
    groups.append(current_group)
    
    print(f"Found {len(groups)} groups of consecutive indices:")
    for i, group in enumerate(groups):
        start = group[0]["if_index"]
        end = group[-1]["if_index"]
        size = len(group)
        sample_name = group[0]["if_name"]
        print(f"  Group {i+1}: {start} - {end} ({size} interfaces) - Example: {sample_name}")
    
    # Try different decoding methods
    print("\n" + "-"*80)
    print("DECODING ATTEMPTS:")
    print("-"*80)
    
    if pon_ports:
        print("\nFirst 5 PON ports with different decoding methods:")
        for iface in pon_ports[:5]:
            idx = iface["if_index"]
            print(f"\n  IF-Index: {idx}")
            print(f"  IF-Name: {iface['if_name']}")
            
            # Method 1: C300 current method
            base_idx = 285279233
            if idx >= base_idx:
                offset = idx - base_idx
                slot_offset = offset // 256
                port = (offset % 256) + 1
                slot_map = {0: 4, 1: 5, 2: 6, 3: 7, 4: 8, 5: 9, 6: 10, 7: 11,
                           8: 12, 9: 13, 10: 14, 11: 15, 12: 16, 13: 17, 14: 18, 15: 19}
                slot = slot_map.get(slot_offset, slot_offset + 4)
                print(f"  Method 1 (Current): Slot {slot}, Port {port}")
            
            # Method 2: Simple bit shifting
            slot_2 = (idx >> 16) & 0xFF
            port_2 = (idx >> 8) & 0xFF
            print(f"  Method 2 (Bit-shift): Slot {slot_2}, Port {port_2}")
            
            # Method 3: Modulo 256
            slot_3 = idx // 256
            port_3 = idx % 256
            print(f"  Method 3 (Modulo): Slot {slot_3}, Port {port_3}")

async def main():
    if len(sys.argv) < 2:
        print("Usage: python c300_analyzer.py <OLT_IP> [USERNAME] [PASSWORD]")
        print("Example: python c300_analyzer.py 10.99.99.992")
        sys.exit(1)
    
    olt_ip = sys.argv[1]
    username = sys.argv[2] if len(sys.argv) > 2 else USERNAME
    password = sys.argv[3] if len(sys.argv) > 3 else PASSWORD
    
    print("="*80)
    print(f"C300 OLT ANALYZER - {olt_ip}")
    print("="*80)
    
    # Get SNMP community
    community = await extract_snmp_community(olt_ip, username, password)
    
    if not community:
        print("[!] Could not extract SNMP community")
        return
    
    print(f"[+] SNMP Community: {community}")
    
    # Get all interfaces
    interfaces = await get_all_interfaces(olt_ip, community)
    
    # Analyze patterns
    await analyze_patterns(interfaces)
    
    print("\n" + "="*80)
    print("ANALYSIS COMPLETE")
    print("="*80)

if __name__ == "__main__":
    asyncio.run(main())
