#!/usr/bin/env python3
"""
MikroTik Interface Traffic Monitor - Command Line Version
Usage: python3 app.py <router_ip> [community_string]
Example: python3 app.py 10.99.99.99
"""

import subprocess
import time
import os
import sys
from datetime import datetime

# ---------- CONFIGURATION ----------
DEFAULT_COMMUNITY = "public"
POLL_INTERVAL = 5  # Seconds between polls
RATE_MULTIPLIER = 10  # Multiply rates by 10
# ------------------------------------

class MikroTikInterfaceMonitor:
    def __init__(self, host, community="public"):
        self.host = host
        self.community = community
        self.previous_data = {}
        self.interface_comments = {}  # Cache for comments
        
    def snmp_walk(self, oid):
        """SNMP WALK using snmpwalk command"""
        cmd = [
            'snmpwalk',
            '-v2c',
            '-c', self.community,
            '-t', '5',
            '-r', '2',
            self.host,
            oid
        ]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            if result.returncode == 0:
                return result.stdout
            return None
        except Exception as e:
            return None
    
    def snmp_get(self, oid):
        """SNMP GET using snmpget command"""
        cmd = [
            'snmpget',
            '-v2c',
            '-c', self.community,
            '-t', '5',
            '-r', '2',
            self.host,
            oid
        ]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            if result.returncode == 0:
                return result.stdout
            return None
        except Exception as e:
            return None
    
    def parse_value(self, snmp_output):
        """Extract value from SNMP output"""
        if not snmp_output:
            return None
        
        if '=' in snmp_output:
            value_part = snmp_output.split('=', 1)[1].strip()
            if ':' in value_part:
                parts = value_part.split(':', 1)
                if len(parts) == 2:
                    value = parts[1].strip()
                    # Remove quotes
                    if value.startswith('"') and value.endswith('"'):
                        value = value[1:-1]
                    return value
            return value_part
        return None
    
    def get_interface_comment(self, ifindex):
        """Get interface comment from MikroTik"""
        # Check cache first
        if ifindex in self.interface_comments:
            return self.interface_comments[ifindex]
        
        # Try to get comment from IF-MIB ifAlias
        comment_output = self.snmp_get(f'1.3.6.1.2.1.31.1.1.1.18.{ifindex}')
        comment = self.parse_value(comment_output)
        
        if not comment or comment == '':
            comment = ''
        
        # Cache the result
        self.interface_comments[ifindex] = comment
        return comment
    
    def get_all_interfaces(self):
        """Get all interfaces with their details"""
        interfaces = []
        
        # Get interface names
        iface_output = self.snmp_walk('1.3.6.1.2.1.2.2.1.2')
        if not iface_output:
            print("No interface data found")
            return interfaces
        
        for line in iface_output.split('\n'):
            if '=' not in line:
                continue
            
            oid_part = line.split('=')[0].strip()
            ifindex = oid_part.split('.')[-1]
            name = self.parse_value(line)
            
            if not name:
                continue
            
            # Filter for Ethernet and VLAN interfaces only
            if 'ether' in name.lower() or 'vlan' in name.lower() or 'sfp' in name.lower():
                # Get interface details
                status_output = self.snmp_get(f'1.3.6.1.2.1.2.2.1.8.{ifindex}')
                status = self.parse_value(status_output)
                
                speed_output = self.snmp_get(f'1.3.6.1.2.1.2.2.1.5.{ifindex}')
                speed = self.parse_value(speed_output)
                
                rx_output = self.snmp_get(f'1.3.6.1.2.1.2.2.1.10.{ifindex}')
                rx_bytes = self.parse_value(rx_output)
                
                tx_output = self.snmp_get(f'1.3.6.1.2.1.2.2.1.16.{ifindex}')
                tx_bytes = self.parse_value(tx_output)
                
                # Get comment
                comment = self.get_interface_comment(ifindex)
                
                # Determine interface type
                if 'ether' in name.lower() or 'sfp' in name.lower():
                    iface_type = 'Ethernet'
                elif 'vlan' in name.lower():
                    iface_type = 'VLAN'
                else:
                    iface_type = 'Other'
                
                interfaces.append({
                    'index': ifindex,
                    'name': name,
                    'type': iface_type,
                    'status': status if status else '2',
                    'speed': speed if speed else '0',
                    'rx_bytes': int(rx_bytes) if rx_bytes and rx_bytes.isdigit() else 0,
                    'tx_bytes': int(tx_bytes) if tx_bytes and tx_bytes.isdigit() else 0,
                    'comment': comment,
                })
        
        return interfaces
    
    def display_available_interfaces(self, interfaces):
        """Display all available interfaces"""
        print("\n" + "="*120)
        print(" AVAILABLE ETHERNET AND VLAN INTERFACES")
        print("="*120)
        
        # Separate Ethernet and VLAN
        ethernet = [i for i in interfaces if i['type'] == 'Ethernet']
        vlan = [i for i in interfaces if i['type'] == 'VLAN']
        
        print(f"\n{'Index':<6} {'Name':<25} {'Type':<10} {'Status':<8} {'Speed':<12} {'RX Total':<15} {'TX Total':<15} {'Comment':<20}")
        print("-"*120)
        
        # Display Ethernet interfaces
        if ethernet:
            print("\n--- ETHERNET INTERFACES ---")
            for idx, iface in enumerate(ethernet, 1):
                status = "UP" if iface['status'] == '1' else "DOWN"
                speed = self.format_speed(iface['speed'])
                rx = self.format_bytes(iface['rx_bytes'])
                tx = self.format_bytes(iface['tx_bytes'])
                comment = iface.get('comment', '')[:20] if iface.get('comment') else ''
                print(f"{idx:<6} {iface['name']:<25} {iface['type']:<10} {status:<8} {speed:<12} {rx:<15} {tx:<15} {comment:<20}")
        
        # Display VLAN interfaces
        if vlan:
            print("\n--- VLAN INTERFACES ---")
            start_idx = len(ethernet)
            for idx, iface in enumerate(vlan, start_idx + 1):
                status = "UP" if iface['status'] == '1' else "DOWN"
                speed = self.format_speed(iface['speed'])
                rx = self.format_bytes(iface['rx_bytes'])
                tx = self.format_bytes(iface['tx_bytes'])
                comment = iface.get('comment', '')[:20] if iface.get('comment') else ''
                print(f"{idx:<6} {iface['name']:<25} {iface['type']:<10} {status:<8} {speed:<12} {rx:<15} {tx:<15} {comment:<20}")
        
        print("\n" + "="*120)
        
        return ethernet + vlan
    
    def select_interfaces(self, all_interfaces):
        """Allow user to select interfaces to monitor"""
        print("\n" + "="*120)
        print(" SELECT INTERFACES TO MONITOR")
        print("="*120)
        print("\nEnter interface numbers separated by commas (e.g., 1,2,5)")
        print("Or type 'all' to monitor all interfaces")
        print("Or type 'ethernet' to monitor all Ethernet interfaces")
        print("Or type 'vlan' to monitor all VLAN interfaces")
        print("Press Enter to monitor active interfaces only")
        
        while True:
            selection = input("\nYour selection: ").strip().lower()
            
            if not selection:
                # Select only active interfaces
                selected = [i for i in all_interfaces if i['status'] == '1']
                if selected:
                    print(f"Selected {len(selected)} active interfaces")
                    return selected
                else:
                    print("No active interfaces found. Selecting all...")
                    return all_interfaces
            
            elif selection == 'all':
                print(f"Selected all {len(all_interfaces)} interfaces")
                return all_interfaces
            
            elif selection == 'ethernet':
                selected = [i for i in all_interfaces if i['type'] == 'Ethernet']
                print(f"Selected {len(selected)} Ethernet interfaces")
                return selected
            
            elif selection == 'vlan':
                selected = [i for i in all_interfaces if i['type'] == 'VLAN']
                print(f"Selected {len(selected)} VLAN interfaces")
                return selected
            
            else:
                # Parse comma-separated numbers
                try:
                    indices = [int(x.strip()) for x in selection.split(',')]
                    selected = []
                    for idx in indices:
                        if 1 <= idx <= len(all_interfaces):
                            selected.append(all_interfaces[idx - 1])
                        else:
                            print(f"Invalid index: {idx}")
                    
                    if selected:
                        print(f"Selected {len(selected)} interfaces:")
                        for iface in selected:
                            comment = f" ({iface['comment']})" if iface.get('comment') else ''
                            print(f"  - {iface['name']} ({iface['type']}){comment}")
                        return selected
                    else:
                        print("No valid interfaces selected. Try again.")
                except ValueError:
                    print("Invalid input. Please enter numbers separated by commas.")
    
    def calculate_rates(self, ifindex, current_rx, current_tx):
        """Calculate data rates"""
        rates = {'rx_rate': 0, 'tx_rate': 0}
        
        if ifindex in self.previous_data:
            prev = self.previous_data[ifindex]
            time_diff = time.time() - prev['timestamp']
            
            if time_diff > 0:
                rx_diff = current_rx - prev['rx_bytes']
                tx_diff = current_tx - prev['tx_bytes']
                
                # Handle counter wrap
                if rx_diff < 0:
                    rx_diff += 2**32
                if tx_diff < 0:
                    tx_diff += 2**32
                
                rates['rx_rate'] = (rx_diff / time_diff) * RATE_MULTIPLIER
                rates['tx_rate'] = (tx_diff / time_diff) * RATE_MULTIPLIER
        
        self.previous_data[ifindex] = {
            'rx_bytes': current_rx,
            'tx_bytes': current_tx,
            'timestamp': time.time()
        }
        
        return rates
    
    def format_bytes(self, value):
        """Format bytes to human readable"""
        try:
            value = int(value)
            if value > 1024**3:
                return f"{value/1024**3:.2f} GB"
            elif value > 1024**2:
                return f"{value/1024**2:.2f} MB"
            elif value > 1024:
                return f"{value/1024:.2f} KB"
            else:
                return f"{value} B"
        except:
            return "0 B"
    
    def format_rate(self, value):
        """Format data rate"""
        if value > 1024**2:
            return f"{value/1024**2:.2f} MB/s"
        elif value > 1024:
            return f"{value/1024:.2f} KB/s"
        else:
            return f"{value:.2f} B/s"
    
    def format_speed(self, speed):
        """Format speed"""
        try:
            speed = int(speed)
            if speed == 0:
                return "Auto"
            elif speed >= 10**9:
                return f"{speed/10**9:.1f} Gbps"
            elif speed >= 10**6:
                return f"{speed/10**6:.0f} Mbps"
            else:
                return f"{speed/10**3:.0f} Kbps"
        except:
            return "Unknown"
    
    def monitor_interfaces(self, selected_interfaces):
        """Monitor selected interfaces in real-time"""
        print("\n" + "="*120)
        print(f" MONITORING {len(selected_interfaces)} INTERFACES")
        print(" Press Ctrl+C to stop")
        print("="*120)
        
        # Initialize previous data
        for iface in selected_interfaces:
            self.previous_data[iface['index']] = {
                'rx_bytes': iface['rx_bytes'],
                'tx_bytes': iface['tx_bytes'],
                'timestamp': time.time()
            }
        
        try:
            while True:
                # Clear screen
                os.system('clear' if os.name == 'posix' else 'cls')
                
                timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                
                print("="*120)
                print(f" INTERFACE TRAFFIC MONITOR - {timestamp}")
                print(f" Router: {self.host} | Monitoring {len(selected_interfaces)} interfaces")
                print("="*120)
                print(f"{'Interface':<25} {'Type':<10} {'Status':<6} {'Speed':<10} "
                      f"{'RX Total':<12} {'TX Total':<12} {'RX Rate':<12} {'TX Rate':<12} {'Comment':<20}")
                print("-"*120)
                
                total_rx_rate = 0
                total_tx_rate = 0
                active_count = 0
                
                for iface in selected_interfaces:
                    # Get current traffic data
                    rx_output = self.snmp_get(f'1.3.6.1.2.1.2.2.1.10.{iface["index"]}')
                    tx_output = self.snmp_get(f'1.3.6.1.2.1.2.2.1.16.{iface["index"]}')
                    status_output = self.snmp_get(f'1.3.6.1.2.1.2.2.1.8.{iface["index"]}')
                    
                    rx_bytes = int(self.parse_value(rx_output) or '0')
                    tx_bytes = int(self.parse_value(tx_output) or '0')
                    status = self.parse_value(status_output) or '2'
                    
                    if status == '1':
                        active_count += 1
                        status_text = "UP"
                    else:
                        status_text = "DOWN"
                    
                    # Calculate rates
                    rates = self.calculate_rates(iface['index'], rx_bytes, tx_bytes)
                    total_rx_rate += rates['rx_rate']
                    total_tx_rate += rates['tx_rate']
                    
                    # Display
                    comment = iface.get('comment', '')[:20] if iface.get('comment') else ''
                    print(f"{iface['name']:<25} {iface['type']:<10} {status_text:<6} "
                          f"{self.format_speed(iface['speed']):<10} "
                          f"{self.format_bytes(rx_bytes):<12} {self.format_bytes(tx_bytes):<12} "
                          f"{self.format_rate(rates['rx_rate']):<12} {self.format_rate(rates['tx_rate']):<12} "
                          f"{comment:<20}")
                
                print("-"*120)
                print(f" Active: {active_count}/{len(selected_interfaces)} | "
                      f"Total RX Rate: {self.format_rate(total_rx_rate)} | "
                      f"Total TX Rate: {self.format_rate(total_tx_rate)}")
                print("="*120)
                
                time.sleep(POLL_INTERVAL)
                
        except KeyboardInterrupt:
            print("\n\n[EXIT] Monitoring stopped by user")
        except Exception as e:
            print(f"\n[ERROR] {e}")


