import os
import json
import html
import hashlib
from itertools import chain
import pandas as pd
from answers import PROBLEMS, keep_tildes, stream_answer
from languages import (APP_LANGUAGES, LANGUAGES, MORE_LANGUAGES, app_language_for, is_rtl, label,
                       load_translation, reply_rule)
from photo_guide import (PhotoReport, load_details, build_photo_prompt,
                         check_report, build_question_prompt)
from places import AREAS, PHOTO_FOLDER, load_places
import rag
import pydeck as pdk
import streamlit as st
from google import genai
from google.genai import types

# ---------- Page setup ----------
# The name of the site. Change it here and it changes everywhere.
SITE_NAME = "Guide"
SITE_NAME_NEPALI = "मार्गदर्शक"

st.set_page_config(page_title=f"{SITE_NAME} ({SITE_NAME_NEPALI})", page_icon="🛕", layout="centered")

# Models to try, in order. If one is busy, we try the next one.
MODELS = [
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash-lite",
]

# Places shown on the first page, as the names of their files in data/
FIRST_PAGE_PLACES = ["nyatapola_temple", "changu_narayan", "pottery_square",
                     "nagarkot", "woodcarving_museum", "dattatreya_square"]


# ---------- Load the data (only once, then remembered) ----------
@st.cache_data
def load_knowledge():
    knowledge = ""
    places = []
    for filename in sorted(os.listdir("data")):
        if filename.endswith(".txt"):
            with open("data/" + filename, encoding="utf-8") as f:
                text = f.read()
            knowledge += text + "\n\n"
            # The first line of each file is "Place: <name>"
            places.append(text.split("\n")[0].replace("Place: ", ""))
    return knowledge, places


@st.cache_resource
def get_client():
    # Give up on a model if it doesn't answer within 30 seconds
    return genai.Client(http_options=types.HttpOptions(timeout=30000))


@st.cache_data
def load_visual_details(version):
    """version is the last time the file changed, so a corrected detail shows right away."""
    return load_details()


knowledge, places = load_knowledge()
visual_details = load_visual_details(os.path.getmtime("data/visual_details.json"))
client = get_client()


# ---------- Remember things while the page is open ----------
if "messages" not in st.session_state:
    st.session_state.messages = [
        {"role": "assistant",
         "content": "Namaste! I'm your heritage guide. Ask me anything."}
    ]


AVATARS = {"user": ":material/person:", "assistant": ":material/temple_hindu:"}


def new_chat():
    """Forget the conversation and keep only the greeting."""
    st.session_state.messages = st.session_state.messages[:1]


def ask(question, tapped=False):
    """Save a question so it gets answered on this run of the page.

    tapped means it came from a button, so the visitor didn't write it.
    """
    st.session_state.pending_question = question
    st.session_state.pending_tapped = tapped
    st.session_state.mode = "🛕 Heritage guide"


# ---------- Features (modes) ----------
# The value st.session_state.mode has for each feature
MODES = {
    "guide": "🛕 Heritage guide",
    "photo": "📸 What is this?",
    "talk": "🗣️ Talk to locals",
    "places": "📍 Places",
}

# The menu, in the order it is shown. For each feature: its name and its description, both
# from translations/, and its icon
MENU = {
    "guide": ("menu_ask", "help_ask", ":material/search:"),
    "places": ("menu_places", "help_places", ":material/temple_hindu:"),
    "photo": ("menu_photo", "help_photo", ":material/photo_camera:"),
    "talk": ("menu_talk", "help_talk", ":material/translate:"),
}

if "mode" not in st.session_state:
    st.session_state.mode = "🛕 Heritage guide"


def set_mode(new_mode):
    st.session_state.mode = new_mode


def go_home():
    """The name of the site leads back to the first page, like on a search engine."""
    new_chat()
    set_mode("🛕 Heritage guide")


# ---------- The look of the page (see style.css) ----------
@st.cache_data
def load_look(css_version):
    with open("style.css", encoding="utf-8") as f:
        return f"<style>{f.read()}</style>"


def photo_credit(photo):
    """Who took a photo and its licence. The licences ask us to show this."""
    shows = f" ({photo['shows']})" if "shows" in photo else ""
    return (f"{t('photo_credit')}{shows}: [{photo['author']}]({photo['source']}), "
            f"[{photo['license']}]({photo['license_url']})")


@st.cache_data
def load_place_info():
    return load_places()


