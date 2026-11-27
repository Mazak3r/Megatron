#!/usr/bin/env python3
"""
ZTE OLT Port Monitor
Reads OLT configurations from a JSON file and queries port status.
Provides three output modes: up ports, down ports, or all ports.
"""

import asyncio
import sys
import json
import os
import argparse
from typing import Dict, List, Optional
from datetime import datetime

# Import the OLT audit functions
from olt_snmp import get_olt_ports

# Hardcoded config file path
CONFIG_PATH = "/home/mazakar/minitron_backup_2026-07-26_23-48-38/config.json"  # <-- CHANGE THIS TO YOUR PATH

def load_config(config_path: str = CONFIG_PATH) -> Dict:
    """Load configuration from JSON file."""
    try:
        with open(config_path, 'r') as f:
            config = json.load(f)
        return config
    except FileNotFoundError:
        print(f"[!] Config file not found: {config_path}")
        sys.exit(1)
    except json.JSONDecodeError as e:
        print(f"[!] Invalid JSON in config file: {e}")
        sys.exit(1)

def get_zte_olts(config: Dict) -> Dict:
    """Extract ZTE OLTs from config."""
    if "olt_ips" not in config:
        print("[!] No 'olt_ips' section found in config")
        return {}
    
    return config["olt_ips"]

def get_telnet_credentials(config: Dict) -> Dict:
    """Extract Telnet credentials from config."""
    # Try different credential locations
    if "telnet_credentials" in config:
        return config["telnet_credentials"]
    elif "credentials" in config and "telnet" in config["credentials"]:
        return config["credentials"]["telnet"]
    else:
        # Default credentials
        return {"username": "admin", "password": "admin123"}

def display_ports(ports: List[Dict], title: str = "Ports", filter_status: Optional[str] = None):
    """Display ports with optional filtering."""
    if filter_status:
        filtered_ports = [p for p in ports if p['status'].upper() == filter_status.upper()]
    else:
        filtered_ports = ports
    
    if not filtered_ports:
        print(f"\n{'='*70}")
        print(f"{title}: No ports found")
        print(f"{'='*70}")
        return
    
    print(f"\n{'='*70}")
    print(f"{title} ({len(filtered_ports)} ports)")
    print(f"{'='*70}")
    print(f"{'SLOT/PORT':<10} | {'STATUS':<8} | {'DESCRIPTION'}")
    print("-"*70)
    
    for port in filtered_ports:
        slot_port = f"{port['slot']}/{port['port']}"
        status = port['status']
        description = port['description'] or "--"
        print(f"{slot_port:<10} | {status:<8} | {description}")
    
    print(f"{'='*70}")

async def check_olt(olt_name: str, olt_ip: str, credentials: Dict) -> Dict:
    """Check a single OLT and return results."""
    username = credentials.get("username", "admin")
    password = credentials.get("password", "admin123")
    
    print(f"\n[*] Checking {olt_name} ({olt_ip})...")
    
    try:
        # Get ports using the imported function
        ports = await get_olt_ports(olt_ip, username, password)
        
        # Count statuses
        up_ports = [p for p in ports if p['status'] == 'UP']
        down_ports = [p for p in ports if p['status'] == 'DOWN']
        
        return {
            "success": True,
            "name": olt_name,
            "ip": olt_ip,
            "ports": ports,
            "total": len(ports),
            "up": len(up_ports),
            "down": len(down_ports)
        }
        
    except Exception as e:
        print(f"[!] Error checking {olt_name}: {e}")
        return {
            "success": False,
            "name": olt_name,
            "ip": olt_ip,
            "error": str(e),
            "ports": [],
            "total": 0,
            "up": 0,
            "down": 0
        }

