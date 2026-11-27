#!/usr/bin/env python3
"""
Network Monitor - Checks OLTs and their associated Mikrotik routers
Outputs JSON with persistent state management
"""

import json
import subprocess
import asyncio
from datetime import datetime
from typing import Dict, List, Tuple, Optional
import re
import sys
import os
import time

# File paths
CONFIG_FILE = 'config.json'
REPORT_FILE = 'monitoring_report.json'
STATE_FILE = 'last_successful.json'
LOG_FILE = 'monitoring_log.txt'
BOARD_CONFIG_FILE = 'board_config.json'

# Name mappings for special cases
NAME_MAPPING = {
    "scheme2 zte olt": "HQ",
    "scheme 2 zte olt": "HQ",
    "scheme2": "HQ",
    "scheme 2": "HQ"
}

def load_config():
    """Load config.json"""
    with open(CONFIG_FILE, 'r') as f:
        return json.load(f)

def load_state():
    """Load last successful state"""
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, 'r') as f:
                return json.load(f)
        except:
            return {}
    return {}

def save_state(state):
    """Save last successful state"""
    with open(STATE_FILE, 'w') as f:
        json.dump(state, f, indent=2)

def load_board_config():
    """Load board configuration"""
    if os.path.exists(BOARD_CONFIG_FILE):
        try:
            with open(BOARD_CONFIG_FILE, 'r') as f:
                return json.load(f)
        except:
            return {}
    return {}

def get_boards_in_use(bts_name: str) -> Optional[List[int]]:
    """Get list of boards in use for a BTS"""
    board_config = load_board_config()
    
    # Check if BTS is in config
    if bts_name in board_config:
        return board_config[bts_name]
    
    # If not in config, return None (show all boards)
    return None

def get_router_ip(olt_ip: str) -> str:
    """Convert OLT IP to router IP (change last octet to .1)"""
    try:
        parts = olt_ip.split('.')
        parts[-1] = '1'
        return '.'.join(parts)
    except:
        return olt_ip

def clean_bts_name(name: str) -> str:
    """Remove 'ZTE OLT' and extra spaces from BTS name"""
    # Remove common suffixes
    name = re.sub(r'\s*ZTE\s*OLT\s*$', '', name, flags=re.IGNORECASE)
    name = re.sub(r'\s*OLT\s*$', '', name, flags=re.IGNORECASE)
    name = re.sub(r'\s*ZTE\s*$', '', name, flags=re.IGNORECASE)
    # Remove extra spaces
    name = ' '.join(name.split())
    name = name.strip()
    
    # Check name mapping
    name_lower = name.lower()
    if name_lower in NAME_MAPPING:
        return NAME_MAPPING[name_lower]
    
    return name

def parse_port(port_string: str) -> Dict:
    """Parse port string like "7/14" to board and port numbers"""
    board = 0
    port = 0
    
    try:
        if '/' in port_string:
            parts = port_string.split('/')
            board = int(parts[0].strip())
            port = int(parts[1].strip())
        else:
            # Handle single number if needed
            port = int(port_string.strip())
    except:
        # If parsing fails, keep original as string
        board = 0
        port = 0
    
    return {
        "board": board,
        "port": port,
        "port_display": f"Board {board} Port {port}" if board > 0 else port_string
    }