st.html(load_look(os.path.getmtime("style.css")))


# ---------- Language ----------
# The first thing a visitor sees is the choice of language. It is kept in the address (?lang=fr),
# so a refresh or a saved link opens the site in the same language.
def forget_translations():
    """Translations made for one language make no sense after a switch to another."""
    st.session_state.pop("to_local", None)
    st.session_state.pop("to_tourist", None)


def choose_language(code):
    st.query_params["lang"] = code
    forget_translations()


def choose_from_list():
    choose_language(st.session_state.more_languages)


def change_language():
    """Show the choice again. The conversation is kept."""
    st.query_params.pop("lang", None)


def show_language_choice():
    st.html(f"""<div class="brand brand-small"><h1>{SITE_NAME} <span>({SITE_NAME_NEPALI})</span></h1>
        <p>Choose your language · भाषा छान्नुहोस्</p></div>""")
    # The language of the visitor's phone comes first, in red
    own = app_language_for(st.context.locale)
    codes = sorted(APP_LANGUAGES, key=lambda code: code != own)
    with st.container(key="languages"):
        for code in codes:
            st.button(APP_LANGUAGES[code][0], key="language_" + code, width="stretch",
                      type="primary" if code == own else "secondary",
                      on_click=choose_language, args=(code,))
    with st.container(key="more"):
        st.selectbox("More languages (buttons in English, answers in your language)", list(MORE_LANGUAGES),
                     index=None, format_func=label, placeholder="More languages", key="more_languages",
                     on_change=choose_from_list)


language = st.query_params.get("lang")
if language not in LANGUAGES:
    show_language_choice()
    st.stop()


@st.cache_data
def load_words(code, version):
    """version is the last time any translation changed, so a corrected translation shows right away."""
    return load_translation(code)


words = load_words(language, max(os.path.getmtime(file.path) for file in os.scandir("translations")))


def t(name, **values):
    """A text of the site in the visitor's language, e.g. t("tell_me", place="Nagarkot")."""
    return words["ui"][name].format(**values)


def translate_place(place):
    """A copy of a place with its name and description in the visitor's language."""
    name, about = words["places"].get(place["file"], (place["name"], place["about"]))
    photo = place["photo"]
    if photo and place["file"] in words["photos"]:
        photo = photo | {"shows": words["photos"][place["file"]]}
    return place | {"name": name, "about": about, "photo": photo, "english_name": place["name"]}


def name_for_question(place):
    """Both names, because the place files and the signs in the street use the English one."""
    if place["name"] == place["english_name"]:
        return place["name"]
    return f"{place['name']} ({place['english_name']})"


place_info = [translate_place(place) for place in load_place_info()]
right_to_left = is_rtl(words["ui"]["tagline"])
if right_to_left:
    st.html("""<style>.stMainBlockContainer, .stBottomBlockContainer { direction: rtl; }
        .stMarkdown, .stHeading, .stHeading *, .stCaptionContainer { text-align: start; }</style>""")


def text_box(text, key):
    """Right-to-left text needs its own box, so that its lists are also laid out from the right."""
    return st.container(key=("rtl_" if is_rtl(text) else "ltr_") + key)


mode = st.session_state.mode

# ---------- Top of the page ----------
# The first page is the name, one search box and the features below it.
# Every other page has a small name and the features in a row above its content.
just_arrived = (mode == "🛕 Heritage guide" and len(st.session_state.messages) == 1
                and "pending_question" not in st.session_state)


def show_menu(slugs):
    with st.container(key="menu", horizontal=True):
        for slug in slugs:
            name, description, icon = MENU[slug]
            st.button(t(name), key="mode_" + slug, icon=icon, help=t(description),
                      type="primary" if mode == MODES[slug] else "secondary",
                      on_click=set_mode, args=(MODES[slug],))


def show_language_button():
    st.button(LANGUAGES[language][0], key="change_language", icon=":material/language:", type="tertiary",
              help=t("change_language"), on_click=change_language)


if just_arrived:
    with st.container(key="first_top"):
        show_language_button()
else:
    with st.container(key="top"):
        with st.container(key="name_row", horizontal=True, vertical_alignment="center"):
            st.button(f"{SITE_NAME} :small[({SITE_NAME_NEPALI})]", key="home", type="tertiary", on_click=go_home)
            show_language_button()
        show_menu(MENU)


