"""Jaafar's sortie state machine on its own (ATH-401): no processes, no broker.

The dock contacts are set by hand here, which is what simulation/dock.py does in the full system.
The full cycle with real robot processes and a real broker is in tests/test_sortie.py.
"""
import pytest

from robotics.sortie import DockInputs, SortieError, SortieManager
from simulation.config import SortieSetup

BAY = (-6.0, 0.0, 0.0)


class Harness:
    def __init__(self, **setup):
        self.sent, self.events, self.now = [], [], 0.0
        self.fail_send = None
        self.sm = SortieManager(setup=SortieSetup(profile="operational_rescue", **setup), send=self.send,
                                assign=lambda waypoints: "plan-1", event=lambda c, s, d: self.events.append(c),
                                changed=lambda: None, inside=lambda x, y: True)
        self.inputs = DockInputs(in_bay=True)

    def send(self, name, params):
        if self.fail_send:
            raise SortieError(self.fail_send)
        self.sent.append((name, params))
        return f"cmd-{len(self.sent)}"

    def tick(self, seconds=0.05, moving=False):
        for _ in range(max(1, round(seconds / 0.05))):
            self.now += 0.05
            self.sm.tick(self.now, self.inputs, BAY, moving)

    def scout(self, kind, payload, session="s-1"):
        self.sm.observe(kind, payload, session)

    def awake(self):
        """Wake, then let the simulated scout boot and connect."""
        self.sm.request("wake")
        self.tick()
        self.inputs.power_good = True
        self.tick()
        self.inputs.boot_ok = True
        self.tick()
        self.scout("state.robot", {"state": "READY"})
        self.tick()
        assert self.sm.state == "PREPARING", self.sm.reason


def test_a_docked_scout_starts_off_and_jaafar_is_free_to_drive():
    h = Harness()
    h.tick()
    assert h.sm.state == "DOCKED_OFF" and h.sm.link == "off"
    assert not h.sm.holds_position and h.sm.io() == {"wake": False, "lock": True, "cut": False}
    assert h.sent == []  # nothing is ever sent to a powered-off scout


def test_wake_is_a_dock_pulse_not_a_message():
    h = Harness(wake_pulse_s=0.2)
    h.sm.request("wake")
    h.tick()
    assert h.sm.state == "WAKING" and h.sm.io()["wake"] and h.sent == []
    h.tick(0.3)
    assert not h.sm.io()["wake"]  # the pulse ends by itself
    assert "WAKE_SIGNAL_SENT" in h.events


def test_invalid_transitions_are_refused_with_a_reason():
    h = Harness()
    for action, why in (("deploy", "wake Sfaroot first"), ("recall", "not out of the bay"),
                        ("acknowledge", "no fault"), ("clear_plan", "no mission is prepared")):
        with pytest.raises(SortieError, match=why):
            h.sm.request(action)
    h.sm.request("wake")
    with pytest.raises(SortieError, match="already in progress"):
        h.sm.request("wake")  # a duplicate wake does not pulse twice
    assert h.sm.attempt == 1


def test_no_power_good_retries_then_aborts():
    h = Harness(wake_timeout_s=1, wake_retries=1)
    h.sm.request("wake")
    h.tick(1.2)
    assert h.sm.attempt == 2 and "WAKE_RETRY" in h.events
    h.tick(1.2)
    assert h.sm.state == "SORTIE_ABORTED" and "attempt 2" in h.sm.reason
    assert h.sm.lock  # the scout stays locked in the bay
    assert not h.sm.holds_position


def test_a_scout_that_hangs_while_booting_aborts_the_sortie():
    h = Harness(wake_timeout_s=1)
    h.sm.request("wake")
    h.tick()
    h.inputs.power_good = True
    h.tick(1.2)
    assert h.sm.state == "SORTIE_ABORTED" and "did not finish booting" in h.sm.reason


def test_deploy_needs_jaafar_stationary_and_releases_the_lock():
    h = Harness()
    h.awake()
    assert h.sm.holds_position  # Jaafar keeps the bay where Sfaroot will return to
    h.sm.jaafar_moving = True
    assert "stationary" in h.sm.blocked()["deploy"]
    h.tick(moving=False)
    h.sm.request("deploy")
    assert not h.sm.lock and h.sent[-1][0] == "SCOUT_DEPLOY"
    exit_point = h.sent[-1][1]["exit"]
    assert exit_point == {"x_m": -7.0, "y_m": 0.0}  # behind Jaafar: the rear hatch


def test_a_deploy_command_that_cannot_be_sent_keeps_the_scout_locked():
    h = Harness()
    h.awake()
    h.fail_send = "not connected to the broker"
    h.sm.request("deploy")
    assert h.sm.state == "SORTIE_ABORTED" and h.sm.lock


def test_an_unanswered_deploy_aborts_and_relocks(monkeypatch):
    h = Harness()
    h.awake()
    h.sm.request("deploy")
    h.sm.pending.sent_at -= 10  # no ack within ACK_TIMEOUT_S (wall clock)
    h.tick()
    assert h.sm.state == "SORTIE_ABORTED" and h.sm.lock


def deployed(h):
    h.awake()
    h.sm.request("deploy")
    h.scout("sim.command.ack", {"command_id": "cmd-1", "status": "accepted"})
    h.inputs.in_bay = False
    h.scout("sim.command.ack", {"command_id": "cmd-1", "status": "completed"})
    h.tick()
    assert h.sm.state == "COOPERATING", h.sm.reason


