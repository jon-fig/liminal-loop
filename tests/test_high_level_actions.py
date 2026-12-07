import json

import pytest

from liminal_loop.llm.actions import parse_action
from liminal_loop.llm.controller import messages_for
from liminal_loop.simulation.controller import DecisionError
from liminal_loop.simulation.engine import Engine
from liminal_loop.simulation.memory import InMemoryStore


@pytest.mark.parametrize('action', [
    {'action': 'move', 'target': [7, 11]},
    {'action': 'move_to', 'target': [7, 11]},
    {'action': 'explore', 'region_id': 'r18-13'},
    {'action': 'wait'},
    {'action': 'speak', 'target': 'mark', 'text': 'x'*401},
])
def test_provider_rejects_low_level_and_malformed_actions(action):
    with pytest.raises(DecisionError):
        parse_action(json.dumps(action), '')


def test_regions_fail_safely_and_replan_within_one_decision():
    e = Engine()
    origin = e.positions['jay']
    for target in ('missing', [7, 11]):
        assert not e.act('jay', dict(action='move', target=target)).ok
        assert e.positions['jay'] == origin
    e.start_action('jay', dict(action='move', target='corridor'))
    tick = e.tick
    for _ in range(3):
        if not e.movement:
            break
        e.positions['mark'] = e.movement.steps[0]
        result = e.continue_move()
    while e.movement:
        result = e.continue_move()
    assert e.tick == tick
    assert not result.ok and result.observation['status'] == 'failed'


def test_investigation_memory_and_hidden_target_validation():
    store = InMemoryStore()
    e = Engine(memory_store=store)
    assert not e.act('jay', dict(action='investigate', target='release_record')).ok
    assert not e.act('jay', dict(action='investigate', target='invented')).ok
    result = e.act('jay', dict(action='investigate', target='eden_painting'))
    assert result.ok and e.positions['jay'] == (9, 9)
    assert result.observation['status'] == 'completed'
    assert Engine(memory_store=store).notes['jay'] == e.notes['jay']
    assert not e.notes['mark']


def test_speech_during_movement_preserves_route_and_memory():
    e = Engine()
    e.start_action('jay', dict(action='move', target='corridor'))
    movement = e.movement
    result = e.act('mark', dict(action='speak', target='jay', text='Check the painting.'))
    assert result.ok and e.movement is movement
    assert e.memory['jay'].heard[-1]['message'] == 'Check the painting.'
    while e.movement:
        e.continue_move()
    prompt = json.loads(messages_for(e.context('jay'))[1]['content'])
    assert prompt['heard'][-1]['message'] == 'Check the painting.'
    assert e.observe('jay')['room'] == 'corridor'
    assert e.memory['mark'].said[-1]['message'] == 'Check the painting.'


@pytest.mark.parametrize('target', ['jay', 'missing', 'stan'])
def test_speech_validation(target):
    e = Engine()
    e.positions['stan'] = (35, 4)
    assert not e.act('jay', dict(action='speak', target=target, text='Hello')).ok
    assert not e.conversation


@pytest.mark.parametrize('exit_door', ['left', 'right'])
def test_terminal_submission_and_released_door_escape(exit_door):
    e = Engine(active_agents=['jay'])
    assert e.act('jay', dict(action='move', target='exit_lobby')).ok
    assert e.act('jay', dict(action='investigate', target='hangman_terminal')).ok
    for slot, letter in enumerate('INAGADDADAVIDA'):
        assert e.act('jay', dict(action='investigate', target='hangman_terminal',
                                 input=dict(slot=slot, letter=letter))).ok
    assert e.puzzle.status == 'solved'
    assert e.act('jay', dict(action='investigate', target=exit_door)).ok
    assert e.complete


def test_terminal_accepts_a_full_word_guess_and_repeated_wrong_words_cost_one_mistake():
    e = Engine(active_agents=['jay'])
    assert e.act('jay', dict(action='move', target='exit_lobby')).ok
    wrong = dict(action='investigate', target='hangman_terminal', input=dict(word='wrong title'))
    first = e.act('jay', wrong)
    assert first.observation['outcome'] == 'incorrect'
    assert first.observation['mistakes_remaining'] == 5
    repeated = e.act('jay', wrong)
    assert repeated.observation['outcome'] == 'repeat'
    assert repeated.observation['mistakes_remaining'] == 5

    solved = e.act('jay', dict(action='investigate', target='hangman_terminal',
                               input=dict(word='In-A-Gadda-Da-Vida')))
    assert solved.ok
    assert e.puzzle.status == 'solved'
    assert set(e.placed_by) == set(range(14))
    assert e.act('jay', dict(action='investigate', target='right')).ok
    assert e.escaped['jay']['exit'] == 'right'


