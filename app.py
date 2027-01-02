import os
import json
import html
import hashlib
import pandas as pd
from answers import PROBLEMS, keep_tildes, stream_answer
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

# Languages a tourist can choose in the translator.
# Left: what the visitor sees. Right: the name we give the AI.
TOURIST_LANGUAGES = {
    "中文 (Chinese)": "Simplified Chinese",
    "English": "English",
    "हिन्दी (Hindi)": "Hindi",
    "日本語 (Japanese)": "Japanese",
    "한국어 (Korean)": "Korean",
    "ไทย (Thai)": "Thai",
    "Français (French)": "French",
    "Deutsch (German)": "German",
    "Español (Spanish)": "Spanish",
}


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


knowledge, places = load_knowledge()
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


def ask(question):
    """Save a question so it gets answered on this run of the page."""
    st.session_state.pending_question = question
    st.session_state.mode = "🛕 Heritage guide"


# ---------- Features (modes) ----------
MODE_INFO = [
    ("guide", "🛕 Heritage guide", "Chat with your AI guide"),
    ("photo", "📸 What is this?", "Identify a place from a photo"),
    ("talk", "🗣️ Talk to locals", "Translate a conversation"),
    ("places", "📍 Places", "Browse every place, with a map"),
]

# The menu, in the order it is shown: short name and icon for each feature
MENU = {
    "guide": ("Ask", ":material/search:"),
    "places": ("Places", ":material/temple_hindu:"),
    "photo": ("Photo", ":material/photo_camera:"),
    "talk": ("Translate", ":material/translate:"),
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
    shows = f" of {photo['shows']}" if "shows" in photo else ""
    return (f"Photo{shows}: [{photo['author']}]({photo['source']}), "
            f"[{photo['license']}]({photo['license_url']})")


@st.cache_data
def load_place_info():
    return load_places()


st.html(load_look(os.path.getmtime("style.css")))
place_info = load_place_info()
mode = st.session_state.mode

# ---------- Top of the page ----------
# The first page is the name, one search box and the features below it.
# Every other page has a small name and the features in a row above its content.
just_arrived = (mode == "🛕 Heritage guide" and len(st.session_state.messages) == 1
                and "pending_question" not in st.session_state)
MODES = {slug: (label, description) for slug, label, description in MODE_INFO}


def show_menu(slugs):
    with st.container(key="menu", horizontal=True):
        for slug in slugs:
            short_name, icon = MENU[slug]
            label, description = MODES[slug]
            st.button(short_name, key="mode_" + slug, icon=icon, help=description,
                      type="primary" if mode == label else "secondary",
                      on_click=set_mode, args=(label,))


if not just_arrived:
    with st.container(key="top"):
        st.button(f"{SITE_NAME} :small[({SITE_NAME_NEPALI})]", key="home", type="tertiary", on_click=go_home)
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


def prepare_question(question):
    """Return the prompt, and the passages it uses (None if the whole knowledge base is sent)."""
    index_version = os.path.getmtime(rag.INDEX_FILE) if os.path.exists(rag.INDEX_FILE) else None
    passages, vectors = load_search_index(index_version)
    if vectors is not None:
        earlier_questions = [m["content"] for m in st.session_state.messages if m["role"] == "user"]
        previous_question = earlier_questions[-1] if earlier_questions else None
        try:
            found = rag.find_passages(client, question, previous_question, passages, vectors)
            return rag.build_prompt(question, recent_conversation(), found, passages), found
        except Exception:
            pass  # the search is not available right now, so send everything instead
    return rag.build_full_prompt(question, recent_conversation(), knowledge), None


def show_sources(answer, found):
    """Under an answer: the sources it cites, and the passages the search found."""
    cited = rag.cited_passages(answer, found)
    if cited:
        lines = []
        for place, (numbers, sources) in rag.group_by_place(cited).items():
            links = ", ".join(f"[{name}]({url})" for name, url in sources)
            lines.append(f"**[{', '.join(map(str, numbers))}]** {place}: {links}")
        st.caption("**Sources**  \n" + "  \n".join(lines))
    with st.expander("How I found this", icon=":material/search:"):
        st.caption(f"The search picked these {len(found)} passages, best match first. "
                   "Only these, and a short list of all the places, were given to the AI.")
        for number, passage in enumerate(found, start=1):
            used = " · used in the answer" if number in cited else ""
            st.markdown(f"**[{number}] {passage['place']}**{used}")
            st.text(passage["text"])


def ask_again():
    """Forget the last question and its answer, and ask the question once more."""
    question = st.session_state.messages[-2]["content"]
    del st.session_state.messages[-2:]
    ask(question)


def show_chat_box():
    st.chat_input("Ask in any language", key="typed_question",
                  on_submit=lambda: ask(st.session_state.typed_question))


if mode == "🛕 Heritage guide":
    # Show the conversation so far (the first message is the greeting below)
    for message in st.session_state.messages[1:]:
        with st.chat_message(message["role"], avatar=AVATARS[message["role"]]):
            st.markdown(keep_tildes(message["content"]))
            if message.get("problem"):
                st.warning(PROBLEMS[message["problem"]])
                if message is st.session_state.messages[-1]:
                    st.button("Try again", icon=":material/refresh:", on_click=ask_again)
            if message.get("found") and message["content"]:
                show_sources(message["content"], message["found"])

    # The first page
    if just_arrived:
        st.html(f"""<div class="brand"><h1>{SITE_NAME} <span>({SITE_NAME_NEPALI})</span></h1>
            <p>Nepal's heritage, starting with Bhaktapur</p></div>""")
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
                              on_click=ask, args=(f"Tell me about {place['name']}.",))
    else:
        show_chat_box()

    # A question can come from the chat box OR from a button. Both are saved by ask()
    question = st.session_state.pop("pending_question", None)

    if question:
        prompt, found = prepare_question(question)

        st.session_state.messages.append({"role": "user", "content": question})
        with st.chat_message("user", avatar=AVATARS["user"]):
            st.markdown(keep_tildes(question))

        with st.chat_message("assistant", avatar=AVATARS["assistant"]):
            pieces, result = [], {}

            def show_pieces():
                for piece in stream_answer(client, MODELS, prompt, result):
                    pieces.append(piece)
                    yield keep_tildes(piece)

            st.write_stream(show_pieces())

        st.session_state.messages.append({"role": "assistant", "content": "".join(pieces).strip(),
                                          "found": found, "problem": result["problem"]})
        st.rerun()

    if not just_arrived:
        st.button("Start a new chat", icon=":material/refresh:", type="tertiary", on_click=new_chat)