def parse_olt_output(output: str, bts_name: str = None) -> Dict:
    """Parse OLT output to extract ports and status"""
    ports = []
    olt_type = ""
    
    # Get boards in use for filtering
    boards_in_use = get_boards_in_use(bts_name) if bts_name else None
    
    # Extract OLT type
    type_match = re.search(r'OLT Type:\s*(\w+)', output)
    if type_match:
        olt_type = type_match.group(1)
    
    # Parse port information from table
    lines = output.split('\n')
    in_table = False
    
    for line in lines:
        # Detect table header
        if 'SLOT/PORT' in line and 'TYPE' in line and 'STATUS' in line:
            in_table = True
            continue
        
        # Skip separator lines
        if in_table and '---' in line:
            continue
        
        if in_table and line.strip() and 'Summary' not in line:
            # Parse port line
            parts = line.split('|')
            if len(parts) >= 4:
                port_string = parts[0].strip()
                port_type = parts[1].strip()
                status = parts[2].strip()
                description = parts[3].strip() if len(parts) > 3 else ""
                
                # Parse port number
                port_info = parse_port(port_string)
                board_num = port_info["board"]
                
                # Filter by boards in use
                if boards_in_use is not None and board_num not in boards_in_use:
                    continue  # Skip this port if board is not in use
                
                # Clean description/area
                area = description if description not in ['--', ''] else "Unknown"
                
                ports.append({
                    "board": port_info["board"],
                    "port": port_info["port"],
                    "port_display": port_info["port_display"],
                    "type": port_type,
                    "status": status,
                    "area": area,
                    "description": description
                })
        
        if 'Summary' in line:
            in_table = False
    
    # Sort ports by board and port number
    ports.sort(key=lambda x: (x["board"], x["port"]))
    
    return {
        "type": olt_type,
        "ports": ports
    }

def parse_router_output(output: str) -> Dict:
    """Parse router output to extract link information"""
    link = ""
    rx_rate = ""
    
    # Extract link information
    for line in output.split('\n'):
        if 'currently running on' in line:
            # Extract link from quotes
            match = re.search(r'"([^"]+)"', line)
            if match:
                link = match.group(1)
            # Also extract interface
            match = re.search(r'from\s+"([^"]+)"', line)
            if match:
                link = f"{link} from {match.group(1)}"
        
        if 'RX Rate:' in line:
            match = re.search(r'RX Rate:\s*([\d.]+)\s*(\w+/s)', line)
            if match:
                rx_rate = f"{match.group(1)} {match.group(2)}"
    
    return {
        "link": link,
        "rx_rate": rx_rate
    }

async def ping_ip(ip: str, timeout: int = 10) -> bool:
    """Ping an IP address to check if it's reachable"""
    try:
        process = await asyncio.create_subprocess_exec(
            'ping', '-c', '1', '-W', str(timeout), ip,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )
        
        await asyncio.wait_for(process.communicate(), timeout=timeout + 5)
        
        return process.returncode == 0
    except:
        return False

async def run_command(cmd: List[str], timeout: int = 120) -> Tuple[bool, str, str]:
    """Run a command asynchronously with timeout"""
    try:
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )
        
        stdout, stderr = await asyncio.wait_for(
            process.communicate(),
            timeout=timeout
        )
        
        return (
            process.returncode == 0,
            stdout.decode().strip() if stdout else "",
            stderr.decode().strip() if stderr else ""
        )
    except asyncio.TimeoutError:
        process.kill()
        await process.wait()
        return False, "", f"Timeout after {timeout} seconds"
    except Exception as e:
        return False, "", str(e)

async def check_olt(ip: str) -> Tuple[bool, str]:
    """Check OLT using snmp/olt_snmp.py"""
    success, stdout, stderr = await run_command(
        [sys.executable, 'snmp/olt_snmp.py', ip], 
        timeout=120
    )
    return success, stdout if success else stderr

async def check_router(ip: str) -> Tuple[bool, str]:
    """Check Mikrotik router using snmp/config_manager.py"""
    success, stdout, stderr = await run_command(
        [sys.executable, 'snmp/config_manager.py', '--link', ip], 
        timeout=120
    )
    return success, stdout if success else stderr