# =====================================================================
# MODE 1: HERITAGE GUIDE (chat)
# =====================================================================
@st.cache_resource
def load_search_index(index_version):
    """The passages and their embeddings (None if index/embeddings.npz is missing or out of date).

    index_version is the time the index file last changed, so a new index is loaded right away.
    """
    passages = rag.load_passages()
    return passages, rag.load_vectors(passages)


def recent_conversation():
    # Include the last few messages so the guide understands follow-up questions
    history = ""
    for message in st.session_state.messages[-6:]:
        if not message["content"]:
            continue  # the AI gave no answer here
        speaker = "Visitor" if message["role"] == "user" else "Guide"
        history += f"{speaker}: {rag.remove_citations(message['content'])}\n"
    return history


def prepare_question(question, tapped):
    """Return the prompt, and the passages it uses (None if the whole knowledge base is sent)."""
    rule = reply_rule(language, tapped)
    index_version = os.path.getmtime(rag.INDEX_FILE) if os.path.exists(rag.INDEX_FILE) else None
    passages, vectors = load_search_index(index_version)
    if vectors is not None:
        earlier_questions = [m["content"] for m in st.session_state.messages if m["role"] == "user"]
        previous_question = earlier_questions[-1] if earlier_questions else None
        try:
            found = rag.find_passages(client, question, previous_question, passages, vectors)
            return rag.build_prompt(question, recent_conversation(), found, passages, rule), found
        except Exception:
            pass  # the search is not available right now, so send everything instead
    return rag.build_full_prompt(question, recent_conversation(), knowledge, rule), None


def show_sources(answer, found):
    """Under an answer: the sources it cites, and the passages the search found."""
    cited = rag.cited_passages(answer, found)
    if cited:
        lines = []
        for place, (numbers, sources) in rag.group_by_place(cited).items():
            links = ", ".join(f"[{name}]({url})" for name, url in sources)
            lines.append(f"**[{', '.join(map(str, numbers))}]** {place}: {links}")
        st.caption(f"**{t('sources')}**  \n" + "  \n".join(lines))
    with st.expander(t("how_found"), icon=":material/search:"):
        st.caption(t("how_found_intro", count=len(found)))
        for number, passage in enumerate(found, start=1):
            used = f" · {t('used')}" if number in cited else ""
            st.markdown(f"**[{number}] {passage['place']}**{used}")
            st.text(passage["text"])


def ask_again():
    """Forget the last question and its answer, and ask the question once more."""
    question = st.session_state.messages[-2]
    del st.session_state.messages[-2:]
    ask(question["content"], question["tapped"])


def show_chat_box():
    st.chat_input(t("search_hint"), key="typed_question",
                  on_submit=lambda: ask(st.session_state.typed_question))


if mode == "🛕 Heritage guide":
    # Show the conversation so far (the first message is the greeting below)
    for i, message in enumerate(st.session_state.messages[1:]):
        with st.chat_message(message["role"], avatar=AVATARS[message["role"]]):
            with text_box(message["content"], f"message_{i}"):
                st.markdown(keep_tildes(message["content"]))
            if message.get("problem"):
                st.warning(t(PROBLEMS[message["problem"]]))
                if message is st.session_state.messages[-1]:
                    st.button(t("try_again"), icon=":material/refresh:", on_click=ask_again)
            if message.get("found") and message["content"]:
                show_sources(message["content"], message["found"])

    # The first page
    if just_arrived:
        st.html(f"""<div class="brand"><h1>{SITE_NAME} <span>({SITE_NAME_NEPALI})</span></h1>
            <p>{t('tagline')}</p></div>""")
        with st.container(key="search"):  # inside a container, the box stays here instead of at the bottom
            show_chat_box()
        show_menu([slug for slug in MENU if slug != "guide"])

        by_file = {place["file"]: place for place in place_info}
        with st.container(key="windows", horizontal=True):
            for name in FIRST_PAGE_PLACES:
                place = by_file[name]
                with st.container(key="window_" + name):
                    st.image(f"{PHOTO_FOLDER}/{place['photo']['file']}", width="stretch")
                    st.button(place["name"], key="first_" + name, type="tertiary",
                              on_click=ask, args=(t("tell_me", place=name_for_question(place)), True))
    else:
        show_chat_box()

    # A question can come from the chat box OR from a button. Both are saved by ask()
    question = st.session_state.pop("pending_question", None)

    if question:
        tapped = st.session_state.pop("pending_tapped", False)
        # While the answer is on its way, Streamlit keeps what was on the page before, faded. Hide that.
        st.html("<style>[data-stale='true'], .st-key-place_list, .st-key-windows { display: none !important; }</style>")
        with st.chat_message("user", avatar=AVATARS["user"]), text_box(question, "new_question"):
            st.markdown(keep_tildes(question))

        # The answer isn't there yet, so its direction comes from the language it will be in
        sample = LANGUAGES[language][0] if tapped else question
        with st.chat_message("assistant", avatar=AVATARS["assistant"]), text_box(sample, "new_answer"):
            pieces, result = [], {}
            with st.spinner(t("finding")):  # until the first words arrive
                prompt, found = prepare_question(question, tapped)
                answer = stream_answer(client, MODELS, prompt, result)
                first_piece = next(answer, "")

            def show_pieces():
                for piece in chain([first_piece], answer):
                    pieces.append(piece)
                    yield keep_tildes(piece)

            st.write_stream(show_pieces())

        st.session_state.messages.append({"role": "user", "content": question, "tapped": tapped})
        st.session_state.messages.append({"role": "assistant", "content": "".join(pieces).strip(),
                                          "found": found, "problem": result["problem"]})
        st.rerun()

    if not just_arrived:
        st.button(t("new_chat"), icon=":material/refresh:", type="tertiary", on_click=new_chat)


