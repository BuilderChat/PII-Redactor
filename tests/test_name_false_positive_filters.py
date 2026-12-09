from src.pii_engine import PIIEngine
from src.pii_vault import PIIVault


def _redact(
    text: str,
    previous_assistant_message: str | None = None,
    non_name_allowlist: list[str] | None = None,
    pending_name_fields: list[str] | None = None,
) -> str:
    engine = PIIEngine()
    vault = PIIVault()
    return engine.redact(
        text,
        vault,
        previous_assistant_message=previous_assistant_message,
        non_name_allowlist=non_name_allowlist,
        pending_name_fields=pending_name_fields,
    ).redacted_text


def test_pending_first_name_redacts_narrow_reply_during_phone_prompt() -> None:
    assert _redact(
        "Dhana",
        previous_assistant_message="What's your phone number?",
        pending_name_fields=["first_name"],
    ) == "<fn_1>"


def test_pending_first_name_does_not_redact_non_name_or_housing_replies() -> None:
    for text in (
        "Phone",
        "Can",
        "Are",
        "Same",
        "Pending",
        "BASEMENT FINISHED?",
        "Can I get pricing and floorplans?",
        "Are there lots available?",
    ):
        assert _redact(
            text,
            previous_assistant_message="What's your phone number?",
            pending_name_fields=["first_name"],
        ) == text


def test_does_not_redact_known_false_positive_phrases() -> None:
    cases = [
        "Hi, I am a realtor and I would like to know if you have two story homes available with first floor full bathroom and bedroom",
        "Yes",
        "We are interested in finding a lot in the wing field area to build",
        "Shadow Hills is too far out.",
        "does this link I with a sale agent",
        "In Windsor",
    ]

    for case in cases:
        assert _redact(case) == case


def test_still_redacts_explicit_name_intro() -> None:
    text = "My name is Carol Baynes"
    assert _redact(text) == "My name is <fn_1> <ln_1>"


def test_misspelled_namie_intro_redacts_full_name() -> None:
    text = "hi my namie is jon matte. i am hoping to build a home in the wilmington area"
    assert _redact(text) == (
        "hi my namie is <fn_1> <ln_1>. i am hoping to build a home in the wilmington area"
    )


def test_namie_outside_self_identification_does_not_trigger_name_redaction() -> None:
    text = "The word namie is misspelled."
    assert _redact(text) == text


def test_punctuation_light_my_names_intro_redacts_first_name() -> None:
    assert _redact("My names ken") == "My names <fn_1>"


def test_casual_greeting_im_intro_redacts_first_name_only() -> None:
    assert _redact("hi hi hi im jon") == "hi hi hi im <fn_1>"
    assert _redact("hi hi hi im ken how are you") == "hi hi hi im <fn_1> how are you"


def test_greeting_name_here_allows_a_sentence_tail_and_preserves_property_labels() -> None:
    assert _redact("Hi, Barbara here. I'm looking for work.") == "Hi, <fn_1> here. I'm looking for work."
    assert _redact("Hi, Austin here. I'm looking at homes.", non_name_allowlist=["Austin"]) == (
        "Hi, Austin here. I'm looking at homes."
    )


def test_explicit_name_intro_stops_before_question_tail() -> None:
    text = "hi my name is jon how are you"
    assert _redact(text) == "hi my name is <fn_1> how are you"


def test_explicit_full_name_intro_stops_before_question_tail() -> None:
    text = "my name is Pat Bennett how are you"
    assert _redact(text) == "my name is <fn_1> <ln_1> how are you"


def test_explicit_name_intro_preserves_additive_too() -> None:
    assert _redact("my name is jon too") == "my name is <fn_1> too"
    assert _redact("My name is Avery Morgan too.") == "My name is <fn_1> <ln_1> too."
    assert _redact("my name is jon too and I want prices") == "my name is <fn_1> too and I want prices"


def test_prompted_name_reply_preserves_additive_too_and_explicit_surname() -> None:
    assert _redact("Jon too!", previous_assistant_message="What's your first name?") == "<fn_1> too!"
    assert _redact("Avery Morgan too.", previous_assistant_message="What's your full name?") == "<fn_1> <ln_1> too."
    assert _redact("My name is Avery Too") == "My name is <fn_1> <ln_1>"
    assert _redact("my last name is Too") == "my last name is <ln_1>"
    assert _redact("Cypres II too", previous_assistant_message="What's your full name?", non_name_allowlist=["Cypress II"]) == (
        "Cypres II too"
    )


def test_single_word_reply_is_not_name_without_assistant_name_prompt() -> None:
    assert _redact("Windsor") == "Windsor"


def test_single_word_reply_redacts_when_assistant_asks_for_name() -> None:
    prompt = "Thanks. What is your first name?"
    assert _redact("Jinbad", previous_assistant_message=prompt) == "<fn_1>"


def test_first_name_prompt_redacts_name_after_affirmative_period() -> None:
    prompt = "Thanks! Is that your phone number? And what's your first name so I can pass this along?"
    assert _redact("Yes. Luis", previous_assistant_message=prompt) == "Yes. <fn_1>"


def test_first_name_prompt_redacts_name_after_affirmative_dash() -> None:
    prompt = "What's your first name?"
    assert _redact("Yes - Tim", previous_assistant_message=prompt) == "Yes - <fn_1>"


def test_first_name_prompt_redacts_name_after_affirmative_comma() -> None:
    prompt = "What's your first name?"
    assert _redact("Yup, Jeff", previous_assistant_message=prompt) == "Yup, <fn_1>"


def test_runtime_non_name_allowlist_blocks_city_and_community_terms() -> None:
    assert _redact("In Windsor", non_name_allowlist=["Windsor"]) == "In Windsor"
    assert _redact("Shadow Hills", non_name_allowlist=["Shadow Hills"]) == "Shadow Hills"


def test_prompted_last_name_reply_redacts_leading_token() -> None:
    prompt = "Thanks, Don! What's your last name?"
    text = "Otis, do you have a phone contact for them?"
    assert _redact(text, previous_assistant_message=prompt) == "<ln_1>, do you have a phone contact for them?"


def test_prompted_last_name_reply_does_not_redact_sentence_starter() -> None:
    prompt = "I have your first name. Last name? Email or phone number?"
    text = "View plans single level Allen"
    assert _redact(text, previous_assistant_message=prompt) == text


def test_prompted_first_and_last_name_reply_redacts_both_name_tokens() -> None:
    prompt = "Can I please get your first and last name?"
    text = "Bri Rios, my email is bri@example.com"
    assert _redact(text, previous_assistant_message=prompt) == "<fn_1> <ln_1>, my email is <em_1>"


def test_prompted_first_and_last_name_reply_redacts_name_before_inline_email() -> None:
    prompt = "Can I please get your first and last name?"
    text = "Betty Johnson mrsj9534@msn.com"
    assert _redact(text, previous_assistant_message=prompt) == "<fn_1> <ln_1> <em_1>"


def test_prompted_first_and_last_name_request_does_not_redact_no_name_reply() -> None:
    prompt = "Can I please get your first and last name?"
    text = "No name, please, just email me."
    assert _redact(text, previous_assistant_message=prompt) == text


def test_prompted_first_and_last_name_request_does_not_redact_city_state_reply() -> None:
    prompt = "Can I please get your first and last name?"
    text = "Windsor California"
    assert _redact(text, previous_assistant_message=prompt, non_name_allowlist=["Windsor"]) == text


