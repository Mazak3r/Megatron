#!/usr/bin/env python3
"""
MikroTik Interface Monitor Configuration Manager
No OLT config dependency - works directly with IPs
With 300-second timeout for SNMP operations
"""

import json
import os
import sys
import subprocess
import ipaddress
from datetime import datetime
from pathlib import Path

# ---------- CONFIGURATION ----------
MONITOR_CONFIG_PATH = "monitor_config.json"
SNMP_COMMUNITY = "public"
POLL_INTERVAL = 5
RATE_MULTIPLIER = 10
SNMP_TIMEOUT = 300  # 300 seconds (5 minutes) timeout
# ------------------------------------

class MikroTikMonitorConfig:
    def __init__(self, monitor_config_path=MONITOR_CONFIG_PATH):
        self.monitor_config_path = monitor_config_path
        self.monitor_config = None
        self.routers = []
        
    def load_monitor_config(self):
        """Load monitor configuration"""
        try:
            with open(self.monitor_config_path, 'r') as f:
                self.monitor_config = json.load(f)
                # Ensure routers key exists
                if 'routers' not in self.monitor_config:
                    self.monitor_config['routers'] = {}
        except FileNotFoundError:
            # Create new config with empty routers
            self.monitor_config = {"routers": {}}
        except json.JSONDecodeError:
            print(f"Warning: Invalid JSON in {self.monitor_config_path}, creating new config")
            self.monitor_config = {"routers": {}}
        except Exception as e:
            print(f"Error loading monitor config: {e}")
            self.monitor_config = {"routers": {}}
        return True
    
    def save_monitor_config(self):
        """Save monitor configuration"""
        try:
            # Ensure routers key exists
            if 'routers' not in self.monitor_config:
                self.monitor_config['routers'] = {}
            
            with open(self.monitor_config_path, 'w') as f:
                json.dump(self.monitor_config, f, indent=2)
            print(f"✓ Configuration saved to {self.monitor_config_path}")
            return True
        except Exception as e:
            print(f"Error saving config: {e}")
            return False
    
    def convert_olt_to_router_ip(self, olt_ip):
        """Convert OLT IP .10 to router IP .1"""
        try:
            ip_parts = olt_ip.split('.')
            if len(ip_parts) == 4:
                ip_parts[3] = '1'
                return '.'.join(ip_parts)
        except:
            pass
        return olt_ip
    
    def validate_ip(self, ip):
        """Validate IP address format"""
        try:
            ipaddress.ip_address(ip)
            return True
        except:
            return False
    
    def snmp_walk(self, router_ip, oid):
        """SNMP Walk with 300-second timeout"""
        cmd = [
            'snmpwalk',
            '-v2c',
            '-c', SNMP_COMMUNITY,
            '-t', str(SNMP_TIMEOUT),  # 300 seconds timeout
            '-r', '2',  # 2 retries
            router_ip,
            oid
        ]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=SNMP_TIMEOUT + 30)
            return result.stdout if result.returncode == 0 else None
        except subprocess.TimeoutExpired:
            print(f"  Timeout after {SNMP_TIMEOUT}s walking {oid}")
            return None
        except Exception as e:
            print(f"  Error walking {oid}: {e}")
            return None
    
    def snmp_get(self, router_ip, oid):
        """SNMP Get with 300-second timeout"""
        cmd = [
            'snmpget',
            '-v2c',
            '-c', SNMP_COMMUNITY,
            '-t', str(SNMP_TIMEOUT),  # 300 seconds timeout
            '-r', '2',  # 2 retries
            router_ip,
            oid
        ]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=SNMP_TIMEOUT + 30)
            return result.stdout if result.returncode == 0 else None
        except subprocess.TimeoutExpired:
            print(f"  Timeout after {SNMP_TIMEOUT}s getting {oid}")
            return None
        except Exception as e:
            print(f"  Error getting {oid}: {e}")
            return None
    
    def parse_value(self, output):
        """Parse SNMP value"""
        if not output or '=' not in output:
            return None
        value_part = output.split('=', 1)[1].strip()
        if ':' in value_part:
            parts = value_part.split(':', 1)
            if len(parts) == 2:
                value = parts[1].strip()
                if value.startswith('"') and value.endswith('"'):
                    value = value[1:-1]
                return value
        return value_part
    
    def get_system_name(self, router_ip):
        """Get system name from router"""
        print(f"  Fetching system name from {router_ip}...")
        output = self.snmp_get(router_ip, '1.3.6.1.2.1.1.5.0')
        name = self.parse_value(output)
        if name:
            print(f"  System name: {name}")
        return name if name else router_ip
    
    def get_interfaces(self, router_ip):
        """Get all interfaces from router"""
        interfaces = []
        
        print(f"  Walking interface table on {router_ip}...")
        output = self.snmp_walk(router_ip, '1.3.6.1.2.1.2.2.1.2')
        if not output:
            print(f"  No interface data from {router_ip}")
            return interfaces
        
        lines = output.split('\n')
        print(f"  Found {len(lines)} total interfaces")
        
        ethernet_count = 0
        vlan_count = 0
        
        for line in lines:
            if '=' not in line:
                continue
            
            oid_part = line.split('=')[0].strip()
            ifindex = oid_part.split('.')[-1]
            name = self.parse_value(line)
            
            if name and ('ether' in name.lower() or 'vlan' in name.lower() or 'sfp' in name.lower()):
                # Get details
                print(f"  Fetching details for {name}...")
                
                status = self.parse_value(self.snmp_get(router_ip, f'1.3.6.1.2.1.2.2.1.8.{ifindex}'))
                speed = self.parse_value(self.snmp_get(router_ip, f'1.3.6.1.2.1.2.2.1.5.{ifindex}'))
                comment = self.parse_value(self.snmp_get(router_ip, f'1.3.6.1.2.1.31.1.1.1.18.{ifindex}'))
                
                if 'ether' in name.lower() or 'sfp' in name.lower():
                    iface_type = 'Ethernet'
                    ethernet_count += 1
                elif 'vlan' in name.lower():
                    iface_type = 'VLAN'
                    vlan_count += 1
                else:
                    iface_type = 'Other'
                
                interfaces.append({
                    'index': ifindex,
                    'name': name,
                    'type': iface_type,
                    'status': status if status else '2',
                    'speed': speed if speed else '0',
                    'comment': comment if comment else ''
                })
        
        print(f"  Found {ethernet_count} Ethernet, {vlan_count} VLAN interfaces")
        return interfaces
    
    def get_configured_routers(self):
        """Get list of configured routers"""
        return list(self.monitor_config.get('routers', {}).keys())
    
    def display_configured_routers(self):
        """Display configured routers"""
        routers_config = self.monitor_config.get('routers', {})
        
        if not routers_config:
            print("\nNo routers configured yet!")
            return []
        
        print("\n" + "="*100)
        print(" CONFIGURED ROUTERS")
        print("="*100)
        print(f"\n{'Index':<6} {'Router Name':<30} {'Router IP':<15} {'Interfaces':<12} {'Last Configured':<20}")
        print("-"*100)
        
        router_list = []
        for idx, (router_ip, config) in enumerate(routers_config.items(), 1):
            router_name = config.get('olt_name', config.get('name', router_ip))
            interfaces_count = len(config.get('interfaces', []))
            last_configured = config.get('last_configured', 'Unknown')
            
            print(f"{idx:<6} {router_name:<30} {router_ip:<15} {interfaces_count:<12} {last_configured:<20}")
            router_list.append((router_ip, config))
        
        print("\n" + "="*100)
        return router_list
    
    def configure_router_by_ip(self, router_ip):
        """Configure interfaces for a specific router IP"""
        # Validate IP
        if not self.validate_ip(router_ip):
            print(f"Invalid IP address: {router_ip}")
            return False
        
        # Get system name
        print(f"\nConnecting to {router_ip}...")
        system_name = self.get_system_name(router_ip)
        
        print("\n" + "="*100)
        print(f" CONFIGURING: {system_name} ({router_ip})")
        print("="*100)
        
        # Check if already configured
        if router_ip in self.monitor_config.get('routers', {}):
            print(f"\nThis router is already configured!")
            existing = self.monitor_config['routers'][router_ip]
            print(f"Existing interfaces: {len(existing.get('interfaces', []))}")
            reconfigure = input("Do you want to reconfigure? (y/N): ").strip().lower()
            if reconfigure != 'y':
                print("Keeping existing configuration")
                return True
        
        # Get interfaces
        print("\nFetching interfaces...")
        interfaces = self.get_interfaces(router_ip)
        
        if not interfaces:
            print("No interfaces found!")
            return False
        
        # Display interfaces
        print(f"\n{'Index':<6} {'Name':<25} {'Type':<10} {'Status':<8} {'Comment':<30}")
        print("-"*100)
        
        for idx, iface in enumerate(interfaces, 1):
            status = "UP" if iface['status'] == '1' else "DOWN"
            print(f"{idx:<6} {iface['name']:<25} {iface['type']:<10} {status:<8} {iface['comment']:<30}")
        
        # Select interfaces
        print("\nSelect interfaces to monitor:")
        print("Enter numbers separated by commas (e.g., 1,2,5)")
        print("Or 'all', 'ethernet', 'vlan', or Enter for UP interfaces")
        
        selection = input("> ").strip().lower()
        
        selected_interfaces = []
        
        if not selection:
            # Select UP interfaces
            selected_interfaces = [i for i in interfaces if i['status'] == '1']
        elif selection == 'all':
            selected_interfaces = interfaces
        elif selection == 'ethernet':
            selected_interfaces = [i for i in interfaces if i['type'] == 'Ethernet']
        elif selection == 'vlan':
            selected_interfaces = [i for i in interfaces if i['type'] == 'VLAN']
        else:
            try:
                indices = [int(x.strip()) for x in selection.split(',')]
                selected_interfaces = [interfaces[i-1] for i in indices if 1 <= i <= len(interfaces)]
            except:
                print("Invalid selection")
                return False
        
        if not selected_interfaces:
            print("No interfaces selected")
            return False
        
        # Configure selected interfaces
        configured_interfaces = []
        print("\nSelected interfaces:")
        for iface in selected_interfaces:
            print(f"  - {iface['name']} ({iface['type']})")
            configured_interfaces.append({
                'name': iface['name'],
                'index': iface['index'],
                'type': iface['type'],
                'comment': iface.get('comment', '')
            })
        
        # Save configuration
        if 'routers' not in self.monitor_config:
            self.monitor_config['routers'] = {}
        
        self.monitor_config['routers'][router_ip] = {
            'name': system_name,
            'interfaces': configured_interfaces,
            'last_configured': datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }
        
        self.save_monitor_config()
        print(f"\n✓ Configuration saved for {system_name} ({router_ip})")
        return True
    
    def get_interface_current_rate(self, router_ip, ifindex):
        """Get current RX/TX rate for an interface (2 samples)"""
        import time
        
        # First sample
        rx1 = self.parse_value(self.snmp_get(router_ip, f'1.3.6.1.2.1.2.2.1.10.{ifindex}'))
        tx1 = self.parse_value(self.snmp_get(router_ip, f'1.3.6.1.2.1.2.2.1.16.{ifindex}'))
        
        # Wait 1 second
        time.sleep(1)
        
        # Second sample
        rx2 = self.parse_value(self.snmp_get(router_ip, f'1.3.6.1.2.1.2.2.1.10.{ifindex}'))
        tx2 = self.parse_value(self.snmp_get(router_ip, f'1.3.6.1.2.1.2.2.1.16.{ifindex}'))
        
        try:
            rx1_val = int(rx1) if rx1 else 0
            rx2_val = int(rx2) if rx2 else 0
            tx1_val = int(tx1) if tx1 else 0
            tx2_val = int(tx2) if tx2 else 0
            
            # Calculate rate (bytes per second)
            rx_rate = (rx2_val - rx1_val) * RATE_MULTIPLIER
            tx_rate = (tx2_val - tx1_val) * RATE_MULTIPLIER
            
            return rx_rate, tx_rate
        except:
            return 0, 0
    
    def format_rate(self, bytes_per_sec):
        """Format data rate"""
        if bytes_per_sec > 1024**2:
            return f"{bytes_per_sec/1024**2:.2f} MB/s"
        elif bytes_per_sec > 1024:
            return f"{bytes_per_sec/1024:.2f} KB/s"
        else:
            return f"{bytes_per_sec:.2f} B/s"
    
    def run_general_check(self):
        """Run check on all configured routers and show current rates"""
        routers_config = self.monitor_config.get('routers', {})
        
        if not routers_config:
            print("\nNo routers configured yet!")
            return
        
        print("\n" + "="*100)
        print(" GENERAL CHECK - CURRENT INTERFACE RATES")
        print(f" Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print("="*100)
        
        for router_ip, config in routers_config.items():
            router_name = config.get('name', router_ip)
            interfaces = config.get('interfaces', [])
            
            print(f"\n{'='*100}")
            print(f" Router: {router_name} ({router_ip})")
            print(f"{'='*100}")
            
            if not interfaces:
                print(" No interfaces configured")
                continue
            
            print(f"\n{'Interface':<25} {'Type':<10} {'Status':<8} {'RX Rate':<15} {'TX Rate':<15} {'Comment':<30}")
            print("-"*110)
            
            for iface in interfaces:
                # Get status
                status = self.parse_value(self.snmp_get(router_ip, f'1.3.6.1.2.1.2.2.1.8.{iface["index"]}'))
                status_text = "UP" if status == '1' else "DOWN"
                
                # Get current rates
                rx_rate, tx_rate = self.get_interface_current_rate(router_ip, iface['index'])
                
                print(f"{iface['name']:<25} {iface['type']:<10} {status_text:<8} "
                      f"{self.format_rate(rx_rate):<15} {self.format_rate(tx_rate):<15} "
                      f"{iface.get('comment', ''):<30}")
        
        print("\n" + "="*100)
    
    def run_link_check(self, specific_ip=None):
        """Run link check for any IP (configured or not)"""
        
        # If specific IP provided, check that IP directly
        if specific_ip:
            # Convert OLT IP to router IP if needed
            router_ip = self.convert_olt_to_router_ip(specific_ip)
            
            print("\n" + "="*100)
            print(" LINK CHECK - HIGHEST RX RATE INTERFACE")
            print(f" Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
            print(f" IP: {specific_ip} -> Router IP: {router_ip}")
            print("="*100)
            
            # Get router name from config if available
            router_name = None
            if router_ip in self.monitor_config.get('routers', {}):
                router_name = self.monitor_config['routers'][router_ip].get('name', '')
            
            self.check_single_router(router_ip, router_name)
            return
        
        # No specific IP, check all configured routers
        routers_config = self.monitor_config.get('routers', {})
        
        if not routers_config:
            print("\nNo routers configured yet!")
            print("Use --link <ip> to check a specific IP")
            return
        
        print("\n" + "="*100)
        print(" LINK CHECK - HIGHEST RX RATE INTERFACES")
        print(f" Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print("="*100)
        
        for router_ip, config in routers_config.items():
            router_name = config.get('name', router_ip)
            print(f"\n{'='*100}")
            self.check_single_router(router_ip, router_name)
        
        print("\n" + "="*100)
    
    def check_single_router(self, router_ip, router_name=None):
        """Check a single router and find highest RX rate interface"""
        
        if not router_name:
            # Try to get system name from router
            router_name = self.get_system_name(router_ip)
        
        print(f" Checking {router_name} ({router_ip})...")
        
        # Get all interfaces dynamically
        interfaces = self.get_interfaces(router_ip)
        
        if not interfaces:
            print(f" ✗ No interfaces found for {router_ip}")
            return
        
        # Find interface with highest RX rate
        highest_rx = None
        highest_rate = 0
        
        for iface in interfaces:
            # Get status
            status = self.parse_value(self.snmp_get(router_ip, f'1.3.6.1.2.1.2.2.1.8.{iface["index"]}'))
            
            # Only check UP interfaces
            if status != '1':
                continue
            
            # Get current rates
            rx_rate, tx_rate = self.get_interface_current_rate(router_ip, iface['index'])
            
            if rx_rate > highest_rate:
                highest_rate = rx_rate
                highest_rx = {
                    'interface': iface,
                    'rx_rate': rx_rate,
                    'tx_rate': tx_rate
                }
        
        # Display result
        if highest_rx:
            iface = highest_rx['interface']
            comment = iface.get('comment', '')
            iface_name = iface['name']
            
            # Clean router name
            clean_router_name = router_name.replace('ZTE OLT', '').replace('ZTE', '').strip()
            if not clean_router_name:
                clean_router_name = router_name
            
            print(f"\n{'='*100}")
            if comment:
                print(f" {clean_router_name} BTS is currently running on \"{comment}\" from \"{iface_name}\"")
            else:
                print(f" {clean_router_name} BTS is currently running on \"{iface_name}\"")
            print(f" RX Rate: {self.format_rate(highest_rx['rx_rate'])} | TX Rate: {self.format_rate(highest_rx['tx_rate'])}")
            print(f"{'='*100}")
        else:
            clean_router_name = router_name.replace('ZTE OLT', '').replace('ZTE', '').strip()
            if not clean_router_name:
                clean_router_name = router_name
            print(f"\n{clean_router_name}: No active interfaces found")
    
    def view_configuration(self):
        """View saved configuration"""
        routers_config = self.monitor_config.get('routers', {})
        
        if not routers_config:
            print("\nNo configuration saved yet!")
            return
        
        print("\n" + "="*100)
        print(" SAVED CONFIGURATION")
        print("="*100)
        
        for router_ip, config in routers_config.items():
            print(f"\nRouter: {config.get('name', 'Unknown')} ({router_ip})")
            print(f"Last configured: {config.get('last_configured', 'Unknown')}")
            print(f"\n{'Interface':<25} {'Type':<10} {'Comment':<30}")
            print("-"*70)
            
            for iface in config.get('interfaces', []):
                print(f"{iface['name']:<25} {iface['type']:<10} {iface.get('comment', ''):<30}")
        
        print("\n" + "="*100)
    
    def run(self):
        """Main execution flow"""
        print("="*100)
        print(" MIKROTIK INTERFACE MONITOR CONFIGURATION MANAGER")
        print("="*100)
        
        self.load_monitor_config()
        
        while True:
            print("\n" + "="*100)
            print(" MAIN MENU")
            print("="*100)
            print("1. Configure Router (by IP)")
            print("2. View Configuration")
            print("3. Run General Check")
            print("4. Run Link Check (all configured)")
            print("5. Run Link Check (specific IP)")
            print("6. Exit")
            print("="*100)
            
            choice = input("\nSelect option: ").strip()
            
            if choice == '1':
                # Configure router by IP
                router_ip = input("\nEnter router IP to configure: ").strip()
                if router_ip:
                    self.configure_router_by_ip(router_ip)
            
            elif choice == '2':
                # View configuration
                self.view_configuration()
            
            elif choice == '3':
                # Run general check
                self.run_general_check()
            
            elif choice == '4':
                # Run link check for all
                self.run_link_check()
            
            elif choice == '5':
                # Run link check for specific IP
                specific_ip = input("\nEnter router IP: ").strip()
                if specific_ip:
                    self.run_link_check(specific_ip)
            
            elif choice == '6':
                print("\n[EXIT] Goodbye!")
                break
            
            else:
                print("Invalid option")


# ============ EXTERNAL FUNCTIONS ============
def run_general_check_only(config_path=MONITOR_CONFIG_PATH):
    """
    External function to run general check only
    """
    manager = MikroTikMonitorConfig(config_path)
    manager.load_monitor_config()
    manager.run_general_check()
    return manager.monitor_config


def run_link_check_only(config_path=MONITOR_CONFIG_PATH, specific_ip=None):
    """
    External function to run link check only
    Works with any IP, not just configured ones
    
    Args:
        config_path: Path to monitor config file
        specific_ip: Optional specific IP to check (works with ANY IP)
    """
    manager = MikroTikMonitorConfig(config_path)
    manager.load_monitor_config()
    manager.run_link_check(specific_ip)
    return manager.monitor_config


def main():
    """Main entry point"""
    # Check command-line arguments
    if len(sys.argv) > 1:
        if sys.argv[1] == '--check':
            # Run general check only
            check_only_main()
            return
        elif sys.argv[1] == '--link':
            # Check if specific IP provided
            if len(sys.argv) > 2:
                # Run link check for specific IP
                specific_ip = sys.argv[2]
                link_check_main(specific_ip)
            else:
                # Run link check for all configured routers
                link_check_main()
            return
        elif sys.argv[1] == '--help':
            print("Usage:")
            print("  python3 config_manager.py                    # Interactive mode")
            print("  python3 config_manager.py --check            # Run general check only")
            print("  python3 config_manager.py --link             # Run link check for all configured routers")
            print("  python3 config_manager.py --link <ip>        # Run link check for ANY IP")
            print("  python3 config_manager.py --link <olt_ip>    # Run link check for OLT IP (converts .10 to .1)")
            return
    
    # Interactive mode
    manager = MikroTikMonitorConfig()
    try:
        manager.run()
    except KeyboardInterrupt:
        print("\n\n[EXIT] Program stopped")
    except Exception as e:
        print(f"\n[ERROR] {e}")


def check_only_main():
    """Main function for check-only mode"""
    print("="*100)
    print(" MIKROTIK GENERAL CHECK")
    print("="*100)
    
    run_general_check_only()


def link_check_main(specific_ip=None):
    """Main function for link check mode"""
    print("="*100)
    print(" MIKROTIK LINK CHECK")
    print("="*100)
    
    if specific_ip:
        print(f" Checking IP: {specific_ip}")
    
    run_link_check_only(specific_ip=specific_ip)


if __name__ == "__main__":
    main()