# =====================================================================
# PLACES (browse by area, with a map)
# =====================================================================
if mode == "📍 Places":
    st.subheader("Places to explore")
    area = st.pills("Area", AREAS, default=AREAS[0], key="area", label_visibility="collapsed")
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
    st.caption("Tap a dot to see its name. Locations are approximate."
               + (" Not on the map yet: " + ", ".join(not_on_map) + "." if not_on_map else ""))

    shown.sort(key=lambda place: place["photo"] is None)  # places with a photo come first
    with st.container(key="place_list"):
        for i, place in enumerate(shown):
            with st.container(border=True, key=f"card_{i}"):
                if place["photo"]:
                    st.image(f"{PHOTO_FOLDER}/{place['photo']['file']}", width="stretch")
                st.markdown(f"### {place['name']}")
                st.markdown(place["about"])
                st.button("Ask the guide", key="place_" + place["name"], icon=":material/arrow_forward:",
                          icon_position="right", on_click=ask, args=(f"Tell me about {place['name']}.",))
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
    st.html(f'<div class="say">{html.escape(translation)}</div>')
    if pronunciation:
        st.markdown(f":material/volume_up: Say it like this: **{keep_tildes(pronunciation)}**")


if mode == "🗣️ Talk to locals":
    st.subheader("Talk to locals")
    st.write("Chat with shopkeepers, drivers and temple caretakers, even if you don't share a language. "
             "Type, then **show your screen** to the other person.")

    language_label = st.selectbox("Your language", list(TOURIST_LANGUAGES.keys()))
    tourist_language = TOURIST_LANGUAGES[language_label]

    # ----- Tourist -> Local -----
    st.markdown("#### You say")
    tourist_text = st.text_area(f"Type in {tourist_language}", key="tourist_text",
                                placeholder="e.g. 这个多少钱？  /  How much is this?")
    if st.button("Translate to Nepali", type="primary", use_container_width=True):
        if tourist_text.strip():
            with st.spinner("Translating..."):
                result = translate(tourist_text, "Nepali")
            st.session_state.to_local = result if result else ("error", "")
        else:
            st.warning("Please type something first.")

    if "to_local" in st.session_state:
        translation, pronunciation = st.session_state.to_local
        if translation == "error":
            st.error("Sorry, I couldn't reach the AI right now. Please try again in a minute.")
        else:
            st.write("**Show this to the local person:**")
            show_big(translation, pronunciation)

    st.divider()

    # ----- Local -> Tourist -----
    st.markdown("#### They reply")
    local_text = st.text_area("स्थानीय व्यक्ति यहाँ नेपालीमा लेख्नुहोस् (Local person types in Nepali here)",
                              key="local_text", placeholder="जस्तै: यो पाँच सय रुपैयाँ हो।")
    if st.button(f"Translate to {tourist_language}", type="primary", use_container_width=True):
        if local_text.strip():
            with st.spinner("Translating..."):
                result = translate(local_text, tourist_language)
            st.session_state.to_tourist = result if result else ("error", "")
        else:
            st.warning("कृपया पहिले केही लेख्नुहोस्। (Please type something first.)")

    if "to_tourist" in st.session_state:
        translation, pronunciation = st.session_state.to_tourist
        if translation == "error":
            st.error("Sorry, I couldn't reach the AI right now. Please try again in a minute.")
        else:
            st.write("**They said:**")
            show_big(translation, "")

    st.caption("Translations are made by AI and may not be perfect. "
               "For prices and important details, double-check with the person.")


