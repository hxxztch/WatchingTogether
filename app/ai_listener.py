"""Route a short, grounded response within the visible listener exchange."""

from app.ai_achievements import achievement_turn, good_news_question
from app.ai_appearance import appearance_turn
from app.ai_changes import asks_choice_reason, asks_her_view, change_question, change_turn, rain_choice
from app.ai_feelings import feeling_context_length, feeling_turn
from app.ai_lookalikes import lookalike_question, lookalike_turn
from app.ai_places import book_followup, book_turn, place_followup, place_turn
from app.ai_sharing import ListenerFact, audience_question, detail_request, sharing_turn


def listener_context_length(question):
    if change_question(question) or good_news_question(question) or lookalike_question(question):
        return 9
    if book_followup(question):
        return 8
    if detail_request(question) or place_followup(question):
        return 6
    if asks_her_view(question) or asks_choice_reason(question) or audience_question(question):
        return 3
    return feeling_context_length(question)


def listener_turn(question, previous, *, can_ask, last_reply):
    choice = book_turn(question, previous, last_reply) or rain_choice(question, previous, last_reply)
    if choice:
        return choice, {}
    for handler in (feeling_turn, place_turn, change_turn, achievement_turn):
        cue = handler(question, previous, can_ask=can_ask)
        if isinstance(cue, ListenerFact):
            return cue.prompt()
        if cue:
            return cue, {}
    cue, data = lookalike_turn(question, previous)
    if not cue:
        cue, data = appearance_turn(question, previous, can_ask=can_ask, last_reply=last_reply)
    return (cue, data) if cue else sharing_turn(question, previous, can_ask=can_ask)