def test_first_name_prompt_redacts_two_person_full_names_with_suffix() -> None:
    prompt = "Got it! I have your phone number. What's your first name?"
    assert _redact("Sebero Marin jr & Erika Canela", previous_assistant_message=prompt) == (
        "<fn_1> <ln_1> & <fn_2> <ln_2>"
    )
    assert _redact("Sebero Marin Sr. + Erika Canela", previous_assistant_message=prompt) == (
        "<fn_1> <ln_1> + <fn_2> <ln_2>"
    )


def test_first_name_prompt_redacts_two_person_full_names_with_and_separator() -> None:
    prompt = "What's your first name?"
    assert _redact("Sebero Marin and Erika Canela", previous_assistant_message=prompt) == (
        "<fn_1> <ln_1> and <fn_2> <ln_2>"
    )


def test_first_name_prompt_two_person_shape_requires_clean_tail() -> None:
    prompt = "What's your first name?"
    text = "Sebero Marin and Erika Canela will attend"
    assert _redact(text, previous_assistant_message=prompt) == text


def test_related_person_full_name_is_redacted_without_name_prompt() -> None:
    engine = PIIEngine()
    vault = PIIVault()
    assert engine.redact("My name is Martin So", vault).redacted_text == "My name is <fn_1> <ln_1>"

    result = engine.redact(
        "my wife, Mary D'Angelo and I are moving to Terrapin",
        vault,
    )

    assert result.redacted_text == "my wife, <fn_2> <ln_2> and I are moving to Terrapin"
    assert result.replacements == {"<fn_2>": "Mary", "<ln_2>": "D'Angelo"}

    prefixed_result = engine.redact(
        "No. My wife, Mary D'Angelo and I are moving to Terrapin",
        vault,
    )

    assert prefixed_result.redacted_text == (
        "No. My wife, <fn_2> <ln_2> and I are moving to Terrapin"
    )


def test_related_person_reference_without_full_name_is_not_redacted() -> None:
    assert _redact("my wife and I are moving to Terrapin") == "my wife and I are moving to Terrapin"
    assert _redact("my wife likes Terrapin homes") == "my wife likes Terrapin homes"
    assert _redact("My wife likes Terrapin homes") == "My wife likes Terrapin homes"


def test_prompted_first_name_does_not_redact_plan_keyword() -> None:
    prompt = "Can I grab your first name?"
    assert _redact("Plan 1", previous_assistant_message=prompt) == "Plan 1"


def test_city_plus_state_phrase_is_not_name() -> None:
    assert _redact("Windsor California", non_name_allowlist=["Windsor"]) == "Windsor California"


def test_city_plus_state_abbreviation_phrase_is_not_name() -> None:
    assert _redact("Windsor CA", non_name_allowlist=["Windsor"]) == "Windsor CA"


def test_direction_state_city_phrase_is_not_name() -> None:
    assert _redact("Northern Nevada Sparks", non_name_allowlist=["Sparks"]) == "Northern Nevada Sparks"


def test_direction_state_abbreviation_city_phrase_is_not_name() -> None:
    assert _redact("Northern NV Sparks", non_name_allowlist=["Sparks"]) == "Northern NV Sparks"


def test_service_phrase_is_not_name() -> None:
    text = "I am local and provide service in Zephyr Cove And work for others in the community."
    assert _redact(text) == text


def test_weak_i_am_intro_does_not_redact_sentence_fragment() -> None:
    text = "I am talking with Jessica right now"
    assert _redact(text) == text


def test_prompted_name_reply_does_not_redact_sentence_openers() -> None:
    prompt = "Can I grab your last name?"
    assert _redact("For plan elevation C", previous_assistant_message=prompt) == "For plan elevation C"
    assert _redact("Already working with Jessica", previous_assistant_message=prompt) == "Already working with Jessica"


def test_prompted_name_reply_does_not_redact_all_caps_topic_phrases() -> None:
    prompt = "Can I grab your last name?"
    assert _redact("PROPERTY TAXES", previous_assistant_message=prompt) == "PROPERTY TAXES"
    assert _redact("HOMEOWNERS INSUREANCE", previous_assistant_message=prompt) == "HOMEOWNERS INSUREANCE"


def test_state_phrase_is_not_redacted_as_name() -> None:
    assert _redact("South Carolina") == "South Carolina"


def test_this_is_domain_noun_is_not_name() -> None:
    assert _redact("This is condo") == "This is condo"


def test_phone_with_plus_separators_is_detected() -> None:
    assert _redact("My phone is 803+747+6306") == "My phone is <ph_1>"


def test_phone_with_slash_separators_is_detected() -> None:
    assert _redact("phone also 510/459 9942") == "phone also <ph_1>"
    assert _redact("phone also 1 510/459 9942") == "phone also <ph_1>"
    assert _redact("phone also 1/510/459/9942") == "phone also <ph_1>"


def test_phone_prompt_detects_unusual_three_four_three_grouping() -> None:
    engine = PIIEngine()
    vault = PIIVault()
    prompt = "Perfect! Do you have a phone number I can add?"
    result = engine.redact("306 5260 260", vault, previous_assistant_message=prompt)
    assert result.redacted_text == "<ph_1>"
    assert vault.items()["<ph_1>"] == "306-526-0260"


def test_unusual_three_four_three_grouping_requires_phone_prompt() -> None:
    assert _redact("306 5260 260") == "306 5260 260"


def test_repeat_detected_name_is_redacted_again_in_same_vault_thread() -> None:
    engine = PIIEngine()
    vault = PIIVault()
    first = engine.redact("My name is Nancy Seawright", vault).redacted_text
    second = engine.redact("Thank you, Nancy Seawright and referrals.", vault).redacted_text
    assert first == "My name is <fn_1> <ln_1>"
    assert second == "Thank you, <fn_1> <ln_1> and referrals."


def test_all_caps_i_am_common_word_phrase_is_not_redacted() -> None:
    text = "I AM TOLD THEY WILL NO LONGER BUILD THIS HOME"
    assert _redact(text) == text


def test_yes_county_state_phrase_is_not_redacted() -> None:
    assert _redact("Yes Screven County Ga.") == "Yes Screven County Ga."


def test_contact_info_prompt_treats_name_plus_phone_as_name_reply() -> None:
    prompt = "Can I grab your contact info so someone reaches out?"
    assert _redact("Reather Cooper 912-425-2102", previous_assistant_message=prompt) == "<fn_1> <ln_1> <ph_1>"


def test_leading_prose_before_phone_is_not_redacted_as_name() -> None:
    text = (
        "Also need to knowif the back has a view and if the primary bedroom is on first floor. "
        "Cel no 702 890 7142"
    )

    assert (
        _redact(text)
        == "Also need to knowif the back has a view and if the primary bedroom is on first floor. Cel no <ph_1>"
    )


def test_compact_leading_name_with_contact_label_still_redacts() -> None:
    assert _redact("John Smith phone 702 890 7142") == "<fn_1> <ln_1> phone <ph_1>"


def test_full_name_prompt_with_lowercase_last_name_and_phone_redacts_both_name_tokens() -> None:
    prompt = "What can I use to reach you? Please share your first and last name and phone."
    assert _redact("Kadyzia young 4782020388", previous_assistant_message=prompt) == "<fn_1> <ln_1> <ph_1>"


def test_full_name_prompt_with_first_name_and_email_redacts_first_name_and_email() -> None:
    prompt = "Please share your first and last name and the best way to reach you."
    assert _redact("Angela wbarno2010@gmail.com", previous_assistant_message=prompt) == "<fn_1> <em_1>"


