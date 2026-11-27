#!/usr/bin/env python3
"""
CSV Search Tool — Search names, addresses, or get all ONUs on a board/port
Reads ZTE OLT.csv
"""

import pandas as pd
import os
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CSV_PATH = os.path.join(SCRIPT_DIR, "ZTE OLT.csv")

def load_csv():
    if not os.path.exists(CSV_PATH):
        print(f"❌ CSV not found: {CSV_PATH}")
        sys.exit(1)
    df = pd.read_csv(CSV_PATH)
    df.columns = [col.strip() for col in df.columns]
    return df

def search_by_name(df, name):
    """Search by name (case insensitive, partial match)"""
    matches = df[df['Name'].str.lower().str.contains(name.lower(), na=False)]
    return matches

def search_by_address(df, address):
    """Search by address (if Address column exists)"""
    if 'Address' not in df.columns:
        return pd.DataFrame()
    matches = df[df['Address'].str.lower().str.contains(address.lower(), na=False)]
    return matches

def get_board_port(df, olt, board, port):
    """Get all ONUs on a specific OLT + Board + Port"""
    matches = df[
        (df['OLT'].str.lower() == olt.lower()) &
        (df['Board'].astype(str) == str(board)) &
        (df['Port'].astype(str) == str(port))
    ]
    return matches

def display_results(df, search_desc=""):
    if df.empty:
        print(f"❌ No results found{' for ' + search_desc if search_desc else ''}")
        return
    
    print(f"\n{'='*80}")
    print(f"Found {len(df)} result(s){' for ' + search_desc if search_desc else ''}")
    print(f"{'='*80}")
    
    # Show columns
    columns = ['Name', 'SN', 'OLT', 'Board', 'Port', 'Allocated ONU', 'PON Type']
    if 'Address' in df.columns:
        columns.append('Address')
    
    for _, row in df.iterrows():
        print(f"\n📡 {row.get('Name', 'N/A')}")
        print(f"   Serial: {row.get('SN', 'N/A')}")
        print(f"   OLT: {row.get('OLT', 'N/A')}")
        print(f"   Board: {row.get('Board', 'N/A')} | Port: {row.get('Port', 'N/A')} | ONU ID: {row.get('Allocated ONU', 'N/A')}")
        print(f"   Type: {row.get('PON Type', 'N/A')}")
        if 'Address' in df.columns:
            print(f"   Address: {row.get('Address', 'N/A')}")

def main():
    df = load_csv()
    
    print("=" * 60)
    print("📋 ZTE OLT CSV Search")
    print("=" * 60)
    print(f"Total records: {len(df)}")
    print(f"Columns: {', '.join(df.columns)}")
    print()
    
    while True:
        print("\n" + "-" * 40)
        print("Options:")
        print("  1. Search by Name")
        print("  2. Search by Address")
        print("  3. Get Board/Port ONUs")
        print("  4. Show all OLTs")
        print("  5. Quit")
        
        choice = input("\nSelect option (1-5): ").strip()
        
        if choice == '1':
            name = input("Enter name (partial OK): ").strip()
            results = search_by_name(df, name)
            display_results(results, f"name '{name}'")
        
        elif choice == '2':
            if 'Address' not in df.columns:
                print("❌ No 'Address' column in CSV")
                continue
            address = input("Enter address (partial OK): ").strip()
            results = search_by_address(df, address)
            display_results(results, f"address '{address}'")
        
        elif choice == '3':
            olt = input("Enter OLT name: ").strip()
            board = input("Enter Board: ").strip()
            port = input("Enter Port: ").strip()
            results = get_board_port(df, olt, board, port)
            display_results(results, f"{olt} Board {board} Port {port}")
        
        elif choice == '4':
            print("\nAvailable OLTs:")
            for olt in sorted(df['OLT'].dropna().unique()):
                count = len(df[df['OLT'] == olt])
                print(f"  {olt} ({count} ONUs)")
        
        elif choice == '5':
            print("Goodbye!")
            break
        
        else:
            print("Invalid option")

if __name__ == "__main__":
    main()