# =====================================================================
# PLACES (browse by area, with a map)
# =====================================================================
if mode == "📍 Places":
    st.subheader(t("places_title"))
    area = st.pills(t("area"), AREAS, default=AREAS[0], key="area",
                    format_func=lambda area: words["areas"].get(area, area), label_visibility="collapsed")
    # With no area chosen, every place is shown
    shown = [place for place in place_info if area is None or place["area"] == area]

    on_map = [place for place in shown if place["position"]]
    map_data = pd.DataFrame(
        [{"name": place["name"], "lat": place["position"][0], "lon": place["position"][1]} for place in on_map]
    )
    view = pdk.data_utils.compute_view(map_data[["lon", "lat"]])
    view.zoom = min(view.zoom - 0.6, 15)  # step back a little, so no dot sits on the edge
    st.pydeck_chart(pdk.Deck(
        map_style=None,  # follow the app's light or dark theme
        initial_view_state=view,
        layers=[pdk.Layer("ScatterplotLayer", map_data, get_position="[lon, lat]",
                          get_fill_color=[168, 50, 31, 230], get_line_color=[255, 255, 255],
                          stroked=True, line_width_min_pixels=2, get_radius=30,
                          radius_min_pixels=8, radius_max_pixels=14, pickable=True)],
        tooltip={"text": "{name}"},
    ), height=240)
    not_on_map = [place["name"] for place in shown if not place["position"]]
    st.caption(t("map_note")
               + (" " + t("not_on_map", places=", ".join(not_on_map)) if not_on_map else ""))

    shown.sort(key=lambda place: place["photo"] is None)  # places with a photo come first
    with st.container(key="place_list"):
        for i, place in enumerate(shown):
            with st.container(border=True, key=f"card_{i}"):
                if place["photo"]:
                    st.image(f"{PHOTO_FOLDER}/{place['photo']['file']}", width="stretch")
                st.markdown(f"### {place['name']}")
                if place["name"] != place["english_name"]:
                    st.caption(place["english_name"])  # the name on signs and maps
                st.markdown(place["about"])
                st.button(t("ask_guide"), key="place_" + place["file"],
                          icon=":material/arrow_back:" if right_to_left else ":material/arrow_forward:",
                          icon_position="right", on_click=ask, args=(t("tell_me", place=name_for_question(place)), True))
                if place["photo"]:
                    st.caption(photo_credit(place["photo"]))


# =====================================================================
# MODE 2: TALK TO LOCALS (two-way translator)
# =====================================================================
def translate(text, target_language):
    """Translate text and return (translation, pronunciation), or None if the AI is unavailable."""
    prompt = f"""Translate the text below into {target_language}.
It is part of a conversation between a tourist and a local person in Bhaktapur, Nepal,
for example a shopkeeper, taxi driver or temple caretaker.
Keep the translation natural, polite and simple, the way people really speak.

Return JSON with exactly two keys:
"translation": the translation, written in the normal script of {target_language}
"pronunciation": how to say the translation out loud, written in English letters

TEXT: {text}"""

    for model_name in MODELS:
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(response_mime_type="application/json"),
            )
            data = json.loads(response.text)
            return data.get("translation", ""), data.get("pronunciation", "")
        except Exception:
            continue  # this model is busy (or gave a bad reply), try the next one
    return None


