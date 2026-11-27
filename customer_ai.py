#!/usr/bin/env python3
"""
Customer AI - Complete with Loading Indicators
"""

import openai
import json
import os
import sys
import logging
import threading
import time
from typing import Dict, Any, Optional, List
from datetime import datetime

# -----------------------------------------------------------------------------
# Paths
# -----------------------------------------------------------------------------
SCRIPT_DIR = "/home/mazakar/network_check"
CONFIG_FILE = os.path.join(SCRIPT_DIR, "con.json")
PLANS_FILE = "/home/mazakar/TRON/TRON1/plans.json"

sys.path.insert(0, SCRIPT_DIR)

# -----------------------------------------------------------------------------
# Import minitron modules
# -----------------------------------------------------------------------------
import minitron_client

def load_minitron_token():
    token_file = os.path.expanduser("~/.minitron_token")
    if os.path.exists(token_file):
        with open(token_file, 'r') as f:
            token = f.read().strip()
            if token:
                minitron_client.API_TOKEN = token
                return True
    return False

load_minitron_token()

from minitron_lookup import (
    lookup,
    get_cpe_ip,
    get_client_details,
    onu_extract,
    onu_scan,
    onu_wifi,
    onu_change_wifi,
    onu_traffic,
    onu_traffic_stream
)

# -----------------------------------------------------------------------------
# Load OpenAI API Key
# -----------------------------------------------------------------------------
def load_api_key() -> str:
    try:
        with open(CONFIG_FILE, 'r') as f:
            config = json.load(f)
        return config.get('openai_api_key', '')
    except:
        return ''

# -----------------------------------------------------------------------------
# Plans
# -----------------------------------------------------------------------------
DEFAULT_PLANS = {
    "FiberMax Home": {"plan": "FiberMax Home", "speed": "50 Mbps", "amount": "₦24,083"},
    "FiberMax LitePlus": {"plan": "FiberMax LitePlus", "speed": "20 Mbps", "amount": "₦17,043"},
    "FiberMax Home Extra": {"plan": "FiberMax Home Extra", "speed": "75 Mbps", "amount": "₦31,361"},
    "FiberMax Ultra": {"plan": "FiberMax Ultra", "speed": "100 Mbps", "amount": "₦52,427"},
    "FiberMax Ultimate+": {"plan": "FiberMax Ultimate+", "speed": "220 Mbps", "amount": "₦92,768"},
    "FiberMax Ultimate": {"plan": "FiberMax Ultimate", "speed": "145 Mbps", "amount": "₦70,395"},
    "AirFiber Home": {"plan": "AirFiber Home", "speed": "50 Mbps", "amount": "₦24,083"},
    "FibreHome-OutsideLagos": {"plan": "FibreHome-OutsideLagos", "speed": "50 Mbps", "amount": "₦24,083"}
}

def load_plans():
    if os.path.exists(PLANS_FILE):
        try:
            with open(PLANS_FILE, 'r') as f:
                return json.load(f)
        except:
            pass
    return DEFAULT_PLANS

# -----------------------------------------------------------------------------
# Utility
# -----------------------------------------------------------------------------
def format_username(raw: str) -> str:
    return raw.strip().lower().replace(' ', '_')

# -----------------------------------------------------------------------------
# Spinner for long operations
# -----------------------------------------------------------------------------
class Spinner:
    """Simple spinner to show progress"""
    def __init__(self, message="Working"):
        self.message = message
        self.running = False
        self.thread = None
    
    def _spin(self):
        frames = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]
        i = 0
        while self.running:
            sys.stdout.write(f"\r   {frames[i]} {self.message}...")
            sys.stdout.flush()
            i = (i + 1) % len(frames)
            time.sleep(0.1)
    
    def start(self):
        self.running = True
        self.thread = threading.Thread(target=self._spin)
        self.thread.daemon = True
        self.thread.start()
    
    def stop(self):
        self.running = False
        if self.thread:
            self.thread.join(timeout=0.5)
        sys.stdout.write("\r" + " " * 50 + "\r")
        sys.stdout.flush()

