#!/usr/bin/env python3
"""
MINITRON Lookup Module - All API functions importable
Supports: lookup, initial_report, cpe_ip, onu_traffic, onu_scan, onu_wifi, onu_change_wifi
"""

import sys
import os
import json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import minitron_client

minitron_client.load_port_analysis_db()

def _auto_load_token():
    if not minitron_client.API_TOKEN:
        token_file = os.path.expanduser("~/.minitron_token")
        if os.path.exists(token_file):
            with open(token_file, 'r') as f:
                minitron_client.API_TOKEN = f.read().strip()

# ============ LOOKUP (Diagnostic) ============
def lookup(username):
    """
    Full diagnostic lookup. Returns formatted 5-section report:
    Report, Network Analysis, Port Analysis, Details, Action Item.
    """
    _auto_load_token()
    if not minitron_client.API_TOKEN:
        return "❌ No API token configured. Run minitron_client.py once to set it."
    account_only = False
    search_name = username
    if '/' in username:
        parts = username.rsplit('/', 1)
        search_name = parts[0]
        if parts[1].lower() == 'status':
            account_only = True
    result = minitron_client.search_username(search_name)
    if not result:
        return "❌ No results found or error occurred."
    return minitron_client.format_response(result, account_only)

# ============ CPE IP ============
def get_cpe_ip(username):
    """
    Get just the CPE IP address for a username.
    
    Returns (string):
    "102.22.221.43"
    Or "N/A" if not found
    Or "❌ No API token configured"
    Or "❌ No results found"
    """
    _auto_load_token()
    if not minitron_client.API_TOKEN:
        return "❌ No API token configured"
    result = minitron_client.search_username(username)
    if not result:
        return "❌ No results found"
    network = result.get('network_analysis')
    diam_data = network.get('diameter_data', {}) if network else {}
    return diam_data.get('cpe_ip', 'N/A')

def get_client_details(username):
    """
    Get key client details in one dict.
    
    Returns (dict):
    {
        "username": "john_doe",
        "cpe_ip": "102.22.221.43",
        "service_plan": "FiberMax Home",
        "mac_address": "f8:6e:ee:f0:9d:80",
        "nas_bts": "SouthernView",
        "last_logoff": "2026-09-06 10:06:03",
        "expiry_date": "2026-09-06",
        "ping_reachable": true,
        "phone": "08012345678",
        "address": "123 Main Street"
    }
    """
    _auto_load_token()
    if not minitron_client.API_TOKEN:
        return {"error": "No API token configured"}
    result = minitron_client.search_username(username)
    if not result:
        return {"error": "No results found"}
    
    network = result.get('network_analysis')
    diam_data = network.get('diameter_data', {}) if network else {}
    
    return {
        "username": diam_data.get('username', username),
        "cpe_ip": diam_data.get('cpe_ip', 'N/A'),
        "service_plan": diam_data.get('service_plan', 'N/A'),
        "mac_address": diam_data.get('mac_address', 'N/A'),
        "nas_bts": diam_data.get('nas_bts', 'N/A'),
        "last_logoff": diam_data.get('last_logoff', 'N/A'),
        "expiry_date": diam_data.get('expiry_date', 'N/A'),
        "ping_reachable": diam_data.get('ping_reachable', False),
        "phone": diam_data.get('phone', 'N/A'),
        "address": diam_data.get('address', 'N/A'),
    }

# ============ INITIAL REPORT ============
def initial_report(username):
    """Structured initial report with name, device, status, account details."""
    _auto_load_token()
    if not minitron_client.API_TOKEN:
        return "❌ No API token configured."
    result = minitron_client.search_username(username)
    if not result:
        return "❌ No results found or error occurred."
    return minitron_client.generate_initial_report(result)

# ============ ONU EXTRACT ============
def onu_extract(username):
    """Extract ONU device information. Returns dict."""
    _auto_load_token()
    if not minitron_client.API_TOKEN:
        return {"error": "No API token configured"}
    result = minitron_client.search_username(username)
    if not result:
        return {"error": "No results found"}
    return minitron_client.extract_onu_info(result)

# ============ TRAFFIC ============
def onu_traffic(username):
    """Single traffic snapshot. Returns dict."""
    _auto_load_token()
    if not minitron_client.API_TOKEN:
        return {"success": False, "error": "No API token configured"}
    return minitron_client.get_traffic(username)

def onu_traffic_stream(username):
    """60-second traffic stream (all samples at once). Returns dict."""
    _auto_load_token()
    if not minitron_client.API_TOKEN:
        return {"success": False, "error": "No API token configured"}
    return minitron_client.get_traffic_stream(username)