def show_big(translation, pronunciation):
    """Show a translation in large text so the other person can read it easily."""
    st.html(f'<div class="say" dir="auto">{html.escape(translation)}</div>')
    if pronunciation:
        st.markdown(f":material/volume_up: {t('say_like')} **{keep_tildes(pronunciation)}**")


if mode == "🗣️ Talk to locals":
    st.subheader(t("talk_title"))
    st.write(t("talk_intro"))

    # Starts with the language of the site. Nepali is left out, because the local person speaks it
    codes = [code for code in LANGUAGES if code != "ne"]
    talk_language = st.selectbox(t("your_language"), codes, format_func=label, key="talk_language_" + language,
                                 index=codes.index("en" if language == "ne" else language),
                                 on_change=forget_translations)
    own_name, tourist_language = LANGUAGES[talk_language]

    # ----- Tourist -> Local -----
    st.markdown(f"#### {t('you_say')}")
    tourist_text = st.text_area(t("type_in", language=own_name), key="tourist_text", placeholder=t("type_example"))
    if st.button(t("to_nepali"), type="primary", width="stretch"):
        if tourist_text.strip():
            with st.spinner(t("translating")):
                result = translate(tourist_text, "Nepali")
            st.session_state.to_local = result if result else ("error", "")
        else:
            st.warning(t("type_first"))

    if "to_local" in st.session_state:
        translation, pronunciation = st.session_state.to_local
        if translation == "error":
            st.error(t("ai_error"))
        else:
            st.write(f"**{t('show_local')}**")
            show_big(translation, pronunciation)

    st.divider()

    # ----- Local -> Tourist -----
    # The local person reads Nepali, so this part is in Nepali as well
    st.markdown(f"#### {t('they_reply')}")
    nepali_label = "स्थानीय व्यक्ति यहाँ नेपालीमा लेख्नुहोस्"
    if language != "ne":
        nepali_label += f" · {t('type_in', language='नेपाली')}"
    local_text = st.text_area(nepali_label, key="local_text", placeholder="जस्तै: यो पाँच सय रुपैयाँ हो।")
    if st.button(t("to_yours", language=own_name), type="primary", width="stretch"):
        if local_text.strip():
            with st.spinner(t("translating")):
                result = translate(local_text, tourist_language)
            st.session_state.to_tourist = result if result else ("error", "")
        else:
            st.warning("कृपया पहिले केही लेख्नुहोस्।" + ("" if language == "ne" else f" ({t('type_first')})"))

    if "to_tourist" in st.session_state:
        translation, pronunciation = st.session_state.to_tourist
        if translation == "error":
            st.error(t("ai_error"))
        else:
            st.write(f"**{t('they_said')}**")
            show_big(translation, "")

    st.caption(t("talk_note"))


# =====================================================================
# MODE 3: WHAT IS THIS? (photo recognition)
# =====================================================================
PLACE_NAMES = [place.split(" (")[0] for place in places]


def ask_about_image(image_bytes, mime_type, prompt, config=None):
    """Send a photo and a prompt to the AI. Yields each model's reply until one is usable."""
    image = types.Part.from_bytes(data=image_bytes, mime_type=mime_type)
    for model_name in MODELS:
        try:
            response = client.models.generate_content(
                model=model_name, contents=[image, prompt], config=config)
            if response.text:
                yield response.text
        except Exception:
            continue  # this model is busy, try the next one


def describe_photo(image_bytes, mime_type, reply_language):
    """Describe what is in the photo. Returns a checked report, or None if the AI is unavailable."""
    prompt = build_photo_prompt(PLACE_NAMES, knowledge, visual_details, reply_language)
    config = types.GenerateContentConfig(response_mime_type="application/json",
                                         response_schema=PhotoReport)
    for reply in ask_about_image(image_bytes, mime_type, prompt, config):
        try:
            return check_report(json.loads(reply), PLACE_NAMES, visual_details)
        except (ValueError, AttributeError, TypeError):
            continue  # not a proper report, try the next model
    return None