def test_first_name_plus_contact_is_reused_on_follow_up_in_same_vault() -> None:
    engine = PIIEngine()
    vault = PIIVault()
    prompt = "Please share your first and last name and the best way to reach you."
    first = engine.redact(
        "Angela wbarno2010@gmail.com",
        vault,
        previous_assistant_message=prompt,
    ).redacted_text
    follow_up = engine.redact(
        "Angela",
        vault,
        previous_assistant_message="Thanks, Angela! What's your last name?",
    ).redacted_text
    assert first == "<fn_1> <em_1>"
    assert follow_up == "<fn_1>"


def test_i_am_not_sure_phrase_is_not_redacted() -> None:
    assert _redact("I am not sure.") == "I am not sure."


def test_first_name_prompt_with_name_plus_phone_redacts_name_and_phone() -> None:
    prompt = "What's your first name?"
    assert _redact("Lynn 925.963.1940", previous_assistant_message=prompt) == "<fn_1> <ph_1>"


def test_last_name_labelled_reply_redacts_last_name_without_prompt() -> None:
    assert _redact("Eason last name") == "<ln_1> last name"


def test_repeat_name_matches_compact_and_spaced_variants() -> None:
    engine = PIIEngine()
    vault = PIIVault()
    prompt = "What's your first name and best phone number?"
    first = engine.redact("AgentDan, 682.360.6692", vault, previous_assistant_message=prompt).redacted_text
    second = engine.redact("Agent Dan", vault, previous_assistant_message="What's your full name?").redacted_text
    assert first == "<fn_1>, <ph_1>"
    assert second == "<fn_1>"


def test_contact_info_reference_without_your_does_not_force_name_redaction() -> None:
    prompt = "I can connect you with our main team to get the right sales associate contact info. What works best for you?"
    assert _redact("Email", previous_assistant_message=prompt) == "Email"


def test_direction_plus_city_phrase_is_not_name() -> None:
    assert _redact("North Dallas") == "North Dallas"


def test_im_sentence_fragment_is_not_redacted() -> None:
    assert _redact("im looking for homes") == "im looking for homes"
    assert _redact("I'm wanting land as well") == "I'm wanting land as well"
    assert _redact("I'm ready") == "I'm ready"
    assert _redact("I'm contractor and would like to become a trade partner") == (
        "I'm contractor and would like to become a trade partner"
    )
    assert _redact("I am manly curious about specific incentives") == (
        "I am manly curious about specific incentives"
    )
    assert _redact("I am hoping to learn more about incentives") == (
        "I am hoping to learn more about incentives"
    )


def test_my_name_intro_keeps_name_only_and_not_im_sentence_phrase() -> None:
    text = "Hi, my name is David, I'm reaching out to you concerning vacant lots"
    assert _redact(text) == "Hi, my name is <fn_1>, I'm reaching out to you concerning vacant lots"


def test_full_name_prompt_csv_response_redacts_both_names_and_email() -> None:
    prompt = "First name? Last name? Best contact: email or phone?"
    assert _redact("Sekhar, Reddy, ylsreddy@gmail.com", previous_assistant_message=prompt) == (
        "<fn_1> <ln_1>, <em_1>"
    )


def test_location_cue_with_allowlisted_city_is_not_name() -> None:
    assert _redact("Near Denton", non_name_allowlist=["Denton"]) == "Near Denton"
    assert _redact("Which location is close to Denton", non_name_allowlist=["Denton"]) == (
        "Which location is close to Denton"
    )
    assert _redact("I want to see dewberry near 15 miles from Denton", non_name_allowlist=["Denton"]) == (
        "I want to see dewberry near 15 miles from Denton"
    )


def test_allowlisted_community_city_compound_phrase_is_not_name() -> None:
    text = "Paloma Ranch Estates New Fairview"
    assert _redact(text, non_name_allowlist=["Paloma Ranch", "New Fairview"]) == text


def test_keyed_names_field_redacts_first_and_last_initial_plus_contact() -> None:
    text = "Names:Providence N,email:ntenyi@gmail.com,phone number 7262236383"
    assert _redact(text) == "Names:<fn_1> <ln_1>,email:<em_1>,phone number <ph_1>"


def test_prompted_last_name_after_first_name_capture_uses_ln_token() -> None:
    engine = PIIEngine()
    vault = PIIVault()
    first_prompt = "What's your first name?"
    last_prompt = "Thanks, Olujoke! I have your first name. Last name? Email or phone number?"
    first = engine.redact("Olujoke", vault, previous_assistant_message=first_prompt).redacted_text
    last = engine.redact("Adeleke", vault, previous_assistant_message=last_prompt).redacted_text
    assert first == "<fn_1>"
    assert last == "<ln_1>"


def test_full_name_prompt_redacts_name_before_company_phrase_and_email() -> None:
    prompt = "What's the best way to reach you? I need your first name, last name, and either email or phone number."
    text = "Kathy Chruscielski KC IStudios photography@gmail.com"
    assert _redact(text, previous_assistant_message=prompt) == "<fn_1> <ln_1> KC IStudios <em_1>"


def test_full_name_prompt_redacts_lowercase_last_name_before_hyphen_email() -> None:
    prompt = "I need: First name, Last name, Email or phone."
    text = "Michelle pozas- Michellepozas@gmail.com"
    assert _redact(text, previous_assistant_message=prompt) == "<fn_1> <ln_1>- <em_1>"


def test_this_is_full_name_with_company_context_redacts_name_only() -> None:
    text = "This is Robbin Smith with Keller Williams Realty."
    assert _redact(text) == "This is <fn_1> <ln_1> with Keller Williams Realty."


def test_clients_two_full_names_are_both_redacted() -> None:
    text = "I'll be bringing clients Breann Wills and Jerad Leonard to visit."
    redacted = _redact(text)
    assert "Breann" not in redacted
    assert "Wills" not in redacted
    assert "Jerad" not in redacted
    assert "Leonard" not in redacted


def test_full_name_prompt_accepts_one_letter_last_initial() -> None:
    prompt = "Your name (first and last) and best contact method (email or phone)."
    assert _redact("tom w", previous_assistant_message=prompt) == "<fn_1> <ln_1>"


def test_first_name_prompt_accepts_three_part_name_with_middle_initial() -> None:
    prompt = "Got it! What's your first name?"
    assert _redact("Rebecca H Powell", previous_assistant_message=prompt) == "<fn_1> <mn1_1> <ln_1>"


def test_first_name_prompt_accepts_three_part_name_with_dotted_middle_initial() -> None:
    prompt = "Got it! What's your first name?"
    assert _redact("Rebecca H. Powell", previous_assistant_message=prompt) == "<fn_1> <mn1_1> <ln_1>"


def test_full_name_prompt_accepts_lowercase_three_part_name() -> None:
    prompt = "Quick info needed: your first and last name, plus email or phone."
    assert _redact("lauren caryk bunker", previous_assistant_message=prompt) == "<fn_1> <mn1_1> <ln_1>"


def test_full_name_prompt_accepts_unicode_last_name() -> None:
    prompt = "Please share your first and last name and the best way to reach you."
    assert _redact("Nancy Damián", previous_assistant_message=prompt) == "<fn_1> <ln_1>"


