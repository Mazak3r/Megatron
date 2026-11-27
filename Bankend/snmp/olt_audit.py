#!/usr/bin/env python3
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
OID_IF_DESCR = ".1.3.6.1.2.1.2.2.1.2"            # Interface Name
OID_IF_OPER_STATUS = ".1.3.6.1.2.1.2.2.1.8"    # 1=UP, 2=DOWN
OID_IF_ALIAS = ".1.3.6.1.2.1.31.1.1.1.18"      # Interface Description/Alias

# Telnet Configuration
TELNET_PORT = 23
USERNAME = "admin"
PASSWORD = "anakin1234"
PROMPT = "ZXAN#"

def decode_zte_port(if_index: int) -> Optional[str]:
    """Decode ZTE OLT interface index to physical slot/port."""
    try:
        idx = int(if_index)
        base_idx = 285279233
        
        if idx < base_idx:
            return None
            
        offset = idx - base_idx
        slot_offset = offset // 256
        port = (offset % 256) + 1
        
        slot_map = {
            0: 4, 1: 5, 2: 6, 3: 7, 4: 8, 5: 9, 6: 10, 7: 11,
            8: 12, 9: 13, 10: 14, 11: 15, 12: 16, 13: 17, 14: 18, 15: 19
        }
        
        slot = slot_map.get(slot_offset)
        if slot is None or port < 1 or port > 16:
            return None
            
        return f"1/{slot}/{port}"
    except Exception:
        return None

def safe_int(val) -> Optional[int]:
    """Safely convert value to integer."""
    try:
        return int(val)
    except (ValueError, TypeError):
        return None

# ---------------- TELNET FUNCTIONS ----------------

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
            
    except Exception:
        return None

# ---------------- SNMP FUNCTIONS ----------------

async def get_pon_ports(olt_ip: str, community: str, snmp_port: int = 161, 
                        timeout: float = 3.0, retries: int = 2) -> List[Dict]:
    """Get all PON ports status from a ZTE OLT device."""
    snmp_engine = SnmpEngine()
    transport = await UdpTransportTarget.create((olt_ip, snmp_port), timeout=timeout, retries=retries)
    community_data = CommunityData(community, mpModel=1)
    
    pon_ports = []
    
    # Walk interface descriptions to find PON ports
    async for errInd, errStat, _, varBinds in walk_cmd(
        snmp_engine, community_data, transport, ContextData(),
        ObjectType(ObjectIdentity(OID_IF_DESCR)), lexicographicMode=False
    ):
        if errInd or errStat:
            raise Exception(f"SNMP Walk Error: {errInd or errStat}")
            
        for varBind in varBinds:
            idx_str = str(varBind[0]).split('.')[-1]
            if_idx = safe_int(idx_str)
            
            if if_idx:
                location = decode_zte_port(if_idx)
                if location:
                    parts = location.split('/')
                    shelf = int(parts[0])
                    slot = int(parts[1])
                    port = int(parts[2])
                    
                    # Query Operational Status
                    error_indication, error_status, _, stat_binds = await get_cmd(
                        snmp_engine, community_data, transport, ContextData(),
                        ObjectType(ObjectIdentity(f"{OID_IF_OPER_STATUS}.{if_idx}"))
                    )
                    
                    if error_indication or error_status:
                        status = "ERROR"
                    else:
                        oper_raw = safe_int(stat_binds[0][1]) if stat_binds else None
                        status = "UP" if oper_raw == 1 else "DOWN" if oper_raw == 2 else "UNKNOWN"
                    
                    # Query Description
                    error_indication, error_status, _, alias_binds = await get_cmd(
                        snmp_engine, community_data, transport, ContextData(),
                        ObjectType(ObjectIdentity(f"{OID_IF_ALIAS}.{if_idx}"))
                    )
                    
                    if error_indication or error_status:
                        description = ""
                    else:
                        description = str(alias_binds[0][1]).strip() if alias_binds and alias_binds[0][1] else ""
                    
                    pon_ports.append({
                        "slot": slot,
                        "port": port,
                        "status": status,
                        "description": description
                    })
    
    # Sort by slot and port
    pon_ports.sort(key=lambda x: (x["slot"], x["port"]))
    
    return pon_ports

# ---------------- MAIN FUNCTION ----------------

async def get_olt_ports(olt_ip: str, username: str = USERNAME, password: str = PASSWORD) -> List[Dict]:
    """
    Get PON ports from OLT. Extracts SNMP community via Telnet, then queries via SNMP.
    
    Args:
        olt_ip: IP address of the OLT
        username: Telnet username
        password: Telnet password
        
    Returns:
        List of dictionaries with port information
    """
    # Extract SNMP community via Telnet
    community = await extract_snmp_community(olt_ip, username, password)
    
    if not community:
        raise Exception("Could not extract SNMP community")
    
    # Query PON ports via SNMP
    ports = await get_pon_ports(olt_ip, community)
    
    return ports

def format_ports_output(ports: List[Dict]) -> str:
    """Format ports as simple text output."""
    if not ports:
        return "No PON ports found."
    
    lines = []
    lines.append(f"{'SLOT/PORT':<12} | {'STATUS':<6} | DESCRIPTION")
    lines.append("-" * 70)
    
    for port_info in ports:
        slot_port = f"{port_info['slot']}/{port_info['port']}"
        status = port_info['status']
        description = port_info['description'] or "--"
        lines.append(f"{slot_port:<12} | {status:<6} | {description}")
    
    return "\n".join(lines)

async def main():
    """Main function for command-line usage."""
    if len(sys.argv) < 2:
        print("Usage: python olt_audit.py <OLT_IP> [USERNAME] [PASSWORD] [COMMUNITY]")
        print("Examples:")
        print("  python olt_audit.py 10.99.99.992")
        print("  python olt_audit.py 10.99.99.992 admin admin123")
        print("  python olt_audit.py 10.99.99.992 admin admin123 MyCommunity")
        sys.exit(1)
    
    olt_ip = sys.argv[1]
    username = sys.argv[2] if len(sys.argv) > 2 else USERNAME
    password = sys.argv[3] if len(sys.argv) > 3 else PASSWORD
    manual_community = sys.argv[4] if len(sys.argv) > 4 else None
    
    try:
        if manual_community:
            # Use provided community directly
            ports = await get_pon_ports(olt_ip, manual_community)
        else:
            # Extract community via telnet then query
            ports = await get_olt_ports(olt_ip, username, password)
        
        # Print just the ports
        print(format_ports_output(ports))
            
    except KeyboardInterrupt:
        print("\nInterrupted by user")
        sys.exit(1)
    except Exception as e:
        print(f"Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    asyncio.run(main())
