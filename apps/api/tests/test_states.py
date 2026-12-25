import pytest

from app.core.enums import State
from app.core.states import TERMINAL, TRANSITIONS, Event, next_state

SECTION_3_1 = {
    "CREATED": {"CONSENTED", "EXPIRED"},
    "CONSENTED": {"INTERVIEWING"},
    "INTERVIEWING": {"CONFIRMING"},
    "CONFIRMING": {"INTERVIEWING", "DOCUMENTS"},
    "DOCUMENTS": {"COAPPLICANT_PENDING"},
    "COAPPLICANT_PENDING": {"CHECKING"},
    "CHECKING": {"KYC_QUEUED", "CREDIT_REVIEW", "DECLINED"},
    "CREDIT_REVIEW": {"KYC_QUEUED", "DECLINED"},
    "KYC_QUEUED": {"KYC_IN_CALL"},
    "KYC_IN_CALL": {"AUDIT_QUEUED", "KYC_QUEUED", "DECLINED"},
    "AUDIT_QUEUED": {"OFFERED", "KYC_QUEUED"},
    "OFFERED": {"ACCEPTED", "EXPIRED"},
    "ACCEPTED": {"DISBURSED_SIMULATED"},
    "DISBURSED_SIMULATED": {"COOLING_OFF_EXITED", "ACTIVE"},
}
BEFORE_ACCEPTED = set(SECTION_3_1) - {"ACCEPTED", "DISBURSED_SIMULATED"}


def test_section_3_1_transition_table_is_exact():
    actual: dict[str, set[str]] = {}
    for (source, _event), target in TRANSITIONS.items():
        if target != State.WITHDRAWN:
            actual.setdefault(source.value, set()).add(target.value)
    assert actual == SECTION_3_1


def test_section_3_1_withdrawn_is_reachable_from_every_state_before_accepted():
    sources = {s.value for (s, _e), t in TRANSITIONS.items() if t == State.WITHDRAWN}
    assert sources == BEFORE_ACCEPTED


def test_section_3_1_terminal_states_have_no_way_out():
    assert {s.value for s in TERMINAL} == {
        "DECLINED",
        "WITHDRAWN",
        "EXPIRED",
        "COOLING_OFF_EXITED",
        "ACTIVE",
    }
    assert not {s for (s, _e) in TRANSITIONS} & set(TERMINAL)


@pytest.mark.parametrize("state", list(State))
@pytest.mark.parametrize("event", list(Event))
def test_section_3_1_only_listed_pairs_have_a_next_state(state, event):
    assert next_state(state, event) == TRANSITIONS.get((state, event))