def test_last_name_prompt_with_known_first_and_contact_redacts_last_name_token() -> None:
    engine = PIIEngine()
    vault = PIIVault()
    first_prompt = "What's your first name?"
    last_prompt = "Thanks, Linda! I have your first name. I need last name and email or phone number."
    first = engine.redact("Linda", vault, previous_assistant_message=first_prompt).redacted_text
    follow_up = engine.redact(
        "Linda Mendoza lindamendoza1144@gmail.com 4699850049 desoto texas",
        vault,
        previous_assistant_message=last_prompt,
    ).redacted_text
    assert first == "<fn_1>"
    assert follow_up == "<fn_1> <ln_1> <em_1> <ph_1> desoto texas"


def test_full_name_prompt_does_not_redact_location_detail_line() -> None:
    prompt = "To connect you with our team, I need your name, email or phone, and which community or home."
    assert _redact("under Argyle ISD", previous_assistant_message=prompt) == "under Argyle ISD"


def test_plan_context_reply_uses_allowlist_and_keeps_floor_plan_name() -> None:
    prompt = "What floor plan interests you most?"
    text = "Carolina III"
    assert _redact(text, previous_assistant_message=prompt, non_name_allowlist=["Carolina III"]) == text


def test_plan_context_fuzzy_match_keeps_nearby_floor_plan_name() -> None:
    prompt = "Want to see available Redbud II homes or explore other plans?"
    text = "Cypress IO"
    assert _redact(text, previous_assistant_message=prompt, non_name_allowlist=["Cypress II"]) == text


def test_location_context_short_reply_is_not_treated_as_name() -> None:
    prompt = "Want to explore other communities, or shall I connect you with our team?"
    assert _redact("Grand Prairie", previous_assistant_message=prompt) == "Grand Prairie"


def test_community_manager_contact_offer_allows_a_three_part_name() -> None:
    text = "\nAvery Morgan Whitcombe."
    for prompt in (
        "Would you like me to collect your contact info so the community manager can schedule a tour?",
        "Can I share your contact information with our community sales manager?",
    ):
        assert _redact(text, previous_assistant_message=prompt) == "\n<fn_1> <mn1_1> <ln_1>."
        assert _redact(text, previous_assistant_message=prompt, pending_name_fields=["first_name"]) == (
            "\n<fn_1> <mn1_1> <ln_1>."
        )


def test_real_location_and_plan_questions_survive_the_community_manager_cue() -> None:
    text = "Avery Morgan Whitcombe"
    offer = "Can I collect your contact info for the community manager?"
    for prompt in (
        "Which community should the manager schedule your tour at?",
        f"{offer} Which community are you interested in?",
        f"{offer} Which floor plan are you interested in?",
    ):
        assert _redact(text, previous_assistant_message=prompt) == text


def test_community_manager_contact_offer_preserves_non_name_replies() -> None:
    prompt = "Can I collect your contact details for the community manager?"
    for text, allowlist in (
        ("Avery Morgan Whitcombe", ["Avery Morgan Whitcombe"]),
        ("Avery Morgn Whitcombe", ["Avery Morgan Whitcombe"]),
        ("Cypres II", ["Cypress II"]),
        ("Cypress II", []),
        ("Avery Morgan II", []),
        ("Grand Prairie", []),
        ("Zqx Zzyw Qxx", []),
    ):
        assert _redact(text, previous_assistant_message=prompt, non_name_allowlist=allowlist) == text


def test_contact_lookup_phrase_is_not_treated_as_user_name() -> None:
    text = "EMAIL ADDRESS FOR MATT CONEDERA"
    assert _redact(text) == text


def test_location_context_does_not_disable_explicit_name_intro() -> None:
    prompt = "Which community are you interested in?"
    text = "My name is John Smith"
    assert _redact(text, previous_assistant_message=prompt) == "My name is <fn_1> <ln_1>"


def test_bare_region_coverage_phrase_stays_visible_without_an_allowlist() -> None:
    for text in ("\nNew Jersey Beyond", "New York Beyond.", "New Jersey and Beyond"):
        vault = PIIVault()
        result = PIIEngine().redact(text, vault)

        assert result.redacted_text == text
        assert result.replacements == {}
        assert vault.items() == {}


def test_region_coverage_guard_preserves_name_detection_with_name_evidence() -> None:
    assert _redact("Avery Morgan Beyond") == "<fn_1> <mn1_1> <ln_1>"
    assert _redact("My name is New Jersey Beyond") == "My name is <fn_1> <mn1_1> <ln_1>"
    assert _redact("New Jersey Beyond", previous_assistant_message="What's your full name?") == (
        "<fn_1> <mn1_1> <ln_1>"
    )


def test_business_signature_company_name_is_not_redacted() -> None:
    assert _redact("Pro Page Profiles") == "Pro Page Profiles"


def test_full_name_prompt_accepts_lowercase_two_token_name() -> None:
    prompt = "What's your first name and last name?"
    assert _redact("brittany moronta", previous_assistant_message=prompt) == "<fn_1> <ln_1>"


def test_full_name_prompt_with_city_first_token_and_phone_redacts_name() -> None:
    prompt = "First name? Last name? Best contact method—email or phone?"
    text = "Justin Serene, phone, 5303005285"
    assert _redact(text, previous_assistant_message=prompt, non_name_allowlist=["Justin"]) == (
        "<fn_1> <ln_1>, phone, <ph_1>"
    )


def test_name_correction_reply_redacts_updated_last_name_near_match() -> None:
    engine = PIIEngine()
    vault = PIIVault()
    first_prompt = "What's your first and last name?"
    correction_prompt = "Thanks, Dean! What's your preferred contact method—email or phone number?"
    first = engine.redact("Dean Frew", vault, previous_assistant_message=first_prompt).redacted_text
    correction = engine.redact("Dean Free", vault, previous_assistant_message=correction_prompt).redacted_text
    assert first == "<fn_1> <ln_1>"
    assert correction == "<fn_1> <ln_1>"


def test_name_correction_single_word_last_name_restores_ln_token() -> None:
    engine = PIIEngine()
    vault = PIIVault()
    first_prompt = "What's your first and last name?"
    correction_prompt = "What's your preferred contact method—email or phone number?"
    initial = engine.redact("Dean Frew", vault, previous_assistant_message=first_prompt).redacted_text
    corrected = engine.redact("Dean Free", vault, previous_assistant_message=correction_prompt).redacted_text
    last_only = engine.redact("Frew", vault, previous_assistant_message=correction_prompt).redacted_text
    assert initial == "<fn_1> <ln_1>"
    assert corrected == "<fn_1> <ln_1>"
    assert last_only == "<ln_1>"


def test_name_correction_with_negative_contact_reply_updates_last_name_token() -> None:
    engine = PIIEngine()
    vault = PIIVault()
    _ = engine.redact("Victoria", vault, previous_assistant_message="What's your first name?").redacted_text
    initial = engine.redact(
        "Weavver",
        vault,
        previous_assistant_message="Just for our records—what's your last name?",
    ).redacted_text
    corrected = engine.redact(
        "Weaver and no",
        vault,
        previous_assistant_message="Do you have an email we can use just in case?",
    ).redacted_text
    assert initial == "<ln_1>"
    assert corrected == "<ln_1> and no"
    assert vault.items()["<ln_1>"] == "Weaver"