async def process_olt_location(name: str, ip: str, previous_state: Optional[Dict], olt_reachable: bool):
    """Process a location with OLT check"""
    router_ip = get_router_ip(ip)
    clean_name = clean_bts_name(name)
    
    # Initialize result structure
    result = {
        "name": clean_name,
        "olt": {
            "status": "DOWN",
            "last_successful": None,
            "type": "",
            "ports": []
        },
        "router": {
            "status": "DOWN",
            "last_successful": None,
            "link": "",
            "rx_rate": ""
        }
    }
    
    # Check OLT if reachable
    if olt_reachable:
        olt_success, olt_output = await check_olt(ip)
        
        if olt_success:
            # Parse and use new data with board filtering
            olt_data = parse_olt_output(olt_output, clean_name)
            result["olt"].update({
                "status": "UP",
                "last_successful": datetime.now().isoformat(),
                "type": olt_data["type"],
                "ports": olt_data["ports"]
            })
        else:
            # Use previous state if available
            prev_olt = previous_state.get("olt") if previous_state else None
            if prev_olt and isinstance(prev_olt, dict) and prev_olt.get("status") == "UP":
                result["olt"] = prev_olt.copy()
                result["olt"]["status"] = "STALE"
                result["olt"]["error"] = "Check failed, showing last known data"
            else:
                result["olt"]["status"] = "DOWN"
                result["olt"]["error"] = "OLT check failed"
    else:
        result["olt"]["status"] = "DOWN"
        result["olt"]["error"] = "OLT unreachable (ping failed)"
    
    # Check router
    router_success, router_output = await check_router(router_ip)
    
    if router_success:
        router_data = parse_router_output(router_output)
        result["router"].update({
            "status": "UP",
            "last_successful": datetime.now().isoformat(),
            "link": router_data["link"],
            "rx_rate": router_data["rx_rate"]
        })
    else:
        # Use previous state if available
        prev_router = previous_state.get("router") if previous_state else None
        if prev_router and isinstance(prev_router, dict) and prev_router.get("status") == "UP":
            result["router"] = prev_router.copy()
            result["router"]["status"] = "STALE"
            result["router"]["error"] = "Check failed, showing last known data"
        else:
            result["router"]["status"] = "DOWN"
            result["router"]["error"] = "Router check failed"
    
    return result

async def process_router_only_location(name: str, ip: str, previous_state: Optional[Dict]):
    """Process a location with router-only check (cdata/selenium)"""
    router_ip = get_router_ip(ip)
    
    result = {
        "name": clean_bts_name(name),
        "olt": None,  # No OLT for these
        "router": {
            "status": "DOWN",
            "last_successful": None,
            "link": "",
            "rx_rate": ""
        }
    }
    
    # Check router
    router_success, router_output = await check_router(router_ip)
    
    if router_success:
        router_data = parse_router_output(router_output)
        result["router"].update({
            "status": "UP",
            "last_successful": datetime.now().isoformat(),
            "link": router_data["link"],
            "rx_rate": router_data["rx_rate"]
        })
    else:
        # Use previous state if available
        prev_router = previous_state.get("router") if previous_state else None
        if prev_router and isinstance(prev_router, dict) and prev_router.get("status") == "UP":
            result["router"] = prev_router.copy()
            result["router"]["status"] = "STALE"
            result["router"]["error"] = "Check failed, showing last known data"
        else:
            result["router"]["status"] = "DOWN"
            result["router"]["error"] = "Router unreachable or check failed"
    
    return result