def test_recall_returns_to_jaafars_current_bay():
    h = Harness()
    deployed(h)
    h.sm.request("recall")
    name, params = h.sent[-1]
    assert name == "SCOUT_RETURN" and params["bay"] == {"x_m": -6.0, "y_m": 0.0, "yaw_rad": 0.0}
    assert h.sm.state == "RENDEZVOUS"


def test_docking_is_confirmed_only_by_the_bay_sensor():
    h = Harness(recover_timeout_s=2)
    deployed(h)
    h.sm.request("recall")
    h.scout("sim.command.ack", {"command_id": "cmd-2", "status": "accepted"})
    h.scout("state.robot", {"state": "DOCKING"})
    h.tick()
    h.scout("sim.command.ack", {"command_id": "cmd-2", "status": "completed"})  # the scout says it stopped
    h.tick(2.5)
    assert h.sm.state == "MECH_FAULT" and not h.sm.lock  # no false docking, no shutdown
    assert all(name != "SCOUT_SHUTDOWN" for name, _ in h.sent)


def test_a_failed_save_is_reported_and_the_scout_keeps_its_data():
    h = Harness()
    deployed(h)
    h.sm.request("recall")
    h.scout("state.robot", {"state": "DOCKING"})
    h.tick()
    h.scout("sim.command.ack", {"command_id": "cmd-2", "status": "completed"})
    h.inputs.in_bay = True
    h.tick()
    h.scout("state.robot", {"state": "SECURED"})
    h.tick()
    assert h.sent[-1][0] == "SCOUT_SHUTDOWN" and h.sm.state == "SYNCING"
    h.scout("sim.command.ack", {"command_id": "cmd-3", "status": "failed", "detail": "sortie record not saved"})
    h.tick()
    assert h.sm.state == "SYNC_INCOMPLETE"
    assert h.sm.io()["cut"] is False  # power is not cut on unsaved data
    assert h.sm.blocked()["shutdown"] is None  # the operator may retry


def test_acknowledging_a_fault_with_the_scout_powered_in_the_bay_is_an_explicit_power_cut():
    h = Harness()
    h.awake()
    h.sm._fail("POWER_FAULT", "no HALT_OK")
    h.sm.request("acknowledge")
    assert h.sm.state == "DOCKED_OFF" and h.sm.io()["cut"]
    assert "SCOUT_POWER_CUT" in h.events
    h.inputs.power_good = False
    h.tick()
    assert not h.sm.io()["cut"]


def test_acknowledge_is_refused_while_the_scout_is_powered_outside_the_bay():
    h = Harness()
    deployed(h)
    h.sm._fail("R02_UNRECOVERED", "lost")
    assert "recall it first" in h.sm.blocked()["acknowledge"]


def test_the_v1_state_sortie_payload_stays_within_the_accepted_contract():
    h = Harness()
    payload = h.sm.contract_state()
    assert set(payload) == {"state", "previous", "reason", "attempt", "plan_version"}
    assert payload["attempt"] >= 1 and payload["reason"]


def test_a_preparing_timeout_shuts_down_only_a_safely_recoverable_scout():
    """D-42 as accepted (2026-12-18): orderly shutdown only with Sfaroot in the bay and locked;
    the timeout and any refusal stay recorded as events."""
    h = Harness(prepare_timeout_s=1.0)
    h.awake()
    h.tick(1.2)
    assert "SCOUT_NOT_DEPLOYED" in h.events and h.sm.state == "SYNCING"
    assert h.sent[-1][0] == "SCOUT_SHUTDOWN"

    h = Harness(prepare_timeout_s=1.0)
    h.awake()
    h.inputs.in_bay = False  # e.g. a faulty bay sensor
    h.tick(1.2)
    assert "SCOUT_NOT_DEPLOYED" in h.events and "SCOUT_SHUTDOWN_REFUSED" in h.events
    assert h.sm.state == "MECH_FAULT" and all(name != "SCOUT_SHUTDOWN" for name, _ in h.sent)


def test_jaafar_is_free_while_the_scout_explores_but_stationary_for_deploy_and_return():
    """Owner ruling 2026-12-18 (D-39 not accepted): stationary for deployment and from the recall to
    the end of docking, free while Sfaroot explores; a recall waits until Jaafar has stopped."""
    h = Harness()
    h.awake()
    assert h.sm.holds_position  # deployment: Jaafar stays put
    h.sm.request("deploy")
    h.scout("sim.command.ack", {"command_id": "cmd-1", "status": "accepted"})
    h.inputs.in_bay = False
    h.scout("sim.command.ack", {"command_id": "cmd-1", "status": "completed"})
    h.tick()
    assert h.sm.state == "COOPERATING", h.sm.reason
    assert not h.sm.holds_position  # Sfaroot explores; Jaafar may explore too
    h.tick(moving=True)
    with pytest.raises(SortieError, match="stationary"):
        h.sm.request("recall")
    assert h.sm.state == "COOPERATING"
    h.tick(moving=False)
    h.sm.request("recall")
    assert h.sm.state == "RENDEZVOUS" and h.sm.holds_position  # final return and docking: stationary