def test_name_correction_negative_contact_tail_requires_near_match() -> None:
    engine = PIIEngine()
    vault = PIIVault()
    _ = engine.redact("Victoria", vault, previous_assistant_message="What's your first name?").redacted_text
    _ = engine.redact(
        "Weavver",
        vault,
        previous_assistant_message="Just for our records—what's your last name?",
    ).redacted_text
    redacted = engine.redact(
        "Pricing and no",
        vault,
        previous_assistant_message="Do you have an email we can use just in case?",
    ).redacted_text
    assert redacted == "Pricing and no"
    assert vault.items()["<ln_1>"] == "Weavver"


def test_name_and_best_contact_prompt_redacts_name_plus_phone() -> None:
    prompt = "What's your name and best contact info? I can have our team reach out."
    assert _redact("Geetha 4699610539", previous_assistant_message=prompt) == "<fn_1> <ph_1>"


def test_affirmative_name_phone_reply_redacts_name_tokens() -> None:
    text = "Yes janeth Vega 214-868-5050"
    assert _redact(text) == "Yes <fn_1> <ln_1> <ph_1>"


def test_direction_suffix_phrase_is_not_name() -> None:
    assert _redact("Kreymer East") == "Kreymer East"


def test_common_west_surname_still_redacts() -> None:
    assert _redact("John West") == "<fn_1> <ln_1>"


def test_signature_tail_name_with_brokerage_cue_is_redacted() -> None:
    text = "Hi there. Can you tell me your current buyer incentives for Willow Wood? Robie Dodson C21 Judge Fite"
    assert _redact(text) == (
        "Hi there. Can you tell me your current buyer incentives for Willow Wood? <fn_1> <ln_1> C21 Judge Fite"
    )


def test_signature_tail_name_after_sentence_is_redacted() -> None:
    text = "Good afternoon. I just submitted a warranty request. I just want to confirm that it was received. Dennis Larkin"
    assert _redact(text) == (
        "Good afternoon. I just submitted a warranty request. I just want to confirm that it was received. <fn_1> <ln_1>"
    )


def test_signature_tail_name_after_dash_is_redacted() -> None:
    text = "Good afternoon. I just submitted a warranty request and want to confirm it was received - Dennis Larkin"
    assert _redact(text) == (
        "Good afternoon. I just submitted a warranty request and want to confirm it was received - <fn_1> <ln_1>"
    )


def test_signature_tail_name_in_parentheses_is_redacted() -> None:
    text = "Good afternoon. I just submitted a warranty request and want to confirm it was received (Dennis Larkin)"
    assert _redact(text) == (
        "Good afternoon. I just submitted a warranty request and want to confirm it was received (<fn_1> <ln_1>)"
    )


def test_closing_signature_name_after_thank_you_is_redacted() -> None:
    text = (
        "Please have a representative reach out to us at 775-555-1212 or test@example.com "
        "at your convenience. Thank you, Brent Jorgen"
    )
    assert _redact(text) == (
        "Please have a representative reach out to us at <ph_1> or <em_1> "
        "at your convenience. Thank you, <fn_1> <ln_1>"
    )


def test_closing_without_signature_name_is_not_redacted() -> None:
    assert _redact("That will be all thank you") == "That will be all thank you"


def test_form_labelled_name_line_is_redacted_deterministically() -> None:
    text = "Your name (first & last): Yash Bhimani"
    assert _redact(text) == "Your name (first & last): <fn_1> <ln_1>"


def test_realtor_pair_intro_redacts_both_name_pairs() -> None:
    text = (
        "Hedy LeBlanc, Ebby Halliday, Realtors.  Are there any move-in or spec homes soon "
        "to be ready in Mosaic Community, Celina"
    )
    assert _redact(text) == (
        "<fn_1> <ln_1>, <mn1_1> <mn2_1>, Realtors.  Are there any move-in or spec homes soon "
        "to be ready in Mosaic Community, Celina"
    )


def test_first_name_prompt_does_not_redact_sentence_starter_questions() -> None:
    prompt = "What's your first name?"
    assert _redact("List the finishes used in the 2200sqft", previous_assistant_message=prompt) == (
        "List the finishes used in the 2200sqft"
    )
    assert _redact("Are these finishes builder finishes or high end", previous_assistant_message=prompt) == (
        "Are these finishes builder finishes or high end"
    )
    assert _redact("why this house is not showing in your website?", previous_assistant_message=prompt) == (
        "why this house is not showing in your website?"
    )
    assert _redact("Can you tell me if its under construction", previous_assistant_message=prompt) == (
        "Can you tell me if its under construction"
    )
    assert _redact("great Can you also find out the approx price please", previous_assistant_message=prompt) == (
        "great Can you also find out the approx price please"
    )


def test_hello_assistant_name_is_not_redacted() -> None:
    assert _redact("Hello Mia") == "Hello Mia"


def test_form_label_alt_requires_colon_or_dash() -> None:
    assert _redact("First name is fine") == "First name is fine"
    assert _redact("First name: Tess") == "First name: <fn_1>"


def test_i_am_limiting_information_phrase_is_not_redacted() -> None:
    text = "email: kc6845640@gmail.com. When they reach me, I will provide more details. I am limiting information I'm giving you now"
    assert _redact(text).endswith("I am limiting information I'm giving you now")


def test_contact_prompt_acknowledgements_are_not_redacted() -> None:
    prompt = "Would you like me to grab your contact info so they can send you detailed lot specs?"
    assert _redact("Sure", previous_assistant_message=prompt) == "Sure"
    assert _redact("either is good", previous_assistant_message=prompt) == "either is good"
    assert _redact("no im good thanks", previous_assistant_message=prompt) == "no im good thanks"


def test_first_name_prompt_with_inline_email_and_phone_redacts_first_name() -> None:
    prompt = "Please provide your first name, email, and phone number."
    text = "John, john@example.com 123-465-7890"
    assert _redact(text, previous_assistant_message=prompt) == "<fn_1>, <em_1> <ph_1>"


def test_email_prompt_joins_short_digit_fragment_before_email() -> None:
    engine = PIIEngine()
    vault = PIIVault()
    prompt = "Just for backup, what's the best email to reach you at?"
    result = engine.redact("Brenda J5 19@yahoo.com.", vault, previous_assistant_message=prompt)
    assert result.redacted_text == "Brenda <em_1>."
    assert vault.items()["<em_1>"] == "J519@yahoo.com"


def test_email_prompt_joins_name_fragment_before_short_common_domain_email() -> None:
    engine = PIIEngine()
    vault = PIIVault()
    prompt = "To book a home, I'll need your email or phone number. Which would you prefer?"
    result = engine.redact("my email is salmafirdous 52@yahoo.com", vault, previous_assistant_message=prompt)
    assert result.redacted_text == "my email is <em_1>"
    assert vault.items()["<em_1>"] == "salmafirdous52@yahoo.com"


def test_email_prompt_respects_confirmed_short_common_domain_email_without_fragment() -> None:
    engine = PIIEngine()
    vault = PIIVault()
    prompt = "What's the best email to reach you at?"
    result = engine.redact("my email is ab@yahoo.com", vault, previous_assistant_message=prompt)
    assert result.redacted_text == "my email is <em_1>"
    assert vault.items()["<em_1>"] == "ab@yahoo.com"


def test_spaced_email_join_requires_email_prompt_and_digit_fragment() -> None:
    engine = PIIEngine()
    vault = PIIVault()
    prompt = "Just for backup, what's the best email to reach you at?"
    result = engine.redact("Brenda abc 19@yahoo.com.", vault, previous_assistant_message=prompt)
    assert result.redacted_text == "<fn_1> <ln_1> <em_1>."
    assert vault.items()["<em_1>"] == "19@yahoo.com"
    assert _redact("Brenda J5 19@yahoo.com.") == "Brenda J5 <em_1>."