async def check_all_olts(config: Dict, filter_status: Optional[str] = None):
    """Check all ZTE OLTs in config."""
    olts = get_zte_olts(config)
    credentials = get_telnet_credentials(config)
    
    if not olts:
        print("[!] No ZTE OLTs found in config")
        return
    
    print("="*70)
    print("ZTE OLT PORT MONITOR")
    print("="*70)
    print(f"Total OLTs to check: {len(olts)}")
    print(f"Filter: {filter_status if filter_status else 'ALL'}")
    print(f"Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("="*70)
    
    all_results = []
    
    for olt_name, olt_ip in olts.items():
        result = await check_olt(olt_name, olt_ip, credentials)
        all_results.append(result)
        
        if result["success"]:
            # Display ports based on filter
            if filter_status:
                display_ports(result["ports"], 
                            f"{olt_name} - {filter_status.upper()} Ports", 
                            filter_status)
            else:
                display_ports(result["ports"], 
                            f"{olt_name} - All Ports")
            
            # Show summary
            print(f"Summary: {result['total']} total | {result['up']} UP | {result['down']} DOWN")
    
    # Final summary
    print("\n" + "="*70)
    print("OVERALL SUMMARY")
    print("="*70)
    
    total_ports = sum(r['total'] for r in all_results)
    total_up = sum(r['up'] for r in all_results)
    total_down = sum(r['down'] for r in all_results)
    success_count = sum(1 for r in all_results if r['success'])
    
    print(f"OLTs Checked: {success_count}/{len(all_results)}")
    print(f"Total Ports: {total_ports}")
    print(f"UP Ports: {total_up}")
    print(f"DOWN Ports: {total_down}")
    print("="*70)
    
    return all_results

async def check_specific_olt(config: Dict, olt_name_or_ip: str, filter_status: Optional[str] = None):
    """Check a specific OLT by name or IP."""
    olts = get_zte_olts(config)
    credentials = get_telnet_credentials(config)
    
    # Find the OLT
    target_olt = None
    target_ip = None
    
    for name, ip in olts.items():
        if name.lower() == olt_name_or_ip.lower() or ip == olt_name_or_ip:
            target_olt = name
            target_ip = ip
            break
    
    if not target_olt:
        print(f"[!] OLT '{olt_name_or_ip}' not found in config")
        print(f"[*] Available OLTs:")
        for name, ip in olts.items():
            print(f"    {name}: {ip}")
        return
    
    print("="*70)
    print("ZTE OLT PORT MONITOR - SINGLE OLT")
    print("="*70)
    print(f"OLT: {target_olt} ({target_ip})")
    print(f"Filter: {filter_status if filter_status else 'ALL'}")
    print("="*70)
    
    result = await check_olt(target_olt, target_ip, credentials)
    
    if result["success"]:
        if filter_status:
            display_ports(result["ports"], 
                        f"{filter_status.upper()} Ports", 
                        filter_status)
        else:
            display_ports(result["ports"], "All Ports")
        
        print(f"\nSummary: {result['total']} total | {result['up']} UP | {result['down']} DOWN")
    
    return result

async def main():
    """Main function with argument parsing."""
    parser = argparse.ArgumentParser(
        description="ZTE OLT Port Monitor - Check port status on ZTE OLTs"
    )
    
    parser.add_argument(
        "--olt", "-o",
        help="Check specific OLT by name or IP"
    )
    
    parser.add_argument(
        "--status", "-s",
        choices=["up", "down", "all"],
        default="all",
        help="Filter by status (up, down, or all)"
    )
    
    parser.add_argument(
        "--list", "-l",
        action="store_true",
        help="List all configured OLTs and exit"
    )
    
    args = parser.parse_args()
    
    # Load config from hardcoded path
    config = load_config()
    
    # List OLTs if requested
    if args.list:
        olts = get_zte_olts(config)
        print("\nConfigured ZTE OLTs:")
        print("-" * 40)
        for name, ip in olts.items():
            print(f"  {name}: {ip}")
        print("-" * 40)
        return
    
    # Determine filter status
    filter_status = None if args.status == "all" else args.status.upper()
    
    # Check OLTs
    if args.olt:
        await check_specific_olt(config, args.olt, filter_status)
    else:
        await check_all_olts(config, filter_status)

if __name__ == "__main__":
    asyncio.run(main())
