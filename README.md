# MEGATRON — Network Operations AI Assistant

A conversational AI assistant for fiber ISP technical support agents — turning natural language questions into live network diagnostics.

## Table of Contents

- Overview

- Project Structure

- Key Features

- Architecture

- Prerequisites

- Running the Server
 
- Frontend

- License

- About this project


## Overview

MEGATRON is a production-ready Flask server that exposes an AI assistant for fiber ISP network operations. It is designed for technical support agents (not end customers) and combines two brains:

- CustomerAI — per-customer diagnostics, router management, and troubleshooting via OpenAI function calling.

- NetworkAssistant — network-wide queries about BTS, OLTs, ports, links, and area coverage.

A lightweight search_csv / port-check module handles fast CSV-based port lookups before falling back to full AI diagnostics. A single-page chat frontend talks to the server over a clean JSON API.

One-line pitch: Ask "what's wrong with abed_roland?" — get a full diagnostic: status, signal, OLT/Board/Port, outage reason, and a recommended action, in seconds.

```text

megatron_recovered/
├── index.html                     # Single-page chat frontend
└── Backend/                       # Backend (Flask + AI modules)
    ├── LICENSE
    ├── requirements.txt
    ├── megatron_server.py         # Flask entrypoint: sessions + routing
    ├── customer_ai.py             # CustomerAI (OpenAI tools for a customer)
    ├── network_assistant.py       # NetworkAssistant (network-wide queries)
    ├── megatron.py                # CLI / alternate entrypoint
    ├── minitron_client.py         # Auth client for MiniTron API
    ├── minitron_lookup.py         # Backend lookups (lookup, onu_*, etc.)
    ├── search_csv.py              # CSV-based port/area search helpers
    ├── monitor.py                 # Network monitoring/report generation
    ├── board_config.json          # OLT/Board/Port board configuration
    ├── search_aliases.json        # Area/BTS alias map for search
    ├── tron.json                  # Runtime config (API keys, model)
    ├── snmp/                      # SNMP helpers for OLT and Router polling
    └── megatron_YYYYMMDD.log      # Daily server log (created at runtime) 
 
```
    
## Key Features

### Network Infrastructure Queries

- Port counts at a BTS ("How many ports are down at ATLANTIS2?")

- Area/estate coverage ("What areas does RCE serve?")

- Link status and network summaries

### Customer Troubleshooting

- Full diagnostic reports from just a username

- Plan, expiry, MAC, phone, address lookups

- Connection status, signal levels, and outage reasons

## Port Fault Diagnosis (Hallucination-Proof)

MEGATRON distinguishes four distinct fault classes and never confuses them:

| Report Signal | Meaning | Action |
| :--- | :--- | :--- |
| **PON Port is currently down** | The PON port itself is down | Escalate to NOC |
| **Low client availability** | Capacity/flag issue, port still up | Investigate |
| **Loss of Signal (LOS)** | Fiber/optical issue at customer end | Dispatch technician |
| **Power failure indicators** | Customer-side power issue | Ask customer to check power |

## Live Router Management (ONU/CPE)

- List devices connected to a customer's WiFi

- Read or change WiFi SSID and password

- Stream real-time download/upload traffic (60s sample)

- All operations wrapped in a 5-minute thread timeout

## Fast Port Check

A CSV-based lookup answers "is X's port up?" almost instantly. If the user isn't in the CSV, it transparently falls back to full CustomerAI diagnostics.

## Session Memory & Follow-ups

- Thread-safe SessionManager with per-session AI instances

- 60-minute idle timeout

- Remembers last prompt — "Would you like more details? (yes/no)" is understood contextually

## Guardrails

- Never invents outage causes — quotes the backend Explanation verbatim

- Never displays CPE IPs

- Every router operation has a hard 5-minute timeout

- Capability questions get a canned, curated response


```mermaid


flowchart TB
    subgraph Browser["Browser (index.html)"]
        UI["Chat UI + Session state"]
    end

    subgraph Flask["Flask Server (megatron_server.py)"]
        SM["SessionManager (thread-safe, 60-min TTL)"]
        CAI["CustomerAI (per-sess)"]
        NA["NetworkAssistant (per-sess)"]
        Tools["minitron_lookup / search_csv / snmp<br/>(lookup, onu_scan, onu_wifi, OLT data)"]

        CAI --> Tools
        NA --> Tools
    end

    Ext["OpenAI GPT-4o + ISP Backend"]

    UI -->|"REST (JSON)"| Flask
    Flask --> Ext
    
```

## Routing priority inside /query:

- Capability check → canned "What can you do?" response
- Follow-up check → resolves yes/no from the previous prompt
- Port check shortcut → if username + "port" and the customer is in the CSV
- CustomerAI → if a username was extracted
- NetworkAssistant → everything else


## Prerequisites

- Python 3.9+
- pip packages (see requirements.txt):

```text
flask
flask-cors
openai>=1.0

```
- An OpenAI API key (GPT-4o access)
- A MiniTron API token stored at ~/.minitron_token
- Network access to your ISP's OLT/ONU management plane (for router operations)



## Running the Server

```bash
cd ~/megatron/Bankend
python3 megatron_server.py
```

### Startup banner:

```text

============================================================
🌐 MEGATRON - Network Operations Server (Flask)
============================================================
   📡 Port: 8000
   🔀 Multi-threaded: YES (Flask)
   🔗 Keep-alive: YES

   Health: http://localhost:8000/health

   Endpoints:
   - POST /start_session
   - POST /query
   - POST /end_session
   - GET  /health
   - GET  /sessions
============================================================


```
## Frontend

A single, dependency-free index.html:
- Decepticon-themed dark UI with violet accents
- Auto-resizing composer (Enter to send, Shift+Enter for newline)
- Markdown rendering (fenced code, inline code, bold, italic, links)
- Typing indicator while the server processes
- Session persistence across reloads (validated against /sessions)
- "＋ New" button — calls /end_session then starts fresh
- Online/offline indicator polled every 30 seconds
- Quick-start chips for the most common query types
- Full mobile responsiveness

## License

This project is licensed under the MIT License.

# About This Project

This repo is a portfolio piece — a demonstration of applied AI engineering. The full production system, with live vendor adapters, extended telemetry ingestion, and automated SSH remediation, lives in a private repository and is not included here.

Reach out if you're interested in discussing the production architectur