def test_last_name_labelled_reply_without_colon_is_still_redacted() -> None:
    assert _redact("Last name Jonson") == "Last name <ln_1>"


def test_contact_preference_reply_is_not_parsed_as_name() -> None:
    prompt = "Would you prefer I send those details to your email or phone so you can share them with your clients?"
    assert _redact("here is fine", previous_assistant_message=prompt) == "here is fine"


def test_contact_then_name_follow_up_redacts_single_name_reply() -> None:
    prompt = (
        "Got it! Is that your phone number, or did you mean something else? "
        "Just want to make sure I have it right before I grab your name."
    )
    assert _redact("Santosh", previous_assistant_message=prompt) == "<fn_1>"


def test_phone_with_parenthetical_name_redacts_parenthetical_name() -> None:
    text = "Sure 682-230-1450 (Nick)"
    assert _redact(text) == "Sure <ph_1> (<fn_1>)"


def test_contact_with_parenthetical_channel_qualifier_does_not_redact_qualifier() -> None:
    cases = (
        "Phone (messaging) 555-123-4567",
        "Phone (SMS) 555-123-4567",
        "Phone (texting) 555-123-4567",
        "Email (email) visitor@example.com",
    )
    expected = (
        "Phone (messaging) <ph_1>",
        "Phone (SMS) <ph_1>",
        "Phone (texting) <ph_1>",
        "Email (email) <em_1>",
    )
    for text, redacted in zip(cases, expected):
        assert _redact(text) == redacted


def test_messaging_remains_protectable_as_an_explicit_name() -> None:
    assert _redact("My first name is Messaging") == "My first name is <fn_1>"
    assert _redact("Messaging", previous_assistant_message="What's your first name?") == "<fn_1>"


def test_first_name_prompt_with_parenthetical_alias_redacts_both_names() -> None:
    prompt = "Great! I'll get your details so the team can reach out. What's your first name?"
    assert _redact("Debbie (Debra)", previous_assistant_message=prompt) == "<fn_1> (<fn_2>)"


def test_first_name_prompt_with_explanation_tail_redacts_name_only() -> None:
    prompt = "Great! What's your first name?"
    assert _redact("Deborah like in The Book of Genesis.", previous_assistant_message=prompt) == (
        "<fn_1> like in The Book of Genesis."
    )
    assert _redact("Jon, just like the finish", previous_assistant_message=prompt) == "<fn_1>, just like the finish"


def test_first_name_prompt_with_contact_preference_sentence_redacts_name_only() -> None:
    prompt = "Got it—I have your email. What's your first name?"
    cases = {
        "Shiraz. You can text me too": "<fn_1>. You can text me too",
        "Shiraz. phone me too": "<fn_1>. phone me too",
        "Shiraz. message me too after 5": "<fn_1>. message me too after 5",
        "Shiraz. call me tomorrow": "<fn_1>. call me tomorrow",
        "Shiraz. email me when you can": "<fn_1>. email me when you can",
        "Shiraz. send me a message too": "<fn_1>. send me a message too",
    }
    for text, expected in cases.items():
        assert _redact(text, previous_assistant_message=prompt) == expected


def test_first_name_prompt_contact_preference_sentence_preserves_later_pii_redaction() -> None:
    prompt = "Got it—I have your email. What's your first name?"
    assert _redact("Shiraz. email me at shiraz@example.com too", previous_assistant_message=prompt) == (
        "<fn_1>. email me at <em_1> too"
    )
    assert _redact("Shiraz. call me at 555-123-4567 too", previous_assistant_message=prompt) == (
        "<fn_1>. call me at <ph_1> too"
    )


def test_first_name_prompt_contact_preference_without_leading_name_stays_unredacted() -> None:
    prompt = "Got it—I have your email. What's your first name?"
    cases = [
        "You can text me too",
        "phone me too",
        "message me too after 5",
        "call me tomorrow",
        "email me when you can",
    ]
    for text in cases:
        assert _redact(text, previous_assistant_message=prompt) == text


def test_first_name_prompt_explanation_tail_does_not_redact_blocked_starter() -> None:
    prompt = "Great! What's your first name?"
    assert _redact("Like the Jasmine", previous_assistant_message=prompt) == "Like the Jasmine"


def test_full_name_prompt_with_explanation_tail_redacts_name_only() -> None:
    prompt = "What's your first and last name?"
    assert _redact("Jon Matte, just like the finish", previous_assistant_message=prompt) == (
        "<fn_1> <ln_1>, just like the finish"
    )


def test_first_name_prompt_with_dash_alias_redacts_both_names() -> None:
    prompt = "What's your first name?"
    assert _redact("Jon - Jonathan", previous_assistant_message=prompt) == "<fn_1> - <fn_2>"


def test_first_name_prompt_with_short_for_alias_redacts_both_names() -> None:
    prompt = "What's your first name?"
    assert _redact("Jim - short for James", previous_assistant_message=prompt) == "<fn_1> - short for <fn_2>"


def test_blossom_ai_phrase_is_not_redacted() -> None:
    assert _redact("Blossom AI") == "Blossom AI"


def test_yes_last_name_is_phrase_redacts_only_actual_last_name() -> None:
    prompt = "I need your last name and email."
    text = "Yes last name is Khanal. Email is barishakhanal@gmail.com"
    assert _redact(text, previous_assistant_message=prompt) == "Yes last name is <ln_1>. Email is <em_1>"


def test_business_name_lines_are_not_redacted() -> None:
    assert _redact("Corporate Class Crew") == "Corporate Class Crew"
    assert _redact("Crystal Care Janitorial") == "Crystal Care Janitorial"


def test_incentive_ts_phrase_is_not_redacted() -> None:
    assert _redact("Incentive TS") == "Incentive TS"


def test_move_in_ready_all_caps_phrase_is_not_redacted() -> None:
    assert _redact("MOVE IN READY") == "MOVE IN READY"


def test_yes_would_like_phrase_is_not_redacted_as_name() -> None:
    text = "Yes would like to look at the home. Have someone call me Monday 775.544.6095"
    assert _redact(text) == "Yes would like to look at the home. Have someone call me Monday <ph_1>"


def test_sorry_typo_phrase_is_not_redacted_as_name() -> None:
    text = "Sorry typo 717 682 -6642"
    assert _redact(text) == "Sorry typo <ph_1>"


def test_typo_name_intro_my_nae_is_is_redacted() -> None:
    text = "yes I need to go to my break but here is my number 306 5961914 my nae is Edwibn"
    redacted = _redact(text)
    assert "<ph_1>" in redacted
    assert "<fn_1>" in redacted


def test_last_name_prompt_allows_full_name_correction_phrase() -> None:
    engine = PIIEngine()
    vault = PIIVault()
    first = engine.redact(
        "yes I need to go to my break but here is my number 306 5961914 my nae is Edwibn",
        vault,
    ).redacted_text
    corrected = engine.redact(
        "Edwin Malang my full name",
        vault,
        previous_assistant_message="Perfect! I've got your info. Quick question—what's your last name for the team's records?",
    ).redacted_text
    assert "<fn_1>" in first
    assert corrected == "<fn_1> <ln_1> my full name"


def test_street_suffix_phrase_with_terrace_is_not_redacted() -> None:
    assert _redact("Taskamanwa TERRACE") == "Taskamanwa TERRACE"


