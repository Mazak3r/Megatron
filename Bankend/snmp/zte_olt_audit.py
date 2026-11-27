import asyncio
from zte_olt_audit import get_pon_ports, get_pon_ports_summary, format_pon_ports_table

async def my_program():
    # Get ports from a specific OLT
    ports = await get_pon_ports("10.99.99.992", "It5rD2Juqoag")
    
    # Process the data
    for port in ports:
        if port['status'] == 'DOWN':
            print(f"Alert: Port {port['location']} is down!")

# Run your program
asyncio.run(my_program())
