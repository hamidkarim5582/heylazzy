"""The `AgentModel` interface every model adapter implements.

Built in M4:

    class AgentModel(Protocol):
        async def next_action(self, task: str, screenshot_png: bytes, ui_tree: str,
                              history: list[Step]) -> Action: ...

No module outside `agent/models/` may import a provider SDK directly.
"""