def test_first_name_prompt_with_existing_contact_accepts_two_token_lowercase_name() -> None:
    engine = PIIEngine()
    vault = PIIVault()
    _ = engine.redact("chiragrealtor25@gmail.com", vault).redacted_text
    redacted = engine.redact(
        "chirag chaudhari",
        vault,
        previous_assistant_message="Got it! What's your first name so I can get those Brighton details sent over?",
    ).redacted_text
    assert redacted == "<fn_1> <ln_1>"


def test_first_name_prompt_with_affirmative_then_name_and_prose_redacts_name_only() -> None:
    prompt = "Thanks for sharing that! Just to confirm—is that the best number to reach you? And what's your first name?"
    text = "Yes Genevieve, I live currently in Idaho Twin Falls. So I’ll be looking to sell my home to relocate."
    assert _redact(text, previous_assistant_message=prompt) == (
        "Yes <fn_1>, I live currently in Idaho Twin Falls. So I’ll be looking to sell my home to relocate."
    )


def test_last_name_prompt_with_trailing_request_still_redacts_last_name() -> None:
    prompt = "What's your last name, just in case?"
    assert _redact("Doyon could you schedule for all of these", previous_assistant_message=prompt) == (
        "<ln_1> could you schedule for all of these"
    )


def test_last_name_prompt_with_punctuated_prose_tail_redacts_last_name_only() -> None:
    prompt = "Just to round things out—what's your last name?"
    assert _redact("Nguyen. And I can text any time", previous_assistant_message=prompt) == (
        "<ln_1>. And I can text any time"
    )
    assert _redact("Nguyen! I can text any time", previous_assistant_message=prompt) == (
        "<ln_1>! I can text any time"
    )
    assert _redact("Burns. We are also interested in move in ready homes", previous_assistant_message=prompt) == (
        "<ln_1>. We are also interested in move in ready homes"
    )


def test_last_name_prompt_sentence_starters_without_name_are_not_redacted() -> None:
    prompt = "Just to round things out—what's your last name?"
    assert _redact("We are also interested in move in ready homes", previous_assistant_message=prompt) == (
        "We are also interested in move in ready homes"
    )
    assert _redact("Also interested in move in ready homes", previous_assistant_message=prompt) == (
        "Also interested in move in ready homes"
    )
    assert _redact("My question is about move in ready homes", previous_assistant_message=prompt) == (
        "My question is about move in ready homes"
    )


def test_last_name_prompt_with_gratitude_prefix_redacts_last_name_only() -> None:
    prompt = "Just for our records—what's your last name?"
    cases = {
        "Thank you. Huffaker": "Thank you. <ln_1>",
        "Thank you Huffaker": "Thank you <ln_1>",
        "Thank you, Huffaker": "Thank you, <ln_1>",
        "Thanks Huffaker": "Thanks <ln_1>",
        "Thanks. Huffaker": "Thanks. <ln_1>",
        "Thx Huffaker": "Thx <ln_1>",
        "Ty Huffaker": "Ty <ln_1>",
        "Thank Huffaker": "Thank <ln_1>",
        "Thankyou Huffaker": "Thankyou <ln_1>",
    }
    for text, expected in cases.items():
        assert _redact(text, previous_assistant_message=prompt) == expected


def test_last_name_prompt_does_not_redact_gratitude_continuations() -> None:
    prompt = "Just for our records—what's your last name?"
    cases = (
        "Thank you so very much",
        "Thank you very much",
        "Thank you so much for your help",
        "Thanks so much!",
    )
    for text in cases:
        assert _redact(text, previous_assistant_message=prompt) == text


def test_so_remains_protectable_as_a_surname() -> None:
    prompt = "Just for our records—what's your last name?"
    assert _redact("So", previous_assistant_message=prompt) == "<ln_1>"
    assert _redact("My last name is So") == "My last name is <ln_1>"
    assert _redact("Thank you So", previous_assistant_message=prompt) == "Thank you <ln_1>"


def test_first_name_on_file_then_last_name_prompt_redacts_surname() -> None:
    prompt = (
        "Perfect! I've got <em_1> and your first name on file. Kate will reach out shortly. "
        "Just for our records—what's your last name?"
    )
    assert _redact("Bravo", previous_assistant_message=prompt) == "<ln_1>"


def test_prompted_same_name_phrase_is_referential_but_explicit_names_remain_protected() -> None:
    prompt = "Is Regina your first name, or should I use a different name?"
    assert _redact("Same name", previous_assistant_message=prompt) == "Same name"
    assert _redact("Same name!", previous_assistant_message=prompt) == "Same name!"
    assert _redact("My name is Same Name") == "My name is <fn_1> <ln_1>"
    assert _redact("First name is Same") == "First name is <fn_1>"


def test_last_name_prompt_accepts_unicode_apostrophe_last_name() -> None:
    prompt = "Just for our records—what's your last name?"
    assert _redact("D’Angelo", previous_assistant_message=prompt) == "<ln_1>"


def test_last_name_prompt_keeps_possessive_suffix_outside_name_token() -> None:
    engine = PIIEngine()
    vault = PIIVault()
    redacted = engine.redact(
        "D’Angelo’s",
        vault,
        previous_assistant_message="Just for our records—what's your last name?",
    ).redacted_text
    assert redacted == "<ln_1>’s"
    assert vault.items()["<ln_1>"] == "D’Angelo"


def test_last_name_prompt_with_prose_starter_only_is_not_redacted() -> None:
    prompt = "Just to round things out—what's your last name?"
    assert _redact("And I can text any time", previous_assistant_message=prompt) == "And I can text any time"
    assert _redact("Can you text me any time", previous_assistant_message=prompt) == "Can you text me any time"
    assert _redact("Thank you for your help", previous_assistant_message=prompt) == "Thank you for your help"
    assert _redact("Thanks", previous_assistant_message=prompt) == "Thanks"


def test_location_topic_cue_with_allowlisted_city_is_not_name() -> None:
    assert _redact("Location Regina", non_name_allowlist=["Regina"]) == "Location Regina"
    assert _redact("Regina Location", non_name_allowlist=["Regina"]) == "Regina Location"
    assert _redact("Pricing Westerra", non_name_allowlist=["Westerra"]) == "Pricing Westerra"
    assert _redact("Westerra pricing", non_name_allowlist=["Westerra"]) == "Westerra pricing"


def test_prompted_last_name_reply_does_not_redact_question_starter() -> None:
    prompt = "Excellent, Shad! Our team will reach out shortly. What's your last name, just in case?"
    assert _redact("When can i expect the call", previous_assistant_message=prompt) == "When can i expect the call"


def test_prompted_first_name_reply_does_not_redact_contact_label_before_phone() -> None:
    prompt = "Got it! What's your first name?"
    assert _redact("Cell 3065026050", previous_assistant_message=prompt) == "Cell <ph_1>"


def test_last_name_prompt_accepts_two_token_full_name_reply() -> None:
    prompt = "Perfect! The team will reach out with the address and parking details. Last name for our records?"
    assert _redact("Mohammad sultan", previous_assistant_message=prompt) == "<fn_1> <ln_1>"


def test_and_is_not_captured_as_last_name_then_repeated() -> None:
    engine = PIIEngine()
    vault = PIIVault()
    first_prompt = "What's your first name, and would you prefer I reach out via email or phone?"
    first = engine.redact(
        "Raymond and I can be reached @ 306 531-6571",
        vault,
        previous_assistant_message=first_prompt,
    ).redacted_text
    follow_up = engine.redact(
        "Probably at lease 3 bedrooms and a finished basement suite",
        vault,
    ).redacted_text
    assert first == "<fn_1> and I can be reached @ <ph_1>"
    assert follow_up == "Probably at lease 3 bedrooms and a finished basement suite"