def onu_traffic_live(username, duration=60):
    """Live traffic - prints each sample. Returns dict."""
    _auto_load_token()
    if not minitron_client.API_TOKEN:
        return {"success": False, "error": "No API token configured"}
    minitron_client.display_traffic_live(username, duration)
    return {"success": True, "message": "Live traffic complete"}

# ============ ONU SCAN ============
def onu_scan(username):
    """Scan devices connected to client's router. Returns dict."""
    _auto_load_token()
    if not minitron_client.API_TOKEN:
        return {"success": False, "error": "No API token configured"}
    return minitron_client.onu_scan(username)

# ============ ONU WIFI ============
def onu_wifi(username):
    """Get WiFi settings from client's router. Returns dict."""
    _auto_load_token()
    if not minitron_client.API_TOKEN:
        return {"success": False, "error": "No API token configured"}
    return minitron_client.onu_wifi(username)

# ============ ONU CHANGE WIFI ============
def onu_change_wifi(username, new_ssid=None, new_password=None):
    """Change WiFi SSID/password on client's router. Returns dict."""
    _auto_load_token()
    if not minitron_client.API_TOKEN:
        return {"success": False, "error": "No API token configured"}
    return minitron_client.onu_change_wifi(username, new_ssid, new_password)

# ============ ACCOUNT STATUS ============
def account_status(username):
    """Get account status only (no diagnostic). Returns string."""
    return lookup(f"{username}/status")

# ============ SERVER SWITCH ============
def switch_server(server_name):
    """Switch between API servers. server_name: 'cloud' or 'lan'"""
    if server_name in minitron_client.API_SERVERS:
        minitron_client.CURRENT_SERVER = server_name
        return {"success": True, "server": server_name, "url": minitron_client.get_api_url()}
    return {"success": False, "error": f"Invalid server. Use {list(minitron_client.API_SERVERS.keys())}"}

def get_current_server():
    """Get current server name and URL."""
    return {"server": minitron_client.CURRENT_SERVER, "url": minitron_client.get_api_url()}

# ============ CLI ============
if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage:")
        print("  python minitron_lookup.py <username>              - Full diagnostic")
        print("  python minitron_lookup.py <username>/report       - Initial report")
        print("  python minitron_lookup.py <username>/status       - Account status")
        print("  python minitron_lookup.py <username>/cpe          - CPE IP only")
        print("  python minitron_lookup.py <username>/extract      - ONU device info")
        print("  python minitron_lookup.py <username>/traffic      - Traffic snapshot")
        print("  python minitron_lookup.py <username>/stream       - 60s traffic stream")
        print("  python minitron_lookup.py <username>/live         - Live traffic")
        print("  python minitron_lookup.py <username>/scan         - Scan router devices")
        print("  python minitron_lookup.py <username>/wifi         - Get WiFi settings")
        print("  python minitron_lookup.py <username>/wifi/change  - Change WiFi")
        print()
        print("Import usage:")
        print("  from minitron_lookup import lookup, get_cpe_ip, get_client_details, onu_traffic, onu_scan, onu_wifi, onu_change_wifi")
        sys.exit(0)
    
    arg = sys.argv[1]
    
    if arg.endswith('/report'):
        print(initial_report(arg[:-7]))
    elif arg.endswith('/status'):
        print(account_status(arg[:-7]))
    elif arg.endswith('/cpe'):
        print(get_cpe_ip(arg[:-4]))
    elif arg.endswith('/live'):
        onu_traffic_live(arg[:-5])
    elif arg.endswith('/stream'):
        result = onu_traffic_stream(arg[:-7])
        print(json.dumps(result, indent=2, default=str))
    elif arg.endswith('/traffic'):
        result = onu_traffic(arg[:-8])
        print(json.dumps(result, indent=2, default=str))
    elif arg.endswith('/extract'):
        result = onu_extract(arg[:-8])
        print(json.dumps(result, indent=2, default=str))
    elif arg.endswith('/wifi/change'):
        username = arg[:-12]
        ssid = input("New SSID (blank to skip): ").strip() or None
        pw = input("New Password (blank to skip): ").strip() or None
        result = onu_change_wifi(username, ssid, pw)
        print(json.dumps(result, indent=2, default=str))
    elif arg.endswith('/wifi'):
        result = onu_wifi(arg[:-5])
        print(json.dumps(result, indent=2, default=str))
    elif arg.endswith('/scan'):
        result = onu_scan(arg[:-5])
        print(json.dumps(result, indent=2, default=str))
    else:
        print(lookup(arg))