def test_overseer_manual_move_keeps_agent_memory_boundary():
    e = Engine(active_agents=['jay'])
    spawn = e.positions['jay']
    target = (30, 4)
    assert target not in e.memory['jay'].observed_tiles

    # Controller-style movement still follows the employee's personal map.
    refused = e.act('jay', dict(action='move_to', target=target))
    assert not refused.ok and refused.observation['reason'] == 'destination_unknown'
    assert e.positions['jay'] == spawn

    # The Overseer's manual control deliberately uses authoritative geometry.
    moved = e.act('jay', dict(action='move_to', target=target), manual=True)
    assert moved.ok and e.positions['jay'] == target
    assert target in e.memory['jay'].observed_tiles


def test_overseer_manual_move_respects_closed_doors_until_opened():
    e = Engine(active_agents=['jay'])
    target = (30, 4)
    assert e.act('jay', dict(action='move_to', target=target), manual=True).ok
    # Locked and closed doors still block the exit; manual control is not teleporting.
    assert not e.act('jay', dict(action='move_to', target=(30, 2)), manual=True).ok
    e.unlock()
    assert not e.act('jay', dict(action='move_to', target=(30, 2)), manual=True).ok
    assert e.act('jay', dict(action='interact', object_id='left')).ok
    escaped = e.act('jay', dict(action='move_to', target=(30, 2)), manual=True)
    assert escaped.observation['status'] == 'escaped' and e.escaped['jay']['exit'] == 'left'


def test_overseer_can_click_an_unseen_door_to_inspect_it():
    e = Engine(active_agents=['jay'])
    assert 'left' not in e.memory['jay'].locations
    result = e.act('jay', dict(action='move_to', target=(30, 3)), manual=True)
    assert result.ok and result.observation['state'] == 'LOCKED'
    assert e.positions['jay'] == (30, 4)
    assert 'left' in e.memory['jay'].locations


def test_region_entry_discovers_without_reading_and_no_duplicates():
    e = Engine(active_agents=['jay'])
    assert e.act('jay', dict(action='move', target='exit_lobby')).ok
    assert 'hangman_terminal' in e.memory['jay'].locations
    assert not e.memory['jay'].documents
    entries = list(e.memory['jay'].entries)
    for _ in range(5):
        assert e.act('jay', dict(action='move', target='exit_lobby')).ok
    assert e.memory['jay'].entries == entries


@pytest.mark.parametrize('action', [dict(action='move'), dict(action='investigate'),
                                    dict(action=[]), dict(action='speak', target='mark', text='\x00')])
def test_engine_rejects_malformed_submissions_without_crashing(action):
    e = Engine()
    assert not e.act('jay', action).ok
    assert not e.movement and not e.conversation


def test_completed_reading_does_not_repeat_navigation():
    e = Engine(active_agents=['jay'])
    e.act('jay', dict(action='investigate', target='eden_painting'))
    e.act('jay', dict(action='move', target='corridor'))
    before = e.positions['jay']
    result = e.act('jay', dict(action='investigate', target='eden_painting'))
    assert result.observation['reason'] == 'already_investigated'
    assert e.positions['jay'] == before


def test_agent_targeted_move_busy_terminal_and_private_activity():
    e = Engine(active_agents=["jay", "mark"])
    e.positions.update(jay=(32, 4), mark=(22, 5))
    for agent in e.profiles:
        e.memory[agent].locations["hangman_terminal"] = (32, 3)
    assert e.act("jay", dict(action="investigate", target="hangman_terminal")).ok
    busy = e.act("mark", dict(action="investigate", target="hangman_terminal"))
    assert busy.observation["reason"] == "target_busy"
    assert busy.observation["occupied_by"] == "jay"
    approach = e.act("mark", dict(action="move", target="jay"))
    assert approach.ok and approach.observation["arrived"]
    assert e.positions["mark"] != e.positions["jay"]
    assert e.act("mark", dict(action="speak", target="jay", text="What did you find?")).ok
    assert e.memory["jay"].heard[-1]["message"] == "What did you find?"
    assert e.memory["mark"].said[-1]["message"] == "What did you find?"
    assert e.act("jay", dict(action="investigate", target="hangman_terminal",
                               input=dict(slot=0, letter="I"))).ok


def test_activity_is_bounded_and_terminal_rejections_are_private():
    e = Engine(active_agents=["jay", "mark"])
    e.positions.update(jay=(32, 4), mark=(10, 14))
    e.memory["jay"].locations["hangman_terminal"] = (32, 3)
    e.memory["mark"].locations.pop("hangman_terminal", None)
    e.act("jay", dict(action="investigate", target="hangman_terminal"))
    for slot, letter in [(0, "V"), (1, "V"), (2, "V")]:
        e.act("jay", dict(action="investigate", target="hangman_terminal",
                           input=dict(slot=slot, letter=letter)))
    private = json.loads(messages_for(e.context("jay"))[1]["content"])
    remote = json.loads(messages_for(e.context("mark"))[1]["content"])
    assert len(private["terminal"]["recent_rejected_guesses"]) == 3
    assert "strategy_reminder" in private["terminal"]
    assert "recent_observations" in remote
    assert "recent_rejected_guesses" not in json.dumps(remote)
    assert len(e.world_activity) <= 128
    ids = [event["id"] for event in e.world_activity]
    assert len(ids) == len(set(ids))
