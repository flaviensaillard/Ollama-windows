import json

import pytest

from ollama_mech_agent.agent import AgentError, MechanicalAgent
from ollama_mech_agent.config import Config
from ollama_mech_agent.tools import TOOL_SCHEMAS, ToolContext, execute_tool


class FakeClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def chat(self, model, messages, **kwargs):
        self.calls.append({"model": model, "messages": messages, **kwargs})
        if not self.responses:
            raise AssertionError("FakeClient: plus de réponses")
        return self.responses.pop(0)


def make_agent(tmp_path, responses, max_steps=5):
    config = Config(
        host="http://127.0.0.1:11434",
        model="test-model",
        num_ctx=4096,
        max_steps=max_steps,
        workspace=tmp_path,
    )
    context = ToolContext(tmp_path)
    client = FakeClient(responses)

    def executor(name, arguments):
        return execute_tool(name, arguments, context)

    agent = MechanicalAgent(client=client, config=config, tool_executor=executor)
    return agent, client, context


def test_tool_call_then_final_answer(tmp_path):
    responses = [
        {
            "message": {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "function": {
                            "name": "calculator",
                            "arguments": {"expression": "2 + 3 * 4"},
                        }
                    }
                ],
            }
        },
        {"message": {"role": "assistant", "content": "Le résultat est 14."}},
    ]
    agent, client, context = make_agent(tmp_path, responses)

    answer = agent.run("Calcule 2 + 3 × 4")

    assert answer == "Le résultat est 14."
    assert len(client.calls) == 2
    assert client.calls[1]["tools"] == TOOL_SCHEMAS
    tool_message = agent.messages[-2]
    assert tool_message["role"] == "tool"
    assert tool_message["tool_name"] == "calculator"
    assert json.loads(tool_message["content"])["result"] == 14


def test_multiple_tool_calls_in_one_turn(tmp_path):
    responses = [
        {
            "message": {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "function": {
                            "name": "calculator",
                            "arguments": {"expression": "1 + 1"},
                        }
                    },
                    {
                        "function": {
                            "name": "calculator",
                            "arguments": {"expression": "2 + 2"},
                        }
                    },
                ],
            }
        },
        {"message": {"role": "assistant", "content": "Les deux calculs sont faits."}},
    ]
    agent, _, _ = make_agent(tmp_path, responses)
    assert agent.run("deux calculs") == "Les deux calculs sont faits."
    tool_messages = [m for m in agent.messages if m.get("role") == "tool"]
    assert len(tool_messages) == 2
    assert json.loads(tool_messages[0]["content"])["result"] == 2
    assert json.loads(tool_messages[1]["content"])["result"] == 4


def test_unknown_tool_returns_error_to_model(tmp_path):
    responses = [
        {
            "message": {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {"function": {"name": "does_not_exist", "arguments": {}}}
                ],
            }
        },
        {"message": {"role": "assistant", "content": "Je n'ai pas pu faire ça."}},
    ]
    agent, _, _ = make_agent(tmp_path, responses)
    assert agent.run("test") == "Je n'ai pas pu faire ça."
    tool_message = [m for m in agent.messages if m.get("role") == "tool"][0]
    assert "Outil inconnu" in json.loads(tool_message["content"])["error"]


def test_max_steps_stops_cleanly(tmp_path):
    responses = [
        {
            "message": {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {"function": {"name": "calculator", "arguments": {"expression": "1"}}}
                ],
            }
        },
        {
            "message": {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {"function": {"name": "calculator", "arguments": {"expression": "1"}}}
                ],
            }
        },
    ]
    agent, _, _ = make_agent(tmp_path, responses, max_steps=2)
    answer = agent.run("boucle")
    assert "2 étapes" in answer


def test_empty_answer_raises(tmp_path):
    agent, _, _ = make_agent(tmp_path, [{"message": {"role": "assistant", "content": ""}}])
    with pytest.raises(AgentError):
        agent.run("rien")


def test_clear_history_keeps_system_prompt(tmp_path):
    agent, _, _ = make_agent(
        tmp_path, [{"message": {"role": "assistant", "content": "ok"}}]
    )
    agent.run("salut")
    assert len(agent.messages) > 1
    agent.clear_history()
    assert len(agent.messages) == 1
    assert agent.messages[0]["role"] == "system"