def answer_photo_question(image_bytes, mime_type, question, place):
    """Answer a question about the photo. Returns the answer, or None if the AI is unavailable."""
    prompt = build_question_prompt(question, place, knowledge, visual_details,
                                   reply_rule(language, tapped=False))
    return next(ask_about_image(image_bytes, mime_type, prompt), None)


def remembered(key, work):
    """Run work() once per key, so the same photo is not sent to the AI on every page refresh."""
    results = st.session_state.setdefault("photo_results", {})
    if key not in results:
        with st.spinner(t("looking")):
            results[key] = work()
    if results[key] is None:
        st.error(t("ai_error"))
        st.button(t("try_again"), key="retry_" + key, icon=":material/refresh:",
                  on_click=results.pop, args=(key, None))
    return results[key]


def find_place(english_name):
    """The AI answers with the English name. This gives the place with its name in the visitor's language."""
    return next(place for place in place_info if place["english_name"] == english_name)


def show_report(report):
    if report["place"] != "unknown":
        badge = {"high": "🟢", "medium": "🟡"}[report["confidence"]] + " " + t(report["confidence"])
        st.success(f"📍 **{find_place(report['place'])['name']}** · {t('confidence')}: {badge}")
    elif report["possible_place"]:
        st.info(f"🤔 {t('photo_maybe', place=find_place(report['possible_place'])['name'])}")
    else:
        st.info(f"🤔 {t('photo_unknown')}")

    st.markdown(f"#### 👁️ {t('what_i_see')}")
    with text_box(report["overview"], "photo_overview"):
        st.markdown(keep_tildes(report["overview"]))
    for i, detail in enumerate(report["details"]):
        with st.container(border=True), text_box(detail["what"], f"photo_detail_{i}"):
            where = f"**{detail['where']}:** " if detail["where"] else ""
            st.markdown(keep_tildes(where + detail["what"]))
            if detail["meaning"]:
                st.markdown(f"📖 {keep_tildes(detail['meaning'])} [{t('sources')}]({detail['source']})")

    st.markdown(f"#### ✅ {t('verified_history')}")
    if report["history"]:
        with text_box(report["history"], "photo_history"):
            st.markdown(keep_tildes(report["history"]))
    else:
        st.markdown(t("no_history"))
        if report["place"] == "unknown" and any(detail["meaning"] for detail in report["details"]):
            st.caption(t("general_notes"))


def use_photo_from(source):
    st.session_state.photo_source = source


if mode == "📸 What is this?":
    st.subheader(f"📸 {t('photo_title')}")
    st.write(t("photo_intro"))

    upload_tab, camera_tab = st.tabs([f"🖼️ {t('upload_tab')}", f"📷 {t('camera_tab')}"])
    with upload_tab:
        uploaded = st.file_uploader(t("choose_photo"), type=["jpg", "jpeg", "png", "webp"],
                                    on_change=use_photo_from, args=("upload",))
    with camera_tab:
        captured = st.camera_input(t("point_camera"), on_change=use_photo_from, args=("camera",))

    # If there are two photos, use the newest one
    if st.session_state.get("photo_source") == "upload":
        photo = uploaded or captured
    else:
        photo = captured or uploaded

    if photo is not None:
        st.image(photo, width="stretch")
        image_bytes = photo.getvalue()
        mime_type = photo.type or "image/jpeg"

        # A short fingerprint of the photo and language, so an old answer is never shown for a new photo
        photo_id = hashlib.md5(image_bytes + language.encode("utf-8")).hexdigest()

        # No button: the description starts as soon as there is a photo
        report = remembered(photo_id, lambda: describe_photo(image_bytes, mime_type, LANGUAGES[language][1]))

        if report:
            show_report(report)

            st.divider()
            photo_question = st.text_input(f"❓ {t('photo_question')}", placeholder=t("photo_example"),
                                           key="photo_question_" + photo_id).strip()
            if photo_question:
                question_id = hashlib.md5((photo_id + photo_question).encode("utf-8")).hexdigest()
                answer = remembered(question_id, lambda: answer_photo_question(
                    image_bytes, mime_type, photo_question, report["place"]))
                if answer:
                    with text_box(answer, "photo_answer"):
                        st.markdown(keep_tildes(answer))

            if report["place"] != "unknown":
                place = find_place(report["place"])
                st.button(f"💬 {t('ask_more', place=place['name'])}", width="stretch",
                          on_click=ask, args=(t("tell_more", place=name_for_question(place)), True))

    st.caption(t("photo_note"))
