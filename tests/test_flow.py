import asyncio
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import llm_client  # noqa: E402
from form_agent import FormSession  # noqa: E402

llm_client._llm_checked = True   # force mock mode: no network or key in tests
llm_client._llm = None

TERMS = ("We may share your data with third parties for marketing. "
         "You waive all rights to compensation. We may change these terms at any time.")

FIELDS = [
    {"id": "scheme_type", "label": "Pension scheme", "label_ta": "திட்டம்", "type": "select", "required": True,
     "options": [{"value": "old_age", "label": "Old age"}, {"value": "widow", "label": "Widow"}]},
    {"id": "full_name", "label": "Full name", "label_ta": "முழு பெயர்", "type": "text", "required": True},
    {"id": "dob", "label": "Date of birth", "type": "date", "required": True},
    {"id": "aadhaar", "label": "Aadhaar number", "type": "text", "required": True,
     "pattern": "^[0-9]{12}$", "help": "It is 12 digits."},
    {"id": "annual_income", "label": "Annual income", "type": "number", "required": True},
    {"id": "consent", "label": "Consent", "type": "checkbox", "required": True},
]


class FakeForm:
    def __init__(self):
        self.values, self.consent, self.calls = {}, False, []

    async def __call__(self, tool, args):
        self.calls.append(tool)
        if tool == "get_form_schema":
            return {"ok": True, "fields": FIELDS, "required_documents": [{"id": "aadhaar_card", "label": "Aadhaar card"}]}
        if tool == "fill_field":
            field = next(f for f in FIELDS if f["id"] == args["field_id"])
            pattern = field.get("pattern")
            if pattern and not re.fullmatch(pattern, args["value"]):
                return {"ok": False, "error": {"code": "invalid_value", "message": "bad"}}
            self.values[args["field_id"]] = args["value"]
            return {"ok": True}
        if tool == "highlight_field":
            return {"ok": True}
        if tool == "get_terms_text":
            return {"ok": True, "text": TERMS}
        if tool == "set_consent":
            self.consent = args["accepted"]
            return {"ok": True}
        if tool == "submit_form":
            return {"ok": True, "reference_no": "TNP-1"}
        return {"ok": False, "error": {"code": "unknown_field", "message": tool}}


def new_session(lang="en"):
    session = FormSession("t")
    form = FakeForm()
    session.tool_transport = form
    return session, form, asyncio.run(session.start(lang, "simple"))


def run(session, text):
    return asyncio.run(session.handle(text))


def collect_everything(session):
    run(session, "I am under old age scheme")
    run(session, "my name is Ravi Kumar")
    run(session, "15 March 1950")
    run(session, "one two three four five six seven eight nine zero one two")
    run(session, "twenty thousand")


def test_full_happy_path_requires_two_confirmations():
    session, form, greeting = new_session()
    assert "Pension scheme" in greeting and "Aadhaar card" in greeting

    collect_everything(session)
    assert session.values["dob"] == "1950-03-15"
    assert session.values["aadhaar"] == "123456789012"
    assert session.values["annual_income"] == "20000"
    assert session.phase == "docs"

    readback = run(session, "yes")
    assert "ending 9012" in readback and "123456789012" not in readback

    legal_reply = run(session, "yes")
    assert "third parties" in legal_reply and "compensation" in legal_reply
    assert session.phase == "confirm_consent" and form.consent is False
    assert "set_consent" not in form.calls and "submit_form" not in form.calls

    assert "submit" in run(session, "yes I agree").lower()
    assert form.consent is True and "submit_form" not in form.calls

    assert "TNP-1" in run(session, "yes")
    assert session.phase == "done"


def test_gated_tools_cannot_be_called_without_confirmation():
    session, form, _ = new_session()
    blocked = asyncio.run(session.call("submit_form", {}))
    assert blocked["error"]["code"] == "consent_required"
    assert "submit_form" not in form.calls
    assert asyncio.run(session.call("set_consent", {"accepted": True}))["ok"] is False


def test_declining_consent_never_submits():
    session, form, _ = new_session()
    collect_everything(session)
    run(session, "yes")
    run(session, "yes")
    run(session, "no")
    assert form.consent is False and "submit_form" not in form.calls
    assert session.phase == "verify"


def test_invalid_aadhaar_is_rejected_and_reasked():
    session, _, _ = new_session()
    run(session, "old age")
    run(session, "Ravi")
    run(session, "15/03/1950")
    reply = run(session, "12345")
    assert "12 digits" in reply and "Aadhaar" in reply
    assert "aadhaar" not in session.values


def test_change_a_detail_from_readback():
    session, _, _ = new_session()
    collect_everything(session)
    run(session, "yes")
    reply = run(session, "no, my name is wrong")
    assert "Full name" in reply
    assert "full_name" not in session.values
    run(session, "Meena Devi")
    assert session.values["full_name"] == "Meena Devi"
    assert session.phase == "verify"


def test_tamil_session_and_yes_no():
    session, _, greeting = new_session("ta")
    assert "வணக்கம்" in greeting
    run(session, "முதியோர்")
    assert session.values["scheme_type"] == "old_age"
    from nlu import classify_yes_no
    assert classify_yes_no("ஆமாம்") == "yes" and classify_yes_no("வேண்டாம்") == "no"


def test_question_gets_help_and_stays_in_scope():
    session, _, _ = new_session()
    run(session, "old age")
    run(session, "Ravi")
    run(session, "15 March 1950")
    reply = run(session, "what is this?")
    assert "12 digits" in reply and "aadhaar" not in session.values


def test_tamil_spoken_digits_and_natural_date_readback():
    from nlu import digits_from_speech, spoken_date
    assert digits_from_speech("ஒன்று இரண்டு மூன்று நான்கு 5 ஆறு") == "123456"
    assert spoken_date("1950-03-15", "en") == "15 March 1950"
    session, _, _ = new_session()
    collect_everything(session)
    assert "15 March 1950" in run(session, "yes")


def test_purge_removes_all_values():
    session, _, _ = new_session()
    run(session, "old age")
    session.purge()
    assert session.values == {} and session.schema is None
