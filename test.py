from prydwen import Prydwen
import asyncio 

async def main():
    async with Prydwen.StarRail() as hsr:
        build=await hsr.character_build("acheron")

        print(build.model_dump_json(indent=2))

asyncio.run(main())