# -----------------------------------------------------------------------------
# Client Info Operations
# -----------------------------------------------------------------------------
def get_client_full_details(username: str) -> Dict:
    formatted = format_username(username)
    result = lookup(formatted)
    return {"success": True, "report": result}

def get_client_port_info(username: str) -> Dict:
    formatted = format_username(username)
    result = onu_extract(formatted)
    return result

def get_client_basic_details(username: str) -> Dict:
    formatted = format_username(username)
    result = get_client_details(formatted)
    return result

# -----------------------------------------------------------------------------
# Router Operations (with spinner)
# -----------------------------------------------------------------------------
def scan_customer_devices(username: str) -> Dict:
    formatted = format_username(username)
    
    spinner = Spinner(f"Scanning devices for {formatted}")
    spinner.start()
    
    try:
        result = onu_scan(formatted)
        spinner.stop()
        return result
    except Exception as e:
        spinner.stop()
        return {"success": False, "error": str(e)}

def get_customer_wifi(username: str) -> Dict:
    formatted = format_username(username)
    
    spinner = Spinner(f"Getting WiFi for {formatted}")
    spinner.start()
    
    try:
        result = onu_wifi(formatted)
        spinner.stop()
        return result
    except Exception as e:
        spinner.stop()
        return {"success": False, "error": str(e)}

def change_customer_wifi(username: str, ssid=None, password=None) -> Dict:
    formatted = format_username(username)
    
    spinner = Spinner(f"Changing WiFi for {formatted}")
    spinner.start()
    
    try:
        result = onu_change_wifi(formatted, ssid, password)
        spinner.stop()
        return result
    except Exception as e:
        spinner.stop()
        return {"success": False, "error": str(e)}

def get_customer_traffic_stream(username: str) -> Dict:
    formatted = format_username(username)
    print(f"\n📊 Streaming traffic for {formatted} (60s)...")
    result = onu_traffic_stream(formatted)
    return result

def get_customer_traffic_snapshot(username: str) -> Dict:
    formatted = format_username(username)
    result = onu_traffic(formatted)
    return result