# =====================================================================
# MODE 3: WHAT IS THIS? (photo recognition)
# =====================================================================
def identify_photo(image_bytes, mime_type, reply_language, visitor_question=""):
    """Ask the AI which place is in the photo. Returns a dict, or None if the AI is unavailable."""
    place_names = ", ".join(place.split(" (")[0] for place in places)

    if visitor_question.strip():
        question_part = f"""
Step 3: The visitor also asks: "{visitor_question}"
Answer this question in your explanation, using ONLY the INFORMATION below and what you can
clearly see in the photo. If the answer is not in the information, say you don't know."""
    else:
        question_part = ""

    prompt = f"""You are a tour guide for Bhaktapur, Nepal. A visitor has taken this photo.

Step 1: Decide whether the photo shows one of these places: {place_names}.
Only choose a place if you can really see features that match the INFORMATION below.
If it is not one of these places, or you are not sure, use "unknown".

Step 2: Write a short, friendly explanation for the visitor in {reply_language}:
- If you identified a place, describe what they are looking at using ONLY the INFORMATION below,
  and point out one or two things they can spot in their photo.
- If the place is "unknown", describe what you can see in general terms, clearly say it is not one
  of the places you have verified information about, and do not invent history or facts.
{question_part}

Return JSON with exactly these keys:
"place": the exact place name from the list above, or "unknown"
"confidence": "high", "medium" or "low"
"explanation": the explanation, using Markdown formatting

INFORMATION:
{knowledge}"""

    image = types.Part.from_bytes(data=image_bytes, mime_type=mime_type)

    for model_name in MODELS:
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=[image, prompt],
                config=types.GenerateContentConfig(response_mime_type="application/json"),
            )
            return json.loads(response.text)
        except Exception:
            continue  # this model is busy (or gave a bad reply), try the next one
    return None


if mode == "📸 What is this?":
    st.subheader("📸 What is this?")
    st.write("Take or upload a photo of a temple, square or statue, and I'll tell you what you're looking at.")

    reply_label = st.selectbox("Reply in", list(TOURIST_LANGUAGES.keys()), index=1, key="photo_language")
    reply_language = TOURIST_LANGUAGES[reply_label]

    upload_tab, camera_tab = st.tabs(["🖼️ Upload a photo", "📷 Take a photo"])
    with upload_tab:
        uploaded = st.file_uploader("Choose a photo", type=["jpg", "jpeg", "png", "webp"])
    with camera_tab:
        captured = st.camera_input("Point your camera at a place")

    photo = captured or uploaded

    if photo is not None:
        st.image(photo, use_container_width=True)

        photo_question = st.text_input(
            "❓ Ask something about this photo (optional)",
            placeholder="e.g. What are the statues on the stairs?  /  How old is this?",
            key="photo_question",
        )

        # A short fingerprint of the photo and question, so an old answer is never shown for a new one
        photo_id = hashlib.md5(photo.getvalue() + photo_question.encode("utf-8")).hexdigest()

        button_label = "🔍 Identify and answer" if photo_question.strip() else "🔍 Identify this place"
        if st.button(button_label, type="primary", use_container_width=True):
            with st.spinner("Looking at your photo..."):
                result = identify_photo(photo.getvalue(), photo.type or "image/jpeg",
                                        reply_language, photo_question)
            st.session_state.photo_result = result if result else {"error": True}
            st.session_state.photo_result_id = photo_id

        if st.session_state.get("photo_result_id") == photo_id:
            result = st.session_state.photo_result
            if result.get("error"):
                st.error("Sorry, I couldn't reach the AI right now. Please try again in a minute.")
            else:
                place = result.get("place", "unknown")
                confidence = result.get("confidence", "low")
                badge = {"high": "🟢 High", "medium": "🟡 Medium", "low": "🔴 Low"}.get(confidence, confidence)

                if place != "unknown":
                    st.success(f"📍 **{place}** · Confidence: {badge}")
                else:
                    st.info("🤔 This doesn't look like one of the places I have verified information about.")

                st.markdown(result.get("explanation", ""))

                if place != "unknown":
                    st.button(f"💬 Ask the guide more about {place}", use_container_width=True,
                              on_click=ask, args=(f"Tell me more about {place}.",))

    st.caption("Photo recognition is done by AI and can make mistakes, especially with unclear photos. "
               "Photos are sent to Google's Gemini AI to be analysed.")
