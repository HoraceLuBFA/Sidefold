"""Optional interoperability test using the official MCP Python SDK 1.x.
No real Finder writes. Run with PYTHONPATH=src python tests/mcp_smoke.py.
"""

import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from test_service import Service


@asynccontextmanager
async def session(test, *args):
    params = StdioServerParameters(
        command=test.cli[0],
        args=test.cli[1:] + ["mcp", *args],
        env={
            key: test.env[key]
            for key in ("SIDEFOLD_HOME", "SIDEFOLD_DEMO", "PYTHONPATH", "HOME", "PATH")
        },
    )
    async with stdio_client(params) as streams:
        async with ClientSession(*streams) as client:
            info = await client.initialize()
            assert info.serverInfo.name == "sidefold"
            yield client


async def run(test):
    async def invoke(name, **args):
        result = await client.call_tool(name, args)
        assert not result.isError, result.content
        return json.loads(result.content[0].text)

    async with session(test) as client:
        tools = (await client.list_tools()).tools
        assert all(t.annotations.readOnlyHint for t in tools)
        assert len(tools) == 5
        draft = (await invoke("groups"))["draft"]
        assert draft["items"] == [] and draft["root"] == str(test.base / "Dividers")
        assert (await invoke("shares")) == {"shares": [], "automatic": False}
        assert len((await invoke("favorites", query="archive"))["items"]) == 2
        original = (await invoke("favorites"))["items"]
        proposal = await invoke("suggest_groups")
        assert [s["count"] for s in proposal["sections"]] == [3, 2, 2, 1]
        assert proposal["repeats"] == 1
        grouped = await invoke("suggest_groups", combine=True)
        combined = grouped["draft"]
        assert "combineSources" in combined and "starts" not in combined
        assert [s["count"] for s in grouped["sections"]] == [3, 3, 2]
        preview = await invoke("preview_groups", draft=combined)
        assert preview["sections"] == grouped["sections"]
        moves = preview["movePlan"]
        assert moves["count"] == 1 and not moves["manual"]
        assert [r["id"] for r in moves["risks"]] == [original[7]["id"]]
        split = dict(
            draft,
            items=[dict(key="@a", name="Studio"), dict(key="@b", name="Other")],
            starts={"@a": original[0]["id"], "@b": original[3]["id"]},
        )
        plan = await invoke("preview_groups", draft=split)
        assert plan["starts"] == split["starts"]
        assert "movePlan" not in plan
        assert [g["count"] for g in plan["items"]] == [3, 5]
        draft.update(items=[dict(key="@new1", name="Studio")], loose="@new1")
        preview = await invoke("preview_groups", draft=draft)
        assert preview["added"] == 1 and not Path(draft["root"]).exists()
        print("MCP read-only tools and preview passed", flush=True)
    async with session(test, "--write") as client:
        names = {tool.name for tool in (await client.list_tools()).tools}
        assert len(names) == 8 and "share_action" not in names
        error = await client.call_tool(
            "apply_groups", dict(draft=draft, confirm="expired")
        )
        assert error.isError and not Path(draft["root"]).exists()
        result = await invoke("apply_groups", draft=draft, confirm=preview["token"])
        assert result["applied"]
        group = (await invoke("groups"))["groups"][0]
        assert group["count"] == 8
        folder = test.base / "音乐 素材"
        folder.mkdir()
        await invoke(
            "favorite_change",
            action="add",
            rev=result["rev"],
            header=group["id"],
            path=str(folder),
        )
        for op in ("add", "groups"):
            doc = await invoke("favorites")
            assert doc["undo"]["op"] == op
            await invoke(
                "undo",
                id=doc["undo"]["id"],
                version=doc["undo"]["version"],
                rev=doc["rev"],
            )
        assert folder.exists() and len((await invoke("favorites"))["items"]) == 8
        assert (await invoke("groups"))["groups"] == []
        print("MCP group and favorite commits plus reverse undo passed", flush=True)
        split["token"] = (await invoke("groups"))["draft"]["token"]
        plan = await invoke("preview_groups", draft=split)
        await invoke("apply_groups", draft=split, confirm=plan["token"])
        doc = await invoke("favorites")
        assert [r["id"] for r in doc["items"]] == [r["id"] for r in original]
        assert [r["group"] for r in doc["items"]] == ["Studio"] * 3 + ["Other"] * 5
        # Simulate dragging only ordinary bookmarks in the isolated Finder fixture.
        draft = (await invoke("groups"))["draft"]
        draft["items"].reverse()
        plan = await invoke("preview_groups", draft=draft)
        assist = plan["movePlan"]["assisted"]
        followup = assist["draft"]
        assert assist["before"] == "@end"
        fixture = test.root / "example.json"
        initial = fixture.read_bytes()
        rows = json.loads(initial)
        assert [r["id"] for r in rows[1:4]] == assist["drag"]
        fixture.write_text(json.dumps(rows[:1] + rows[4:] + rows[1:4]))
        assert (await invoke("groups"))["draft"]["token"] == followup["token"]
        check = await invoke("preview_groups", draft=followup)
        assert "movePlan" not in check and check["items"] == plan["items"]
        await invoke("apply_groups", draft=followup, confirm=check["token"])
        placed = await invoke("favorites")
        assert placed["undo"]["titlesOnly"] is True
        assert [r["group"] for r in placed["items"]] == ["Other"] * 5 + ["Studio"] * 3
        await invoke(
            "undo",
            id=placed["undo"]["id"],
            version=placed["undo"]["version"],
            rev=placed["rev"],
        )
        assert json.loads(fixture.read_bytes()) == rows[:1] + rows[4:] + rows[1:4]
        fixture.write_bytes(initial)
        doc = await invoke("favorites")
        print("MCP assisted title-only re-preview, commit and undo passed", flush=True)
        await invoke(
            "undo", id=doc["undo"]["id"], version=doc["undo"]["version"], rev=doc["rev"]
        )
        assert (await invoke("favorites"))["items"] == original
        print("MCP divider placement and undo passed", flush=True)
        combined = (await invoke("suggest_groups", combine=True))["draft"]
        plan = await invoke("preview_groups", draft=combined)
        await invoke("apply_groups", draft=combined, confirm=plan["token"])
        doc = await invoke("favorites")
        assert [r["id"] for r in doc["items"]] == [
            original[i]["id"] for i in (0, 1, 2, 3, 4, 7, 5, 6)
        ]
        await invoke(
            "undo", id=doc["undo"]["id"], version=doc["undo"]["version"], rev=doc["rev"]
        )
        assert (await invoke("favorites"))["items"] == original
        print("MCP source suggestions, combine and undo passed", flush=True)
    async with session(test, "--volumes") as client:
        names = {tool.name for tool in (await client.list_tools()).tools}
        assert (
            "share_action" in names and "apply_groups" not in names and len(names) == 6
        )
        print("Independent volume permissions passed", flush=True)


if __name__ == "__main__":
    test = Service()
    try:
        test.setUp()
        asyncio.run(run(test))
    finally:
        test.doCleanups()
