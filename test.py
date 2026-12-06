from prydwen import Prydwen
from src.hsr_guide import HSR_Guide
import asyncio 

async def main():
    guide = HSR_Guide()
    card= await guide.render_build_card("bronya")
    

asyncio.run(main())