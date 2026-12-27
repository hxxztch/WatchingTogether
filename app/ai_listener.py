"""Route a short, grounded response within the visible listener exchange."""

from app.ai_achievements import achievement_turn, good_news_question
from app.ai_alarm_story import alarm_followup, alarm_turn
from app.ai_apology import apology_followup, apology_turn
from app.ai_appearance import appearance_turn
from app.ai_artwork import art_followup, artwork_turn
from app.ai_changes import asks_choice_reason, asks_her_view, change_question, change_turn, rain_choice
from app.ai_comments import comment_followup, comment_turn
from app.ai_comment_meaning import meaning_followup, meaning_turn
from app.ai_company import company_followup, company_turn
from app.ai_detour import detour_followup, detour_turn
from app.ai_dialogue_draft import dialogue_followup, dialogue_turn
from app.ai_end_credits import ending_followup
from app.ai_feelings import feeling_context_length, feeling_turn
from app.ai_first_minutes import opening_followup, opening_turn
from app.ai_foyer import foyer_followup, foyer_turn
from app.ai_goodbye import goodbye_followup, goodbye_turn
from app.ai_handoffs import exchange_in_chat, handoffs
from app.ai_lookalikes import lookalike_question, lookalike_turn
from app.ai_meeting import meeting_followup, meeting_turn
from app.ai_movie_choice import film_followup, film_turn, pick_together
from app.ai_movie_visit import screening_turn, visit_followup
from app.ai_other_screening import first_look, guest_offer
from app.ai_paper_notes import note_followup, paper_note_turn
from app.ai_parcel import parcel_followup, parcel_turn
from app.ai_paused_frame import frame_followup, frame_turn
from app.ai_perception import media_followup, media_turn
from app.ai_phone_call import call_followup, call_turn
from app.ai_photo_pair import photo_followup, photo_turn
from app.ai_places import book_followup, book_turn, place_followup, place_turn
from app.ai_rehearsal import rehearsal_followup, rehearsal_turn
from app.ai_returned_item import item_opening
from app.ai_sharing import ListenerFact, audience_question, detail_request, sharing_turn
from app.ai_sound_story import sound_followup, sound_turn
from app.ai_support import other_person_turn
from app.ai_title_choice import title_followup, title_turn


CINEMA_TURNS = 18


def cinema_setting(line):
    return any(word in line for word in ('电影', '影院', '彩蛋', '等字幕', '等片尾', '片子'))


def cinema_exchange(question, history):
    """A quick gate only. The caller still needs a contiguous, safe history."""
    if not (ending_followup(question) or foyer_followup(question) or visit_followup(question)):
        return False
    return cinema_setting(question) or any(item['role'] == 'user' and cinema_setting(item['content'])
                                           for item in history[-2 * CINEMA_TURNS - 1:-1])


def cinema_turn(question, previous, replies, *, can_ask):
    if replies and replies[-1].rstrip().endswith(('？', '?')):
        can_ask = False
    if cue := screening_turn(question, previous, can_ask=can_ask):
        return cue, {}
    return foyer_turn(question, previous, replies, can_ask=can_ask)


def listener_context_length(question):
    if (change_question(question) or good_news_question(question) or lookalike_question(question)
            or art_followup(question) or film_followup(question) or rehearsal_followup(question)
            or note_followup(question) or photo_followup(question) or sound_followup(question)
            or frame_followup(question) or parcel_followup(question) or comment_followup(question)
            or meaning_followup(question) or apology_followup(question) or alarm_followup(question)
            or opening_followup(question) or title_followup(question) or company_followup(question)
            or goodbye_followup(question) or dialogue_followup(question)):
        return 9
    if book_followup(question) or meeting_followup(question) or call_followup(question):
        return 8
    if (detail_request(question) or place_followup(question) or detour_followup(question) or media_followup(question)
            or '预告' in question or '先听' in question):
        return 6
    if asks_her_view(question) or asks_choice_reason(question) or audience_question(question) or handoffs(question):
        return 3
    return feeling_context_length(question)


def listener_turn(question, previous, *, can_ask, last_reply, replies):
    if not previous and (cue := item_opening(question, can_ask=can_ask)):
        return cue, {}
    choice = book_turn(question, previous, last_reply) or rain_choice(question, previous, last_reply)
    if choice:
        return choice, {}
    if cue := company_turn(question, previous, last_reply):
        return cue, {}
    cue, data = artwork_turn(question, previous, can_ask=can_ask)
    if cue:
        return cue, data
    if media := media_turn(question, previous, can_ask=can_ask):
        return media, {}
    for follow in (photo_turn, sound_turn, apology_turn):
        cue, data = follow(question, previous)
        if cue:
            return cue, data
    for follow in (paper_note_turn, frame_turn):
        cue, data = follow(question, previous, can_ask=can_ask)
        if cue:
            return cue, data
    may_ask = can_ask and not last_reply.rstrip().endswith(('？', '?'))
    for follow in (alarm_turn, opening_turn):
        if cue := follow(question, previous, can_ask=may_ask):
            return cue, {}
    for follow in (parcel_turn, comment_turn, meaning_turn, title_turn, goodbye_turn, dialogue_turn):
        cue, data = follow(question, previous, can_ask=may_ask)
        if cue:
            return cue, data
    if pick := guest_offer(question) or first_look(question, previous) or pick_together(question, previous):
        return pick, {}
    cue, data = film_turn(question, previous, can_ask=may_ask)
    if cue:
        return cue, data
    for handler in (rehearsal_turn, detour_turn, other_person_turn, feeling_turn, place_turn, change_turn,
                    achievement_turn):
        cue = handler(question, previous, can_ask=can_ask)
        if isinstance(cue, ListenerFact):
            return cue.prompt()
        if cue:
            return cue, {}
    cue, data = lookalike_turn(question, previous)
    if not cue:
        cue, data = appearance_turn(question, previous, can_ask=can_ask, last_reply=last_reply)
    if not cue:
        cue, data = exchange_in_chat(question, previous)
    if not cue:
        cue, data = meeting_turn(question, previous, replies, can_ask=may_ask, last_reply=last_reply)
    if not cue:
        cue = call_turn(question, previous, can_ask=may_ask)
    return (cue, data) if cue else sharing_turn(question, previous, can_ask=can_ask)
