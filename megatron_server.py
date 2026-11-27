#!/usr/bin/env python3
"""
MEGATRON - Network Operations Server with Session Support
HTTP API for querying network and customer data
"""

import json
import os
import sys
import uuid
import logging
import threading
from typing import Dict, Any, Optional, List
from datetime import datetime, timedelta
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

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
# Import Network Assistant and Customer AI
# -----------------------------------------------------------------------------
from network_assistant import NetworkAssistant, extract_username
from customer_ai import CustomerAI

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
# Session Manager
# -----------------------------------------------------------------------------
class SessionManager:
    """Manages chat sessions for multiple clients"""
    
    def __init__(self, timeout_minutes: int = 30):
        self.sessions: Dict[str, Dict] = {}
        self.timeout = timedelta(minutes=timeout_minutes)
        self.lock = threading.Lock()
    
    def create_session(self) -> str:
        """Create a new session and return session_id"""
        session_id = str(uuid.uuid4())[:12]
        
        with self.lock:
            self.sessions[session_id] = {
                "created_at": datetime.now(),
                "last_active": datetime.now(),
                "messages": [],  # Chat history for this session
                "customer_ai": None,  # Lazy init CustomerAI
                "network_assistant": None  # Lazy init NetworkAssistant
            }
        
        logger.info(f"Session created: {session_id}")
        return session_id
    
    def get_session(self, session_id: str) -> Optional[Dict]:
        """Get session if it exists and not expired"""
        with self.lock:
            session = self.sessions.get(session_id)
            
            if not session:
                return None
            
            # Check timeout
            if datetime.now() - session["last_active"] > self.timeout:
                del self.sessions[session_id]
                logger.info(f"Session expired: {session_id}")
                return None
            
            return session
    
    def update_activity(self, session_id: str):
        """Update last active time"""
        with self.lock:
            if session_id in self.sessions:
                self.sessions[session_id]["last_active"] = datetime.now()
    
    def add_message(self, session_id: str, role: str, content: str):
        """Add message to session history"""
        with self.lock:
            if session_id in self.sessions:
                self.sessions[session_id]["messages"].append({
                    "role": role,
                    "content": content,
                    "timestamp": datetime.now().isoformat()
                })
    
    def get_messages(self, session_id: str) -> List[Dict]:
        """Get chat history for session"""
        session = self.get_session(session_id)
        if session:
            return session["messages"]
        return []
    
    def end_session(self, session_id: str) -> bool:
        """End and remove a session"""
        with self.lock:
            if session_id in self.sessions:
                del self.sessions[session_id]
                logger.info(f"Session ended: {session_id}")
                return True
            return False
    
    def cleanup_expired(self):
        """Remove all expired sessions"""
        now = datetime.now()
        with self.lock:
            expired = [
                sid for sid, s in self.sessions.items()
                if now - s["last_active"] > self.timeout
            ]
            for sid in expired:
                del self.sessions[sid]
                logger.info(f"Session cleaned up: {sid}")