async def run_monitoring_cycle():
    """Run a single monitoring cycle"""
    # Load config and state
    config = load_config()
    previous_state = load_state()
    previous_bts = previous_state.get("bts_list", [])
    
    # Create lookup for previous state
    prev_lookup = {}
    for bts in previous_bts:
        if bts and isinstance(bts, dict) and bts.get("name"):
            prev_lookup[bts["name"]] = bts
    
    # Collect all locations
    all_locations = []
    
    # Regular OLTs (check both OLT and router)
    for name, ip in config.get('olt_ips', {}).items():
        all_locations.append({
            'name': name.strip(),
            'ip': ip,
            'check_olt': True
        })
    
    # CData OLTs (check router only)
    for olt_key, olt_data in config.get('cdata_olts', {}).items():
        name = olt_data.get('name', olt_key)
        ip = olt_data.get('ip')
        if ip:
            all_locations.append({
                'name': name.strip(),
                'ip': ip,
                'check_olt': False
            })
    
    # Selenium OLTs (check router only)
    for ip, olt_data in config.get('selenium_olt_ips', {}).items():
        name = olt_data.get('name', ip)
        if name and ip:
            all_locations.append({
                'name': name.strip(),
                'ip': ip,
                'check_olt': False
            })
    
    print(f"\n🔄 Starting monitoring cycle at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"   Found {len(all_locations)} locations to check")
    
    # Ping all OLT IPs first
    print("   Pinging OLTs...")
    ping_tasks = []
    for loc in all_locations:
        if loc['check_olt']:
            ping_tasks.append(ping_ip(loc['ip']))
        else:
            ping_tasks.append(asyncio.sleep(0, result=True))
    
    ping_results = await asyncio.gather(*ping_tasks)
    
    # Process locations
    tasks = []
    for i, loc in enumerate(all_locations):
        clean_name = clean_bts_name(loc['name'])
        prev = prev_lookup.get(clean_name)
        
        if loc['check_olt']:
            tasks.append(process_olt_location(loc['name'], loc['ip'], prev, ping_results[i]))
        else:
            tasks.append(process_router_only_location(loc['name'], loc['ip'], prev))
    
    # Run all tasks with progress
    print("   Checking devices...")
    results = []
    for i, task in enumerate(asyncio.as_completed(tasks), 1):
        try:
            result = await task
            results.append(result)
            print(f"   Progress: {i}/{len(tasks)} - {result['name']}")
        except Exception as e:
            print(f"   Error processing task {i}: {e}")
    
    # Sort results by name
    results.sort(key=lambda x: x['name'])
    
    # Build report
    report = {
        "timestamp": datetime.now().isoformat(),
        "cycle_start": datetime.now().isoformat(),
        "total_bts": len(results),
        "bts_list": results
    }
    
    # Save current report
    with open(REPORT_FILE, 'w') as f:
        json.dump(report, f, indent=2)
    
    # Update state with successful results
    new_state = {"bts_list": []}
    for result in results:
        state_entry = {
            "name": result["name"],
            "olt": None,
            "router": None
        }
        
        # Only save OLT state if it was successful
        if result.get("olt") and isinstance(result["olt"], dict) and result["olt"]["status"] == "UP":
            state_entry["olt"] = result["olt"].copy()
            # Remove error field if present
            state_entry["olt"].pop("error", None)
        
        # Only save router state if it was successful
        if result.get("router") and isinstance(result["router"], dict) and result["router"]["status"] == "UP":
            state_entry["router"] = result["router"].copy()
            # Remove error field if present
            state_entry["router"].pop("error", None)
        
        new_state["bts_list"].append(state_entry)
    
    save_state(new_state)
    
    # Save to log (append)
    with open(LOG_FILE, 'a') as f:
        f.write(f"\n{'='*80}\n")
        f.write(f"Cycle completed: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"Total BTS: {len(results)}\n")
        f.write(f"OLTs UP: {sum(1 for r in results if r.get('olt') and isinstance(r['olt'], dict) and r['olt']['status'] == 'UP')}\n")
        f.write(f"Routers UP: {sum(1 for r in results if r.get('router') and isinstance(r['router'], dict) and r['router']['status'] == 'UP')}\n")
        f.write(f"{'='*80}\n")
    
    # Print summary
    olt_up = sum(1 for r in results if r.get('olt') and isinstance(r['olt'], dict) and r['olt']['status'] == 'UP')
    router_up = sum(1 for r in results if r.get('router') and isinstance(r['router'], dict) and r['router']['status'] == 'UP')
    
    print(f"\n✅ Cycle completed at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"   OLTs UP: {olt_up}/{sum(1 for r in results if r.get('olt'))}")
    print(f"   Routers UP: {router_up}/{len(results)}")
    print(f"   Report saved to: {REPORT_FILE}")
    
    return True

async def main():
    """Main loop - runs monitoring every minute"""
    print("=" * 80)
    print("NETWORK MONITOR - Continuous Monitoring")
    print("Checks run every 60 seconds")
    print("Press Ctrl+C to stop")
    print("=" * 80)
    
    try:
        while True:
            start_time = time.time()
            
            # Run monitoring cycle
            await run_monitoring_cycle()
            
            # Calculate wait time
            elapsed_time = time.time() - start_time
            wait_time = max(0, 60 - elapsed_time)
            
            if wait_time > 0:
                print(f"\n⏰ Next check in {wait_time:.0f} seconds...")
                await asyncio.sleep(wait_time)
            else:
                print(f"\n⏰ Check took {elapsed_time:.0f} seconds. Starting next check immediately...")
    
    except KeyboardInterrupt:
        print("\n\n🛑 Monitoring stopped by user")
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(main())
