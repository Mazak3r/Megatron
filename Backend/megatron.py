#!/usr/bin/env python3
"""
MEGATRON - Network Operations Assistant
Original network assistant + CustomerAI trigger
With proper alias resolution
"""

import openai
import json
import os
import sys
import re
import logging
from typing import Dict, Any, Optional, List
from datetime import datetime
from difflib import SequenceMatcher

# -----------------------------------------------------------------------------
# Paths
# -----------------------------------------------------------------------------
SCRIPT_DIR = "/home/mazakar/network_check"
CONFIG_FILE = os.path.join(SCRIPT_DIR, "con.json")

sys.path.insert(0, SCRIPT_DIR)

# -----------------------------------------------------------------------------
# Logging
# -----------------------------------------------------------------------------
logging.basicConfig(
    filename=os.path.join(SCRIPT_DIR, f"megatron_{datetime.now().strftime('%Y%m%d')}.log"),
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# -----------------------------------------------------------------------------
# Load Config
# -----------------------------------------------------------------------------
def load_config() -> Dict:
    try:
        with open(CONFIG_FILE, 'r') as f:
            return json.load(f)
    except:
        return {"openai_api_key": "", "report_file": "monitoring_report.json", "model": "gpt-4o"}

# -----------------------------------------------------------------------------
# Load Network Data
# -----------------------------------------------------------------------------
def load_network_data(report_file: str) -> Dict:
    try:
        with open(report_file, 'r') as f:
            return json.load(f)
    except:
        return {"bts_list": []}

# -----------------------------------------------------------------------------
# Load Aliases
# -----------------------------------------------------------------------------
def load_aliases() -> Dict:
    alias_file = os.path.join(SCRIPT_DIR, "search_aliases.json")
    try:
        with open(alias_file, 'r') as f:
            return json.load(f)
    except:
        return {"aliases": {}, "area_indicator_words": [], "bts_indicator_words": []}

# -----------------------------------------------------------------------------
# Username Detection
# -----------------------------------------------------------------------------
def extract_username(text: str) -> Optional[str]:
    """Extract username with underscore from text"""
    pattern = r'\b([a-z0-9]+_[a-z0-9_]+)\b'
    matches = re.findall(pattern, text.lower())
    if matches:
        return max(matches, key=len)
    return None

# -----------------------------------------------------------------------------
# Resolve Alias
# -----------------------------------------------------------------------------
def resolve_alias(keyword: str, aliases: Dict) -> Dict:
    """Resolve keyword to know if it's BTS or area"""
    keyword_lower = keyword.lower().strip()
    
    # Exact match
    alias = aliases.get('aliases', {}).get(keyword_lower)
    if alias:
        return alias
    
    # Keyword match
    for alias_key, alias_data in aliases.get('aliases', {}).items():
        keywords = alias_data.get('keywords', [])
        if keyword_lower in keywords:
            return alias_data
    
    # Fuzzy match
    for alias_key, alias_data in aliases.get('aliases', {}).items():
        if SequenceMatcher(None, keyword_lower, alias_key.lower()).ratio() > 0.8:
            return alias_data
    
    return {"type": "unknown", "full_name": keyword, "keywords": [keyword_lower]}

# -----------------------------------------------------------------------------
# Network Search Functions
# -----------------------------------------------------------------------------
def find_bts_flexible(data: Dict, search_term: str) -> Optional[Dict]:
    """Find BTS with fuzzy matching"""
    search_term = search_term.lower().strip()
    best_match = None
    best_score = 0
    
    for bts in data.get('bts_list', []):
        bts_name = bts.get('name', '')
        bts_name_lower = bts_name.lower()
        
        scores = []
        if search_term == bts_name_lower:
            return bts
        if search_term in bts_name_lower or bts_name_lower in search_term:
            scores.append(0.9)
        scores.append(SequenceMatcher(None, search_term, bts_name_lower).ratio())
        
        score = max(scores) if scores else 0
        if score > best_score:
            best_score = score
            best_match = bts
    
    if best_match and best_score > 0.5:
        return best_match
    return None

def format_port_info(port: Dict) -> str:
    """Format a single port's information"""
    board = port.get('board', '?')
    port_num = port.get('port', '?')
    port_type = port.get('type', '')
    status = port.get('status', '')
    area = port.get('area', 'Unknown')
    description = port.get('description', '')
    
    display_area = area
    if area in ['Unknown', 'FREE', 'Free', 'free', '--', ''] and description not in ['Unknown', 'FREE', 'Free', 'free', '--', '']:
        display_area = description
    
    return f"Board {board} Port {port_num} ({port_type}) - {status} - {display_area}"

def search_areas(data: Dict, area_name: str, status_filter: str = "ALL", aliases: Optional[Dict] = None) -> str:
    """Search for ports serving an area"""
    if aliases:
        alias = resolve_alias(area_name, aliases)
        search_terms = alias.get('keywords', [area_name.lower()])
        if alias.get('full_name'):
            search_terms.append(alias['full_name'].lower())
    else:
        search_terms = [area_name.lower()]
    
    results = []
    for bts in data.get('bts_list', []):
        bts_name = bts.get('name', '')
        olt = bts.get('olt')
        
        if olt and isinstance(olt, dict):
            for port in olt.get('ports', []):
                port_status = port.get('status', '')
                
                if status_filter != "ALL" and port_status != status_filter:
                    continue
                
                area = port.get('area', '').lower()
                description = port.get('description', '').lower()
                
                for term in search_terms:
                    term_lower = term.lower()
                    if term_lower in area or term_lower in description:
                        results.append({
                            'bts': bts_name,
                            'port_info': format_port_info(port),
                            'status': port_status
                        })
                        break
    
    if not results:
        return f"No ports found serving '{area_name}'"
    
    up_count = sum(1 for r in results if r['status'] == 'UP')
    down_count = sum(1 for r in results if r['status'] == 'DOWN')
    
    response = f"🏘️ Ports serving '{area_name}':\n"
    response += f"Total: {len(results)} | UP: {up_count} | DOWN: {down_count}\n\n"
    
    for r in results[:30]:
        icon = "✅" if r['status'] == 'UP' else "❌"
        response += f"  {icon} {r['bts']} - {r['port_info']}\n"
    
    return response

def search_bts_ports(data: Dict, bts_name: str, status_filter: str = "ALL") -> str:
    """Get ports for a BTS"""
    bts = find_bts_flexible(data, bts_name)
    
    if not bts:
        available = ", ".join(b.get('name', '') for b in data.get('bts_list', []))
        return f"Could not find BTS '{bts_name}'. Available: {available}"
    
    name = bts.get('name')
    olt = bts.get('olt')
    
    if not olt or not isinstance(olt, dict):
        return f"{name} has no OLT data"
    
    ports = olt.get('ports', [])
    if status_filter != "ALL":
        ports = [p for p in ports if p.get('status') == status_filter]
    
    if not ports:
        return f"{name} has no {status_filter} ports"
    
    up_count = sum(1 for p in ports if p.get('status') == 'UP')
    down_count = sum(1 for p in ports if p.get('status') == 'DOWN')
    
    response = f"📍 {name} - {status_filter} Ports:\n"
    response += f"Total: {len(ports)} | UP: {up_count} | DOWN: {down_count}\n\n"
    
    for port in ports:
        icon = "✅" if port.get('status') == 'UP' else "❌"
        response += f"  {icon} {format_port_info(port)}\n"
    
    return response

def get_bts_router_link(data: Dict, bts_name: str) -> str:
    """Get router link for BTS"""
    bts = find_bts_flexible(data, bts_name)
    
    if not bts:
        return f"Could not find BTS '{bts_name}'"
    
    router = bts.get('router', {})
    if router and isinstance(router, dict):
        return f"📍 {bts['name']} router:\n   Link: {router.get('link', 'N/A')}\n   Status: {router.get('status', 'N/A')}\n   RX Rate: {router.get('rx_rate', 'N/A')}"
    
    return f"{bts['name']} has no router data"

def list_bts_areas(data: Dict, bts_name: str) -> str:
    """List all areas served by BTS"""
    bts = find_bts_flexible(data, bts_name)
    
    if not bts:
        return f"Could not find BTS '{bts_name}'"
    
    areas = set()
    olt = bts.get('olt')
    if olt and isinstance(olt, dict):
        for port in olt.get('ports', []):
            area = port.get('area', '')
            if area and area not in ['Unknown', 'FREE', 'Free', 'free', '--', '']:
                areas.add(area)
    
    if not areas:
        return f"{bts['name']} has no named areas"
    
    return f"📍 {bts['name']} serves:\n" + "\n".join(f"  • {area}" for area in sorted(areas))

def get_network_summary(data: Dict) -> str:
    """Get network summary"""
    total_bts = len(data.get('bts_list', []))
    total_up = 0
    total_down = 0
    down_bts = []
    
    for bts in data.get('bts_list', []):
        olt = bts.get('olt')
        router = bts.get('router', {})
        
        if olt and isinstance(olt, dict):
            for port in olt.get('ports', []):
                if port.get('status') == 'UP':
                    total_up += 1
                elif port.get('status') == 'DOWN':
                    total_down += 1
        
        olt_status = olt.get('status') if isinstance(olt, dict) else 'N/A'
        router_status = router.get('status') if isinstance(router, dict) else 'N/A'
        
        if olt_status == 'DOWN' or router_status == 'DOWN':
            down_bts.append(bts['name'])
    
    summary = f"Network Summary:\n"
    summary += f"  Total BTS: {total_bts}\n"
    summary += f"  Total UP Ports: {total_up}\n"
    summary += f"  Total DOWN Ports: {total_down}\n"
    if down_bts:
        summary += f"  BTS with issues: {', '.join(down_bts)}\n"
    
    return summary


# -----------------------------------------------------------------------------
# MEGATRON Class
# -----------------------------------------------------------------------------
class MegaTron:
    def __init__(self):
        config = load_config()
        api_key = config.get('openai_api_key', '')
        
        if not api_key:
            raise ValueError("No OpenAI API key in con.json")
        
        self.client = openai.OpenAI(api_key=api_key)
        self.report_file = config.get('report_file', 'monitoring_report.json')
        self.aliases = load_aliases()
        
        # Network tools
        self.network_tools = [
            {
                "type": "function",
                "function": {
                    "name": "search_areas",
                    "description": "Search for ports serving a specific area/estate",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "area_name": {"type": "string"},
                            "status_filter": {"type": "string", "enum": ["UP", "DOWN", "ALL"]}
                        },
                        "required": ["area_name", "status_filter"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "search_bts_ports",
                    "description": "Get ports for a specific BTS device",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "bts_name": {"type": "string"},
                            "status_filter": {"type": "string", "enum": ["UP", "DOWN", "ALL"]}
                        },
                        "required": ["bts_name", "status_filter"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "get_bts_router_link",
                    "description": "Get what link a BTS is running on",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "bts_name": {"type": "string"}
                        },
                        "required": ["bts_name"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "list_bts_areas",
                    "description": "List all areas served by a BTS",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "bts_name": {"type": "string"}
                        },
                        "required": ["bts_name"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "get_network_summary",
                    "description": "Get overall network summary",
                    "parameters": {
                        "type": "object",
                        "properties": {}
                    }
                }
            }
        ]
        
        # Build alias context for AI
        alias_context = self._build_alias_context()
        
        self.system_prompt = f"""You are MEGATRON, a NETWORK OPERATIONS assistant for an ISP.

{alias_context}

AVAILABLE TOOLS:
- search_areas: Find ports serving an area/estate
- search_bts_ports: Get ports for a BTS (UP/DOWN/ALL)
- get_bts_router_link: Get what link a BTS uses
- list_bts_areas: List areas served by a BTS
- get_network_summary: Overall network stats

CRITICAL RULES:
1. Check the ALIASES above to determine if a name is a BTS or an AREA
2. If name is BTS type → Use search_bts_ports or get_bts_router_link
3. If name is area type or area_keyword → Use search_areas
4. "how many ports down at X" where X is BTS → search_bts_ports with status_filter=DOWN
5. "how many ports serving X" where X is area → search_areas
6. Be direct and accurate
        """
    
    def _build_alias_context(self) -> str:
        """Build alias context for AI prompt"""
        lines = ["KNOWN ALIASES:"]
        
        bts_aliases = []
        area_aliases = []
        
        for key, alias in self.aliases.get('aliases', {}).items():
            alias_type = alias.get('type', 'unknown')
            full_name = alias.get('full_name', key)
            
            if alias_type == 'bts':
                bts_aliases.append(f"  • '{key}' → BTS: {full_name}")
            elif alias_type in ['area', 'area_keyword']:
                area_aliases.append(f"  • '{key}' → AREA: {full_name}")
        
        if bts_aliases:
            lines.append("BTS NAMES:")
            lines.extend(bts_aliases)
        
        if area_aliases:
            lines.append("\nAREA NAMES:")
            lines.extend(area_aliases)
        
        return "\n".join(lines)
    
    def query(self, user_input: str) -> str:
        """Main query handler"""
        
        # Check for customer query
        username = extract_username(user_input)
        
        if username:
            print(f"\n   👤 Customer query detected: {username}")
            print(f"   🔄 Calling external customer_ai.py...\n")
            return self.call_customer_ai(user_input)
        
        # Network query
        return self.query_network(user_input)
    
    def call_customer_ai(self, user_input: str) -> str:
        """Call customer_ai.py externally"""
        try:
            from customer_ai import CustomerAI
            customer_ai = CustomerAI()
            return customer_ai.chat(user_input)
        except Exception as e:
            return f"❌ Error calling CustomerAI: {str(e)}"
    
    def query_network(self, user_input: str) -> str:
        """Handle network queries"""
        messages = [{"role": "system", "content": self.system_prompt}]
        messages.append({"role": "user", "content": user_input})
        
        try:
            response = self.client.chat.completions.create(
                model="gpt-4o",
                messages=messages,
                tools=self.network_tools,
                tool_choice="auto",
                temperature=0.3
            )
            
            response_message = response.choices[0].message
            
            if response_message.tool_calls:
                messages.append(response_message)
                
                data = load_network_data(self.report_file)
                
                for tool_call in response_message.tool_calls:
                    function_name = tool_call.function.name
                    function_args = json.loads(tool_call.function.arguments)
                    
                    print(f"   🔧 Calling: {function_name}({function_args})")
                    
                    if function_name == "search_areas":
                        result = search_areas(data, **function_args, aliases=self.aliases)
                    elif function_name == "search_bts_ports":
                        result = search_bts_ports(data, **function_args)
                    elif function_name == "get_bts_router_link":
                        result = get_bts_router_link(data, **function_args)
                    elif function_name == "list_bts_areas":
                        result = list_bts_areas(data, **function_args)
                    elif function_name == "get_network_summary":
                        result = get_network_summary(data)
                    else:
                        result = "Unknown function"
                    
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": result
                    })
                
                final_response = self.client.chat.completions.create(
                    model="gpt-4o",
                    messages=messages,
                    temperature=0.3,
                    max_tokens=500
                )
                
                return final_response.choices[0].message.content
            
            return response_message.content or "I'm not sure how to help."
            
        except Exception as e:
            return f"❌ Error: {str(e)}"


# -----------------------------------------------------------------------------
# Main
# -----------------------------------------------------------------------------
def main():
    print("=" * 60)
    print("🤖 MEGATRON - Network Operations Assistant")
    print("=" * 60)
    print("Type 'quit' to exit\n")
    
    try:
        assistant = MegaTron()
    except ValueError as e:
        print(f"❌ {e}")
        return
    
    print("💡 MEGATRON: Ready.\n")
    
    while True:
        try:
            user_input = input("❓ You: ").strip()
            
            if not user_input:
                continue
            if user_input.lower() in ['quit', 'exit', 'q']:
                print("\n👋 Goodbye!")
                break
            
            print()
            response = assistant.query(user_input)
            print(f"\n💡 MEGATRON: {response}")
            print("\n" + "-" * 60)
            
        except KeyboardInterrupt:
            print("\n\n👋 Goodbye!")
            break
        except Exception as e:
            print(f"\n❌ Error: {e}")

if __name__ == "__main__":
    main()