# -----------------------------------------------------------------------------
# Megatron Handler
# -----------------------------------------------------------------------------
class MegatronHandler(BaseHTTPRequestHandler):
    """HTTP request handler for Megatron"""
    
    session_manager = SessionManager(timeout_minutes=30)
    network_assistant = None  # Shared instance
    customer_ai = None  # Shared instance
    
    def log_message(self, format, *args):
        """Override to use our logger"""
        logger.info(f"HTTP: {format % args}")
    
    def _send_json(self, data: Dict, status: int = 200):
        """Send JSON response"""
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'POST, GET, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()
        
        response = json.dumps(data, default=str)
        self.wfile.write(response.encode('utf-8'))
    
    def _read_body(self) -> Dict:
        """Read and parse JSON body"""
        content_length = int(self.headers.get('Content-Length', 0))
        
        if content_length == 0:
            return {}
        
        body = self.rfile.read(content_length)
        
        try:
            return json.loads(body.decode('utf-8'))
        except json.JSONDecodeError:
            return {}
    
    def do_OPTIONS(self):
        """Handle CORS preflight"""
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'POST, GET, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()
    
    def do_GET(self):
        """Handle GET requests"""
        parsed = urlparse(self.path)
        path = parsed.path
        
        if path == '/health':
            self._send_json({
                "status": "OK",
                "service": "MEGATRON",
                "version": "1.0",
                "active_sessions": len(self.session_manager.sessions),
                "timestamp": datetime.now().isoformat()
            })
        
        elif path == '/sessions':
            # List active sessions (admin only in production)
            sessions = []
            for sid, s in self.session_manager.sessions.items():
                sessions.append({
                    "session_id": sid,
                    "created_at": s["created_at"].isoformat(),
                    "last_active": s["last_active"].isoformat(),
                    "message_count": len(s["messages"])
                })
            self._send_json({"sessions": sessions})
        
        else:
            self._send_json({"error": "Not found"}, status=404)
    
    def do_POST(self):
        """Handle POST requests"""
        parsed = urlparse(self.path)
        path = parsed.path
        body = self._read_body()
        
        if path == '/start_session':
            self._handle_start_session()
        
        elif path == '/query':
            self._handle_query(body)
        
        elif path == '/end_session':
            self._handle_end_session(body)
        
        else:
            self._send_json({"error": "Not found"}, status=404)
    
    def _handle_start_session(self):
        """Create new session"""
        session_id = self.session_manager.create_session()
        
        self._send_json({
            "success": True,
            "session_id": session_id,
            "message": "Session created. Use this session_id for queries."
        })
    
    def _handle_query(self, body: Dict):
        """Process a query in a session"""
        session_id = body.get("session_id", "")
        question = body.get("question", "").strip()
        
        if not session_id:
            self._send_json({"success": False, "error": "session_id required"}, status=400)
            return
        
        if not question:
            self._send_json({"success": False, "error": "question required"}, status=400)
            return
        
        # Get session
        session = self.session_manager.get_session(session_id)
        if not session:
            self._send_json({"success": False, "error": "Session not found or expired"}, status=404)
            return
        
        # Update activity
        self.session_manager.update_activity(session_id)
        
        # Add user message to history
        self.session_manager.add_message(session_id, "user", question)
        
        # Process query
        try:
            answer = self._process_query(question, session_id)
            
            # Add assistant response to history
            self.session_manager.add_message(session_id, "assistant", answer)
            
            self._send_json({
                "success": True,
                "session_id": session_id,
                "answer": answer,
                "message_count": len(self.session_manager.get_messages(session_id))
            })
            
        except Exception as e:
            logger.error(f"Query processing failed: {e}", exc_info=True)
            self._send_json({
                "success": False,
                "error": str(e)
            }, status=500)
    
    def _handle_end_session(self, body: Dict):
        """End a session"""
        session_id = body.get("session_id", "")
        
        if not session_id:
            self._send_json({"success": False, "error": "session_id required"}, status=400)
            return
        
        if self.session_manager.end_session(session_id):
            self._send_json({"success": True, "message": "Session ended"})
        else:
            self._send_json({"success": False, "error": "Session not found"}, status=404)
    
    def _process_query(self, question: str, session_id: str) -> str:
        """Process query - route to network or customer"""
        
        # Check for customer query
        username = extract_username(question)
        
        if username:
            print(f"\n   👤 Customer query: {username} (Session: {session_id})")
            return self._process_customer_query(question, session_id)
        
        # Network query
        return self._process_network_query(question, session_id)
    
    def _process_network_query(self, question: str, session_id: str) -> str:
        """Process network query"""
        if not MegatronHandler.network_assistant:
            MegatronHandler.network_assistant = NetworkAssistant()
        
        return MegatronHandler.network_assistant.query(question)
    
    def _process_customer_query(self, question: str, session_id: str) -> str:
        """Process customer query"""
        if not MegatronHandler.customer_ai:
            MegatronHandler.customer_ai = CustomerAI()
        
        return MegatronHandler.customer_ai.chat(question)


# -----------------------------------------------------------------------------
# Megatron Server
# -----------------------------------------------------------------------------
class MegatronServer:
    """Main server class"""
    
    def __init__(self, host: str = "0.0.0.0", port: int = 8080):
        self.host = host
        self.port = port
        self.server = HTTPServer((host, port), MegatronHandler)
    
    def start(self):
        """Start the server"""
        print("=" * 60)
        print("🌐 MEGATRON - Network Operations Server")
        print("=" * 60)
        print(f"   Host: {self.host}")
        print(f"   Port: {self.port}")
        print(f"   Health: http://{self.host}:{self.port}/health")
        print(f"   Start Session: POST /start_session")
        print(f"   Query: POST /query")
        print(f"   End Session: POST /end_session")
        print("=" * 60)
        print()
        
        try:
            self.server.serve_forever()
        except KeyboardInterrupt:
            print("\n\n👋 Shutting down...")
            self.server.shutdown()


# -----------------------------------------------------------------------------
# Main
# -----------------------------------------------------------------------------
if __name__ == "__main__":
    server = MegatronServer(host="0.0.0.0", port=8080)
    server.start()