def validate_ip(ip):
    """Validate IP address format"""
    try:
        parts = ip.split('.')
        if len(parts) == 4:
            return all(p.isdigit() and 0 <= int(p) <= 255 for p in parts)
    except:
        pass
    return False


def main():
    """Main entry point with command-line arguments"""
    
    # Check for command-line arguments
    if len(sys.argv) < 2:
        print("Usage: python3 app.py <router_ip> [community_string]")
        print("Example: python3 app.py 10.99.99.99")
        print("         python3 app.py 10.99.99.99 private")
        sys.exit(1)
    
    # Get router IP from command line
    router_ip = sys.argv[1]
    
    # Validate IP
    if not validate_ip(router_ip):
        print(f"Error: Invalid IP address: {router_ip}")
        print("Usage: python3 app.py <router_ip> [community_string]")
        sys.exit(1)
    
    # Get optional community string
    community = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_COMMUNITY
    
    print("="*120)
    print(" MIKROTIK INTERFACE TRAFFIC MONITOR")
    print("="*120)
    print(f" Router: {router_ip}")
    print(f" Community: {community}")
    print("="*120)
    
    # Create monitor instance
    monitor = MikroTikInterfaceMonitor(router_ip, community)
    
    try:
        # Get all interfaces
        print("\nFetching interfaces...")
        interfaces = monitor.get_all_interfaces()
        
        if not interfaces:
            print("No Ethernet or VLAN interfaces found!")
            print("\nPossible issues:")
            print("1. Router is unreachable")
            print("2. SNMP community is incorrect")
            print("3. SNMP is not enabled on router")
            sys.exit(1)
        
        # Display available interfaces
        all_interfaces = monitor.display_available_interfaces(interfaces)
        
        # Let user select interfaces
        selected = monitor.select_interfaces(all_interfaces)
        
        if not selected:
            print("No interfaces selected. Exiting.")
            sys.exit(0)
        
        # Start monitoring
        monitor.monitor_interfaces(selected)
        
    except KeyboardInterrupt:
        print("\n\n[EXIT] Monitoring stopped by user")
    except Exception as e:
        print(f"\n[ERROR] {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