# -----------------------------------------------------------------------------
# CustomerAI Class
# -----------------------------------------------------------------------------
class CustomerAI:
    def __init__(self):
        api_key = load_api_key()
        if not api_key:
            raise ValueError("No OpenAI API key in con.json")
        
        self.client = openai.OpenAI(api_key=api_key)
        self.plans = load_plans()
        self.messages = []
        
        self.tools = [
            {
                "type": "function",
                "function": {
                    "name": "get_client_full_details",
                    "description": "Get full diagnostic report for a customer including status, signal, plan, CPE IP, board, port, OLT location",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "username": {"type": "string"}
                        },
                        "required": ["username"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "get_client_port_info",
                    "description": "Get which OLT, Board, and Port a customer is connected to",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "username": {"type": "string"}
                        },
                        "required": ["username"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "get_client_basic_details",
                    "description": "Get basic details: CPE IP, service plan, MAC address, phone, address",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "username": {"type": "string"}
                        },
                        "required": ["username"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "scan_customer_devices",
                    "description": "List all devices connected to customer's WiFi router",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "username": {"type": "string"}
                        },
                        "required": ["username"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "get_customer_wifi",
                    "description": "Get customer's WiFi SSID and password",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "username": {"type": "string"}
                        },
                        "required": ["username"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "change_customer_wifi",
                    "description": "Change customer's WiFi SSID or password",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "username": {"type": "string"},
                            "ssid": {"type": "string"},
                            "password": {"type": "string"}
                        },
                        "required": ["username"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "get_customer_traffic_stream",
                    "description": "Get 60-second continuous traffic stream. Use for traffic/speed/bandwidth/pulling questions.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "username": {"type": "string"}
                        },
                        "required": ["username"]
                    }
                }
            }
        ]
        
        self.system_prompt = f"""You are TRON, a customer SUPPORT AGENT for a fiber ISP.

AVAILABLE PLANS:
{self._format_plans()}

YOUR TOOLS:
- get_client_full_details: Full diagnostic (status, signal, plan, port info)
- get_client_port_info: Which OLT/Board/Port the customer is on
- get_client_basic_details: CPE IP, plan, MAC, phone, address
- scan_customer_devices: List WiFi devices
- get_customer_wifi: Get WiFi credentials
- change_customer_wifi: Change WiFi settings
- get_customer_traffic_stream: 60-second traffic monitoring

RULES:
1. When user asks about "port", "details", "info", "where connected" → Use get_client_port_info or get_client_full_details
2. Extract username from message and call tool DIRECTLY
3. For traffic/speed/pulling → use get_customer_traffic_stream
4. Be concise, use emojis
5. Summarize the raw data clearly
        """
    
    def _format_plans(self) -> str:
        return "\n".join([f"- {p['plan']}: {p['speed']} at {p['amount']}/month" for p in self.plans.values()])
    
    def chat(self, user_input: str) -> str:
        self.messages.append({"role": "user", "content": user_input})
        full_messages = [{"role": "system", "content": self.system_prompt}] + self.messages
        
        try:
            response = self.client.chat.completions.create(
                model="gpt-4o",
                messages=full_messages,
                tools=self.tools,
                tool_choice="auto",
                temperature=0.3
            )
            
            response_message = response.choices[0].message
            
            if response_message.tool_calls:
                self.messages.append({
                    "role": "assistant",
                    "content": response_message.content,
                    "tool_calls": [
                        {"id": tc.id, "type": "function", "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
                        for tc in response_message.tool_calls
                    ]
                })
                
                for tool_call in response_message.tool_calls:
                    function_name = tool_call.function.name
                    function_args = json.loads(tool_call.function.arguments)
                    
                    result = self._execute_tool(function_name, function_args)
                    
                    # Show RAW output
                    print(f"\n📄 RAW OUTPUT:")
                    print(json.dumps(result, indent=2, default=str))
                    
                    # Send raw to AI
                    self.messages.append({
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": json.dumps(result, default=str)
                    })
                
                final_response = self.client.chat.completions.create(
                    model="gpt-4o",
                    messages=[{"role": "system", "content": self.system_prompt}] + self.messages,
                    temperature=0.3,
                    max_tokens=400
                )
                
                content = final_response.choices[0].message.content
                self.messages.append({"role": "assistant", "content": content})
                return content
            
            content = response_message.content or "I'm not sure how to help."
            self.messages.append({"role": "assistant", "content": content})
            return content
            
        except Exception as e:
            return f"❌ Error: {str(e)}"
    
    def _execute_tool(self, name: str, args: Dict) -> Dict:
        username = args.get("username", "")
        
        if name == "get_client_full_details":
            return get_client_full_details(username)
        elif name == "get_client_port_info":
            return get_client_port_info(username)
        elif name == "get_client_basic_details":
            return get_client_basic_details(username)
        elif name == "scan_customer_devices":
            return scan_customer_devices(username)
        elif name == "get_customer_wifi":
            return get_customer_wifi(username)
        elif name == "change_customer_wifi":
            return change_customer_wifi(username, args.get("ssid"), args.get("password"))
        elif name == "get_customer_traffic_stream":
            return get_customer_traffic_stream(username)
        return {"success": False, "error": f"Unknown: {name}"}
    
    def reset(self):
        self.messages = []


def main():
    print("🤖 TRON - Customer Support Agent\n")
    
    if not minitron_client.API_TOKEN:
        print("❌ No API token. Run minitron_client.py first.")
        return
    
    try:
        ai = CustomerAI()
    except ValueError as e:
        print(f"❌ {e}")
        return
    
    print("💡 TRON: Which customer needs help?\n")
    
    while True:
        try:
            user_input = input("❓ You: ").strip()
            
            if not user_input:
                continue
            if user_input.lower() in ['quit', 'exit', 'q']:
                print("\n👋 Goodbye!")
                break
            if user_input.lower() == 'reset':
                ai.reset()
                print("\n🔄 Reset.\n")
                continue
            
            print()
            response = ai.chat(user_input)
            print(f"\n💡 TRON SUMMARY: {response}")
            print("\n" + "-" * 60)
            
        except KeyboardInterrupt:
            print("\n\n👋 Goodbye!")
            break
        except Exception as e:
            print(f"\n❌ Error: {e}")

if __name__ == "__main__":
    main()