def test_property_feature_questions_are_not_redacted_as_names() -> None:
    prompt = "Any of these catching your eye?"
    cases = (
        "BASEMENT FINISHED?",
        "FINISHED BASEMENT?",
        "GARAGE INCLUDED?",
        "KITCHEN ISLAND?",
        "MASTER DOWN?",
        "PRIMARY BEDROOM?",
        "UNFINISHED BASEMENT?",
        "LOFT INCLUDED?",
    )
    for text in cases:
        assert _redact(text, previous_assistant_message=prompt) == text


def test_explicit_identity_and_contact_flows_still_redact() -> None:
    assert _redact("Hi this is John Smith with a basement question") == (
        "Hi this is <fn_1> <ln_1> with a basement question"
    )
    assert _redact("Hi this is John Smith, 555-123-4567") == (
        "Hi this is <fn_1> <ln_1>, <ph_1>"
    )
    assert _redact("John Smith john@example.com") == "<fn_1> <ln_1> <em_1>"
    assert _redact("John Smith 555-123-4567") == "<fn_1> <ln_1> <ph_1>"


def test_va_homebuying_context_phrase_is_not_name() -> None:
    assert _redact("also i am VA") == "also i am VA"


def test_my_name_is_with_prose_tail_redacts_name_only() -> None:
    text = (
        "My name is Dustin I work at Site Services of Nevada we do portable toilets. "
        "Who handels that for you in the Reno and surrounding areas?"
    )
    assert _redact(text).startswith("My name is <fn_1> I work at Site Services of Nevada")


def test_last_name_prompt_with_known_first_inside_longer_reply_redacts_ln() -> None:
    engine = PIIEngine()
    vault = PIIVault()
    _ = engine.redact("Jackie", vault, previous_assistant_message="And your first name?").redacted_text
    redacted = engine.redact(
        "I'm a realtor Jackie Mead",
        vault,
        previous_assistant_message="Just for our records—what's your last name?",
    ).redacted_text
    assert redacted == "I'm a realtor <fn_1> <ln_1>"


def test_first_name_prompt_accepts_full_name_with_realtor_license_tail() -> None:
    prompt = "Great! I have your contact info. Now, what's your first name?"
    assert _redact("Rita Eissmann, Realtor S.195235", previous_assistant_message=prompt) == (
        "<fn_1> <ln_1>, Realtor S.195235"
    )


def test_prompted_realtor_tail_respects_non_name_allowlist() -> None:
    prompt = "Great! I have your contact info. Now, what's your first name?"
    assert (
        _redact(
            "Rushing Waters, Realtor S.195235",
            previous_assistant_message=prompt,
            non_name_allowlist=["Rushing Waters"],
        )
        == "Rushing Waters, Realtor S.195235"
    )


def test_phone_then_two_token_name_redacts_both_name_tokens() -> None:
    assert _redact("4156909283 Stanley chia") == "<ph_1> <fn_1> <ln_1>"


def test_phone_ellipsis_then_full_name_after_last_name_prompt_redacts_both_names() -> None:
    prompt = "Just for our records—what's your last name?"
    assert _redact("4156909283...Raymond Bryant", previous_assistant_message=prompt) == (
        "<ph_1>...<fn_1> <ln_1>"
    )
    assert _redact("415-690-9283... Raymond Bryant", previous_assistant_message=prompt) == (
        "<ph_1>... <fn_1> <ln_1>"
    )


def test_phone_ellipsis_does_not_create_unprompted_or_lowercase_name_evidence() -> None:
    assert _redact("4156909283...Raymond Bryant") == "<ph_1>...Raymond Bryant"
    prompt = "Just for our records—what's your last name?"
    assert _redact("4156909283...finished basement", previous_assistant_message=prompt) == (
        "<ph_1>...finished basement"
    )


def test_coordinated_name_phrase_is_still_redacted() -> None:
    text = "Good morning, I'd like to register my clients, Paul and kelly Townsend."
    assert _redact(text) == "Good morning, I'd like to register my clients, <fn_1> and <mn1_1> <ln_1>."


def test_utility_and_concierge_service_phrases_are_not_redacted_as_names() -> None:
    assert _redact("Utility Concierge") == "Utility Concierge"
    assert _redact("Utility Services") == "Utility Services"
    assert _redact("Home Concierge") == "Home Concierge"


def test_contact_then_explicit_name_is_redacted() -> None:
    assert _redact("Phone is 951 990 5303, name is Pat Bennett") == "Phone is <ph_1>, name is <fn_1> <ln_1>"


def test_explicit_first_name_is_phrase_is_redacted() -> None:
    assert _redact("My first name is Thibaotran. Thank you!") == "My first name is <fn_1>. Thank you!"
    assert _redact("First Name is Manik") == "First Name is <fn_1>"


def test_whose_number_lookup_does_not_redact_question_words_as_name() -> None:
    assert _redact("Whose number is (817) 809-8240?") == "Whose number is <ph_1>?"
    assert _redact("Who's phone is (817) 809-8240?") == "Who's phone is <ph_1>?"


def test_city_state_abbreviation_phrase_is_not_redacted_without_allowlist() -> None:
    assert _redact("Melissa TX") == "Melissa TX"
    assert _redact("Boise ID") == "Boise ID"
    assert _redact("Bend OR") == "Bend OR"


def test_allowlisted_community_name_is_not_redacted() -> None:
    assert _redact("Wildflower Ranch", non_name_allowlist=["Wildflower Ranch"]) == "Wildflower Ranch"


def test_reversed_last_name_label_is_redacted() -> None:
    assert _redact("Raza is my last name") == "<ln_1> is my last name"
    assert _redact("A is my last name") == "<ln_1> is my last name"


def test_my_name_is_with_middle_initial_and_contact_redacts_full_name() -> None:
    text = "My name is Luis R Ortiz Phone 214-717-2802 luisortiz.cruz@gmail.com Thanks"
    assert _redact(text) == "My name is <fn_1> <mn1_1> <ln_1> Phone <ph_1> <em_1> Thanks"


def test_lastname_is_initial_is_redacted() -> None:
    assert _redact("Lastname is A") == "Lastname is <ln_1>"


def test_all_caps_incentives_typo_topic_phrase_is_not_redacted_as_name() -> None:
    assert _redact("INCENTVES FIRST PLEASE") == "INCENTVES FIRST PLEASE"


def test_all_caps_question_topic_phrase_is_not_redacted_as_name() -> None:
    assert _redact("HOW ABOUT SUTTON", non_name_allowlist=["The Sutton"]) == "HOW ABOUT SUTTON"


def test_all_caps_name_after_name_prompt_still_redacts() -> None:
    assert _redact("JOHN SMITH", previous_assistant_message="What's your first and last name?") == "<fn_1> <ln_1>"


def test_repeated_place_reply_from_available_homes_context_is_not_name() -> None:
    prompt = (
        "I hear you—Rushing Waters has beautiful patio homes, but pricing there runs higher. "
        "Want me to show you move-in-ready patio homes under a specific price point in North Augusta or Grovetown instead?"
    )
    assert _redact("Rushing Waters", previous_assistant_message=prompt) == "Rushing Waters"
