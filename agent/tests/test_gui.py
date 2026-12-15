"""Tests de l'interface graphique : helpers et mécanisme de confirmation.

La fenêtre Tkinter n'est pas créée ici (aucun display dans le bac à sable) :
on teste la présentation des appels et le broker qui permet au thread de
demander l'accord de l'utilisateur.
"""

from __future__ import annotations

import threading

from ollama_mech_agent import gui


def test_format_tool_call_affiche_les_arguments():
    lines = gui.format_tool_call("calculator", {"expression": "2 + 3 * 4"})
    assert lines[0] == "[outil] calculator"
    assert any("2 + 3 * 4" in line for line in lines)


def test_format_tool_call_tronque_les_arguments_longs():
    lines = gui.format_tool_call("read_file", {"path": "x" * 5000})
    assert any("tronqu" in line for line in lines)


def test_format_tool_result_echec():
    lines = gui.format_tool_result({"ok": False, "error": "document introuvable"})
    assert lines == ["[erreur] document introuvable"]


def test_format_tool_result_succes():
    lines = gui.format_tool_result({"ok": True, "value": 14})
    assert lines[0] == "[résultat]"
    assert any("14" in line for line in lines)


def test_format_tool_result_tronque():
    lines = gui.format_tool_result({"ok": True, "data": "y" * 5000})
    assert any("tronqué" in line for line in lines)


def _demande_broker(broker, outcome):
    def ask():
        outcome["approved"] = broker.request("WScript.Echo", "prévisualisation")

    thread = threading.Thread(target=ask, daemon=True)
    thread.start()
    return thread


def test_broker_accepte_la_demande():
    broker = gui.ConfirmationBroker()
    outcome = {}
    thread = _demande_broker(broker, outcome)
    key, script, description = broker._requests.get(timeout=2)
    try:
        assert script == "WScript.Echo"
        assert description == "prévisualisation"
    finally:
        broker.resolve(key, True)
    thread.join(timeout=2)
    assert outcome["approved"] is True


def test_broker_refuse_la_demande():
    broker = gui.ConfirmationBroker()
    outcome = {}
    thread = _demande_broker(broker, outcome)
    key = broker._requests.get(timeout=2)[0]
    broker.resolve(key, False)
    thread.join(timeout=2)
    assert outcome["approved"] is False


def test_broker_annule_les_demandes_en_attente():
    broker = gui.ConfirmationBroker()
    outcome = {}
    thread = _demande_broker(broker, outcome)
    broker._requests.get(timeout=2)
    broker.cancel_all()
    thread.join(timeout=2)
    assert outcome["approved"] is False
