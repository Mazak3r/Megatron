import asyncio
from olt_audit import get_olt_ports, format_ports_output

async def check_olt():
    # Get ports (auto-extracts community)
    ports = await get_olt_ports("10.99.99.992")
    
    # Process the data
    for port in ports:
        if port['status'] == 'DOWN':
            print(f"Alert: Port {port['slot']}/{port['port']} is down!")

asyncio.run(check_olt())
